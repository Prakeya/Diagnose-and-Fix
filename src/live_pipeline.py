"""
Live integration wrapper.

Reuses the existing RAG pipeline, verifier and extractive repair
implementations rather than reimplementing them.
"""

from __future__ import annotations

import time
from typing import Any, Callable

from diagnose_fix.claims import detect_abstention
from diagnose_fix.repair import ExtractiveRepair
from diagnose_fix.verifier import build_verifier
from rag.pipeline import RAGPipeline
from rag.prompting import ABSTAIN_PHRASE


VALID_ARMS = {"A", "B", "C", "D"}


def _emit(on_stage: Callable | None, stage: str) -> None:
    if on_stage is not None:
        on_stage(stage)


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

    for section_name in ("support", "scope"):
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

    def __init__(self, rag_pipeline: RAGPipeline):
        self.rag = rag_pipeline

        self.support_verifier = build_verifier("support_only")
        self.context_verifier = build_verifier("context_aware")
        self.repair_engine = ExtractiveRepair(self.context_verifier)

    @classmethod
    def from_config(cls, cfg: Any, index_dir: str) -> "LivePipeline":
        rag = RAGPipeline.from_config(cfg, index_dir)
        return cls(rag)

    def run_pipeline(
        self,
        question: str,
        language: str | None = None,
        arm: str = "A",
        fixes: list[str] | None = None,
        on_stage: Callable | None = None,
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
        baseline_record = None
        verification = None

        try:
            _emit(on_stage, "retrieving_generating")

            baseline_record = self.rag.answer(
                question,
                language_label=language,
            )

            generation = baseline_record.get("generation", {})
            retrieval = baseline_record.get("retrieval", {})

            raw_answer = str(generation.get("answer", ""))

            generation_abstained = bool(
                generation.get("abstain", False)
            )

            baseline_abstained = (
                generation_abstained or detect_abstention(raw_answer)
            )

            valid_citations = generation.get("valid_citations") or []
            context_doc_ids = retrieval.get("context_doc_ids") or []

            doc_hits = retrieval.get("doc_hits") or []
            retrieved_doc_ids = []

            for hit in doc_hits:
                hit_id = _doc_id(hit)

                if hit_id is not None and hit_id not in retrieved_doc_ids:
                    retrieved_doc_ids.append(hit_id)

            if not retrieved_doc_ids:
                retrieved_doc_ids = [
                    str(x) for x in context_doc_ids
                ]

            retrieved_documents = []
            parent_text_by_doc = getattr(
                self.rag, "parent_text_by_doc", {}
            )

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

            elapsed = time.perf_counter() - started

            _emit(on_stage, "complete")

            return {
                "status": "ok",
                "source": "live",
                "question": question,
                "language": language,
                "arm": arm,
                "answer": raw_answer,
                "repaired_answer": effective_answer,
                "abstained": bool(abstained),
                "verifier_action": verifier_action,
                "verifier_reason": verifier_reason,
                "retrieved_doc_ids": retrieved_doc_ids,
                "retrieved_documents": retrieved_documents,
                "citations": valid_citations,
                "latency_s": _latency_seconds(
                    baseline_record, elapsed
                ),
                "repair_changed": bool(repair_changed),
                "repair_reason": repair_reason,
                "verifier_details": verification,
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

            raw_answer = str(generation.get("answer", ""))

            return {
                "status": "error",
                "source": "live",
                "question": question,
                "language": language,
                "arm": arm,
                "answer": raw_answer,
                "repaired_answer": "",
                "abstained": False,
                "verifier_action": "error",
                "verifier_reason": (
                    f"{type(exc).__name__}: {exc}"
                ),
                "retrieved_doc_ids": [
                    str(x)
                    for x in (
                        retrieval.get("context_doc_ids") or []
                    )
                ],
                "retrieved_documents": [],
                "citations": (
                    generation.get("valid_citations") or []
                ),
                "latency_s": float(elapsed),
                "repair_changed": False,
                "repair_reason": "pipeline_error",
                "verifier_details": verification,
            }


_live_pipeline: LivePipeline | None = None


def initialize_pipeline(cfg: Any, index_dir: str) -> LivePipeline:
    global _live_pipeline

    _live_pipeline = LivePipeline.from_config(cfg, index_dir)

    return _live_pipeline


def run_pipeline(
    question: str,
    language: str | None = None,
    arm: str = "A",
    fixes: list[str] | None = None,
    on_stage: Callable | None = None,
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
    )
