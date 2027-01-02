"""
Live integration wrapper.

Reuses the existing RAG pipeline, verifier and extractive repair
implementations rather than reimplementing them.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from diagnose_fix.claims import detect_abstention
from diagnose_fix.language import detect_language
from diagnose_fix.repair import ExtractiveRepair
from diagnose_fix.semantic import (
    DEFAULT_SEMANTIC_POLICY,
    QwenSemanticEngine,
    SEMANTIC_VERSION,
    decompose_claims,
)
from diagnose_fix.verifier import (
    HYBRID_VERIFIER_VERSION,
    VERIFIER_VERSION,
    build_verifier,
)
from rag.pipeline import RAGPipeline
from rag.prompting import ABSTAIN_PHRASE


VALID_ARMS = {"A", "B", "C", "D"}


def _emit(on_stage: Callable | None, stage: str) -> None:
    if on_stage is not None:
        on_stage(stage)


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value if item is not None]
    return [str(value)]


def _answer_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return str(value)


def _doc_id(doc: Any) -> str | None:
    if isinstance(doc, str):
        return doc
    if isinstance(doc, dict):
        for key in ("doc_id", "id", "document_id"):
            value = doc.get(key)
            if value is not None:
                return str(value)
    return None


def _latency_seconds(record: dict[str, Any], elapsed: float) -> float:
    timings = record.get("timings", {})
    if isinstance(timings, dict):
        total_ms = timings.get("total_ms")
        if isinstance(total_ms, (int, float)):
            return float(total_ms) / 1000.0
        for key in ("total_s", "total_seconds", "latency_s", "elapsed_s"):
            value = timings.get(key)
            if isinstance(value, (int, float)):
                return float(value)
    return float(elapsed)


def _verifier_reason(verification: dict[str, Any]) -> str:
    actual_action = str(verification.get("action", "unknown"))
    parts = [f"action={actual_action}"]

    for section_name in ("support", "scope", "language_check"):
        section = verification.get(section_name)
        if isinstance(section, dict):
            detail = section.get("detail") or section.get("reason")
            if detail:
                parts.append(f"{section_name}: {detail}")

    warning = verification.get("format_warning")
    if warning:
        parts.append(f"format: {warning}")

    return "; ".join(parts)


class LivePipeline:

    def __init__(
        self,
        rag_pipeline: RAGPipeline,
        semantic_engine: Any | None = None,
        semantic_mode: str | None = None,
        semantic_policy: str = DEFAULT_SEMANTIC_POLICY,
    ):
        self.rag = rag_pipeline
        if semantic_mode is None:
            semantic_mode = "hybrid" if semantic_engine is not None else "deterministic"
        semantic_mode = str(semantic_mode).lower()
        if semantic_mode not in {"deterministic", "hybrid"}:
            raise ValueError("semantic_mode must be 'deterministic' or 'hybrid'")
        self.semantic_mode = semantic_mode
        self.semantic_policy = (semantic_policy or DEFAULT_SEMANTIC_POLICY).lower()
        self.semantic_engine = semantic_engine
        if semantic_mode == "hybrid" and self.semantic_engine is None:
            llm = getattr(rag_pipeline, "llm", None)
            if callable(getattr(llm, "generate", None)):
                self.semantic_engine = QwenSemanticEngine(llm)
        if semantic_mode == "hybrid":
            self.support_verifier = build_verifier(
                "support_only",
                semantic_engine=self.semantic_engine,
                semantic_policy=self.semantic_policy,
            )
            self.context_verifier = build_verifier(
                "context_aware",
                semantic_engine=self.semantic_engine,
                semantic_policy=self.semantic_policy,
            )
            self.repair_engine = ExtractiveRepair(
                self.context_verifier,
                semantic_engine=self.semantic_engine,
                semantic_policy=self.semantic_policy,
            )
        else:
            self.support_verifier = build_verifier("support_only")
            self.context_verifier = build_verifier("context_aware")
            self.repair_engine = ExtractiveRepair(self.context_verifier)

    @classmethod
    def from_config(
        cls,
        cfg: Any,
        index_dir: str,
        semantic_mode: str = "hybrid",
        semantic_policy: str = DEFAULT_SEMANTIC_POLICY,
    ) -> "LivePipeline":
        rag = RAGPipeline.from_config(cfg, index_dir)
        return cls(
            rag,
            semantic_mode=semantic_mode,
            semantic_policy=semantic_policy,
        )

    def info(self) -> dict[str, Any]:
        engine_info = None
        info_fn = getattr(self.semantic_engine, "info", None)
        if callable(info_fn):
            try:
                engine_info = info_fn()
            except Exception:
                engine_info = {"backend": getattr(self.semantic_engine, "name", None)}
        elif self.semantic_engine is not None:
            engine_info = {"backend": getattr(self.semantic_engine, "name", None)}
        verifier_version = getattr(
            self.context_verifier, "verifier_version", VERIFIER_VERSION
        )
        return {
            "arms": ["A", "B", "C", "D"],
            "pipeline_version": HYBRID_VERIFIER_VERSION
            if self.semantic_mode == "hybrid"
            else VERIFIER_VERSION,
            "semantic_mode": self.semantic_mode,
            "semantic_policy": self.semantic_policy,
            "semantic_version": SEMANTIC_VERSION,
            "semantic_engine": engine_info,
            "verifier_version_support": getattr(
                self.support_verifier, "verifier_version", VERIFIER_VERSION
            ),
            "verifier_version_context": verifier_version,
            "repair_engine": "ExtractiveRepair+semantic"
            if self.semantic_mode == "hybrid" and self.semantic_engine is not None
            else "ExtractiveRepair",
        }

    def run_pipeline(
        self,
        question: str,
        language: str | None = None,
        arm: str = "A",
        fixes: list[str] | None = None,
        on_stage: Callable | None = None,
        baseline_record: dict[str, Any] | None = None,
    ) -> dict[str, Any]:

        if not isinstance(question, str) or not question.strip():
            raise ValueError("question must be a non-empty string")

        arm = str(arm).upper()

        if arm not in VALID_ARMS:
            raise ValueError(
                f"Invalid arm {arm!r}. Choose one of A, B, C or D."
            )

        if fixes not in (None, [], ()):
            raise NotImplementedError(
                "Custom fixes are not implemented. Use arm A, B, C or D."
            )

        started = time.perf_counter()
        verification = None
        provided_baseline = baseline_record is not None
        resolved_language = detect_language(question, language)

        try:
            _emit(on_stage, "retrieving_generating")

            if baseline_record is None:
                baseline_record = self.rag.answer(
                    question,
                    language_label=resolved_language,
                )

            generation = baseline_record.get("generation", {})
            retrieval = baseline_record.get("retrieval", {})
            if not isinstance(generation, dict):
                generation = {}
            if not isinstance(retrieval, dict):
                retrieval = {}

            raw_answer = _answer_text(generation.get("answer", ""))

            generation_abstained = bool(
                generation.get("abstain", False)
            )

            baseline_abstained = (
                generation_abstained or detect_abstention(raw_answer)
            )

            valid_citations = _string_list(generation.get("valid_citations"))
            context_doc_ids = _string_list(retrieval.get("context_doc_ids"))

            doc_hits = retrieval.get("doc_hits") or []
            retrieved_doc_ids = []

            if isinstance(doc_hits, (list, tuple)):
                for hit in doc_hits:
                    hit_id = _doc_id(hit)

                    if hit_id is not None and hit_id not in retrieved_doc_ids:
                        retrieved_doc_ids.append(hit_id)

            if not retrieved_doc_ids:
                retrieved_doc_ids = list(context_doc_ids)

            retrieved_documents = []
            parent_text_by_doc = getattr(
                self.rag, "parent_text_by_doc", {}
            )
            if not isinstance(parent_text_by_doc, dict):
                parent_text_by_doc = {}

            for doc_id in context_doc_ids:
                doc_id = str(doc_id)
                text = parent_text_by_doc.get(doc_id)

                if text is not None:
                    retrieved_documents.append({
                        "doc_id": doc_id,
                        "text": text,
                    })

            effective_answer = raw_answer
            abstained = baseline_abstained

            verifier_action = "not_checked"
            verifier_reason = ""

            repair_changed = False
            repair_reason = "not_applicable"

            if arm in {"B", "C", "D"}:

                _emit(on_stage, "verifying")

                verifier = (
                    self.support_verifier
                    if arm == "B"
                    else self.context_verifier
                )

                verification = verifier.verify(
                    question=question,
                    answer=raw_answer,
                    citations=valid_citations,
                    context_doc_ids=context_doc_ids,
                    parse_ok=bool(generation.get("parse_ok", True)),
                    raw_response=generation.get("raw_response"),
                    qid=baseline_record.get("qid"),
                    language=resolved_language,
                )

                actual_action = verification.get("action")

                verifier_action = (
                    "pass"
                    if actual_action == "accept"
                    else "flag"
                )

                verifier_reason = _verifier_reason(verification)

            if arm in {"B", "C"}:

                if verification and verification.get("flagged", False):
                    effective_answer = ABSTAIN_PHRASE
                    abstained = True

            elif arm == "D":

                _emit(on_stage, "repairing")

                (
                    effective_answer,
                    repair_changed,
                    repair_reason,
                ) = self.repair_engine.repair(
                    question,
                    raw_answer,
                    valid_citations,
                    context_doc_ids,
                    verification,
                )

                abstained = detect_abstention(effective_answer)

            intent_for_claims = (
                verification.get("intent")
                if isinstance(verification, dict)
                and isinstance(verification.get("intent"), dict)
                else self.context_verifier.parse_intent(question)
            )
            extracted_claims = (
                verification.get("atomic_claims")
                if isinstance(verification, dict)
                and isinstance(verification.get("atomic_claims"), list)
                else decompose_claims(raw_answer, intent_for_claims, self.context_verifier)
            )
            claim_results = (
                (verification.get("support") or {}).get("claim_results", [])
                if isinstance(verification, dict)
                and isinstance(verification.get("support"), dict)
                else []
            )
            repair_details = (
                getattr(self.repair_engine, "last_repair_details", {})
                if arm == "D"
                else {}
            )

            elapsed = time.perf_counter() - started
            baseline_timings = (
                baseline_record.get("timings")
                if isinstance(baseline_record, dict)
                else None
            )
            shared_baseline_s = 0.0
            if (
                provided_baseline
                and isinstance(baseline_timings, dict)
                and isinstance(baseline_timings.get("total_ms"), (int, float))
            ):
                shared_baseline_s = max(
                    0.0, float(baseline_timings["total_ms"]) / 1000.0
                )
            end_to_end_elapsed = float(elapsed) + shared_baseline_s

            _emit(on_stage, "complete")

            return {
                "status": "ok",
                "source": "live",
                "question": question,
                "language": language,
                "resolved_language": resolved_language,
                "arm": arm,
                "answer": raw_answer,
                "repaired_answer": effective_answer,
                "abstained": bool(abstained),
                "verifier_action": verifier_action,
                "verifier_reason": verifier_reason,
                "retrieved_doc_ids": retrieved_doc_ids,
                "retrieved_documents": retrieved_documents,
                "citations": valid_citations,
                "context_doc_ids": context_doc_ids,
                "generation": generation,
                "raw_response": generation.get("raw_response"),
                "prompt": baseline_record.get("prompt"),
                "models": baseline_record.get("models"),
                "timings": baseline_record.get("timings"),
                "retrieval": retrieval,
                "latency_s": _latency_seconds(
                    baseline_record, elapsed
                ),
                "pipeline_elapsed_s": round(end_to_end_elapsed, 4),
                "shared_baseline_s": round(shared_baseline_s, 4),
                "repair_changed": bool(repair_changed),
                "repair_reason": repair_reason,
                "repair_details": repair_details,
                "extracted_claims": extracted_claims,
                "claim_results": claim_results,
                "verifier_details": verification,
                "semantic_mode": self.semantic_mode,
                "semantic_policy": self.semantic_policy,
                "semantic_version": SEMANTIC_VERSION,
                "pipeline_version": HYBRID_VERIFIER_VERSION
                if self.semantic_mode == "hybrid"
                else VERIFIER_VERSION,
                "errors": [],
            }

        except Exception as exc:

            elapsed = time.perf_counter() - started

            generation = (
                baseline_record.get("generation", {})
                if isinstance(baseline_record, dict)
                else {}
            )
            if not isinstance(generation, dict):
                generation = {}

            retrieval = (
                baseline_record.get("retrieval", {})
                if isinstance(baseline_record, dict)
                else {}
            )
            if not isinstance(retrieval, dict):
                retrieval = {}

            raw_answer = _answer_text(generation.get("answer", ""))

            return {
                "status": "error",
                "source": "live",
                "question": question,
                "language": language,
                "resolved_language": resolved_language,
                "arm": arm,
                "answer": raw_answer,
                "repaired_answer": "",
                "abstained": False,
                "verifier_action": "error",
                "verifier_reason": (
                    f"{type(exc).__name__}: {exc}"
                ),
                "retrieved_doc_ids": _string_list(
                    retrieval.get("context_doc_ids")
                ),
                "retrieved_documents": [],
                "citations": _string_list(
                    generation.get("valid_citations")
                ),
                "context_doc_ids": _string_list(
                    retrieval.get("context_doc_ids")
                ),
                "generation": generation,
                "raw_response": generation.get("raw_response"),
                "prompt": baseline_record.get("prompt")
                if isinstance(baseline_record, dict)
                else None,
                "models": baseline_record.get("models")
                if isinstance(baseline_record, dict)
                else None,
                "timings": baseline_record.get("timings")
                if isinstance(baseline_record, dict)
                else None,
                "retrieval": retrieval,
                "latency_s": float(elapsed),
                "pipeline_elapsed_s": round(float(elapsed), 4),
                "repair_changed": False,
                "repair_reason": "pipeline_error",
                "repair_details": {},
                "extracted_claims": [],
                "claim_results": [],
                "verifier_details": verification,
                "semantic_mode": self.semantic_mode,
                "semantic_policy": self.semantic_policy,
                "semantic_version": SEMANTIC_VERSION,
                "pipeline_version": HYBRID_VERIFIER_VERSION
                if self.semantic_mode == "hybrid"
                else VERIFIER_VERSION,
                "errors": [f"{type(exc).__name__}: {exc}"],
            }


_live_pipeline: LivePipeline | None = None


def initialize_pipeline(
    cfg: Any,
    index_dir: str,
    semantic_mode: str = "hybrid",
    semantic_policy: str = DEFAULT_SEMANTIC_POLICY,
) -> LivePipeline:
    global _live_pipeline

    _live_pipeline = LivePipeline.from_config(
        cfg, index_dir, semantic_mode=semantic_mode, semantic_policy=semantic_policy
    )

    return _live_pipeline


def run_pipeline(
    question: str,
    language: str | None = None,
    arm: str = "A",
    fixes: list[str] | None = None,
    on_stage: Callable | None = None,
    baseline_record: dict[str, Any] | None = None,
) -> dict[str, Any]:

    if _live_pipeline is None:
        raise RuntimeError(
            "Pipeline is not initialized. "
            "Call initialize_pipeline(cfg, index_dir) at startup."
        )

    return _live_pipeline.run_pipeline(
        question=question,
        language=language,
        arm=arm,
        fixes=fixes,
        on_stage=on_stage,
        baseline_record=baseline_record,
    )
