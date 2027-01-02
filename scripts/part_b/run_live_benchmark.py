"""Resumable real-pipeline live benchmark for arms A-D on all provided cases.

Each execution goes through the real RAG pipeline, verifier and repair code
with the requested local embedding/LLM models and FAISS index.  Shared mode
generates one real base RAG response per case and runs each arm's actual
verification/repair logic on that live result; independent mode repeats RAG
generation for every arm.  Results and progress are saved after each execution.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import platform
try:
    import resource
except ImportError:  # Windows does not provide Unix's stdlib resource module.
    resource = None  # type: ignore[assignment]
import signal
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts" / "part_b"))

from diagnose_fix.claims import detect_abstention  # noqa: E402
from diagnose_fix.language import detect_language  # noqa: E402
from diagnose_fix.repair import ExtractiveRepair  # noqa: E402
from diagnose_fix.semantic import SEMANTIC_VERSION  # noqa: E402
from diagnose_fix.verifier import (  # noqa: E402
    HYBRID_VERIFIER_VERSION,
    VERIFIER_VERSION,
    build_verifier,
)
from evaluate_arms import (  # noqa: E402
    correct as legacy_correct,
    entity_scoped_correct,
    language_diagnostics,
)
from live_pipeline import LivePipeline  # noqa: E402
from rag.config import (  # noqa: E402
    DOCUMENTS_PATH,
    EmbeddingConfig,
    ExperimentConfig,
    LLMConfig,
)
from rag.prompting import (  # noqa: E402
    ABSTAIN_PHRASE,
    SYSTEM_PROMPT,
    USER_TEMPLATE,
)
from rag.utils import (  # noqa: E402
    now_iso,
    read_jsonl,
    sha256_file,
    sha256_text,
    write_json,
)

ARMS = ["A", "B", "C", "D"]
DEFAULT_OUT_ROOT = ROOT / "artifacts" / "part_b_live"
SANITIZE_ROOTS = [
    (str(ROOT), "."),
    (str(ROOT.parent), ".."),
]


def portable(value: Any) -> Any:
    if isinstance(value, str):
        result = value
        for prefix, replacement in SANITIZE_ROOTS:
            if prefix and prefix in result:
                result = result.replace(prefix, replacement)
        return result
    if isinstance(value, list):
        return [portable(item) for item in value]
    if isinstance(value, dict):
        return {key: portable(item) for key, item in value.items()}
    return value


def _default_path(relative_to_root: str, relative_to_parent: str) -> Path:
    candidate = ROOT / relative_to_root
    if candidate.exists():
        return candidate
    return ROOT.parent / relative_to_parent


def _sanitize_manifest(value: Any) -> Any:
    return portable(value)


def _rss_mb() -> float | None:
    try:
        status = Path("/proc/self/status").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            pieces = line.split()
            if len(pieces) >= 2:
                return round(float(pieces[1]) / 1024.0, 1)
    return None


def _peak_rss_mb() -> float | None:
    if resource is None:
        return None
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)


def _file_sha(path: Path) -> str | None:
    try:
        return sha256_file(path) if path.is_file() else None
    except OSError:
        return None


def _model_hashes(embedding_path: Path, llm_path: Path) -> dict[str, Any]:
    return {
        "embedding": {
            "path": str(embedding_path),
            "pytorch_model_bin_sha256": _file_sha(embedding_path / "pytorch_model.bin"),
            "config_sha256": _file_sha(embedding_path / "config.json"),
        },
        "llm": {
            "path": str(llm_path),
            "gguf_sha256": _file_sha(llm_path),
        },
    }


def _index_metadata(index_dir: Path) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "path": str(index_dir),
        "index_faiss_sha256": _file_sha(index_dir / "index.faiss"),
        "chunks_sha256": _file_sha(index_dir / "chunks.jsonl"),
        "manifest_sha256": _file_sha(index_dir / "manifest.json"),
    }
    manifest_path = index_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            metadata["manifest"] = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return metadata


def load_cases(paths: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cases: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_path in paths:
        path = Path(raw_path).expanduser().resolve()
        rows = read_jsonl(path)
        sources.append({
            "path": str(path),
            "sha256": sha256_file(path),
            "count": len(rows),
        })
        for row in rows:
            case_id = str(row.get("case_id"))
            if case_id in seen:
                continue
            seen.add(case_id)
            cases.append(row)
    return cases, sources


def select_cases(
    cases: list[dict[str, Any]], limit: int | None, case_ids: list[str] | None
) -> list[dict[str, Any]]:
    selected = cases
    if case_ids:
        wanted = set(case_ids)
        selected = [case for case in selected if str(case.get("case_id")) in wanted]
    if limit is not None:
        selected = selected[:limit]
    return selected


def _key(case_id: str, arm: str) -> str:
    return f"{case_id}::{arm}"


def read_results(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return read_jsonl(path)


def existing_result_map(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        _key(str(record.get("case_id")), str(record.get("arm"))): record
        for record in records
    }


def pending_arm_keys(
    cases: list[dict[str, Any]],
    arms: list[str],
    existing: dict[str, dict[str, Any]],
    retry_errors: bool = False,
) -> list[tuple[str, str]]:
    pending: list[tuple[str, str]] = []
    for case in cases:
        case_id = str(case.get("case_id"))
        for arm in arms:
            key = _key(case_id, arm)
            record = existing.get(key)
            if record is None:
                pending.append((case_id, arm))
            elif retry_errors and record.get("status") != "ok":
                pending.append((case_id, arm))
    return pending


def _write_manifest(manifest_path: Path, manifest: dict[str, Any]) -> None:
    manifest["updated_at"] = now_iso()
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = manifest_path.with_suffix(".json.tmp")
    temp_path.write_text(
        json.dumps(portable(manifest), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temp_path, manifest_path)


def _append_result(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(portable(record), ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _baseline_from_record(record: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(record, dict) or record.get("status") != "ok":
        return None
    execution = record.get("execution")
    if not isinstance(execution, dict) or execution.get("status") != "ok":
        return None
    generation = execution.get("generation")
    retrieval = execution.get("retrieval")
    if not isinstance(generation, dict) or not isinstance(retrieval, dict):
        return None
    return {
        "qid": execution.get("qid"),
        "generation": copy.deepcopy(generation),
        "retrieval": copy.deepcopy(retrieval),
        "timings": copy.deepcopy(execution.get("timings")),
        "prompt": copy.deepcopy(execution.get("prompt")),
        "models": copy.deepcopy(execution.get("models")),
    }


def _score_answer(
    case: dict[str, Any],
    answer: str,
    abstain: bool,
    context_verifier: Any,
) -> dict[str, Any]:
    legacy = legacy_correct(case, answer, abstain)
    entity = entity_scoped_correct(context_verifier, case, answer, abstain)
    language = language_diagnostics(case, answer, abstain)
    correct_with_language = bool(
        legacy
        and (
            case.get("expected_behavior") != "answer"
            or language.get("matches") is True
        )
    )
    return {
        "correct": bool(legacy),
        "entity_scoped_correct": bool(entity),
        "correct_with_language": correct_with_language,
        "language": language,
        "abstained": bool(abstain),
    }


def _raw_acceptable(case: dict[str, Any], raw_answer: str, raw_abstain: bool, raw_language: dict[str, Any]) -> bool:
    raw_correct = legacy_correct(case, raw_answer, raw_abstain)
    if not raw_correct:
        return False
    if case.get("expected_behavior") != "answer":
        return True
    return raw_language.get("matches") is True


def _legacy_comparison(
    case: dict[str, Any],
    arm: str,
    raw_answer: str,
    raw_abstain: bool,
    citations: list[str],
    context_ids: list[str],
    parse_ok: bool,
    raw_response: Any,
    base_latency_s: float,
    det_support: Any,
    det_context: Any,
    det_repair: ExtractiveRepair,
) -> dict[str, Any]:
    started = time.perf_counter()
    context_out = det_context.verify(
        question=case["question"],
        answer=raw_answer,
        citations=citations,
        context_doc_ids=context_ids,
        parse_ok=parse_ok,
        raw_response=raw_response,
        qid=case.get("case_id"),
        language=case.get("language_label"),
    )
    support_out = det_support.verify(
        question=case["question"],
        answer=raw_answer,
        citations=citations,
        context_doc_ids=context_ids,
        parse_ok=parse_ok,
        raw_response=raw_response,
        qid=case.get("case_id"),
        language=case.get("language_label"),
    )
    changed = False
    reason = "not_applicable"
    if arm == "A":
        final_answer = raw_answer
        final_abstain = raw_abstain
        action = "not_checked"
        flagged = False
    elif arm == "B":
        flagged = bool(support_out.get("flagged"))
        action = support_out.get("action")
        if flagged:
            final_answer, final_abstain = ABSTAIN_PHRASE, True
        else:
            final_answer, final_abstain = raw_answer, raw_abstain
        reason = "abstain_gate" if flagged else "not_flagged"
    elif arm == "C":
        flagged = bool(context_out.get("flagged"))
        action = context_out.get("action")
        if flagged:
            final_answer, final_abstain = ABSTAIN_PHRASE, True
        else:
            final_answer, final_abstain = raw_answer, raw_abstain
        reason = "abstain_gate" if flagged else "not_flagged"
    else:
        flagged = bool(context_out.get("flagged"))
        action = context_out.get("action")
        final_answer, changed, reason = det_repair.repair(
            case["question"], raw_answer, citations, context_ids, context_out
        )
        final_abstain = detect_abstention(final_answer)
        flagged = True if changed else flagged
    elapsed = time.perf_counter() - started
    final_correct = legacy_correct(case, final_answer, final_abstain)
    if final_abstain and not detect_abstention(final_answer):
        final_abstain = True
    return {
        "arm": arm,
        "flagged": bool(flagged),
        "action": action,
        "support_status": (support_out.get("support") or {}).get("status")
        if arm == "B"
        else (context_out.get("support") or {}).get("status"),
        "scope_status": (context_out.get("scope") or {}).get("status"),
        "answer": final_answer,
        "abstain": bool(final_abstain),
        "changed": bool(changed),
        "repair_reason": reason,
        "correct": bool(final_correct),
        "latency_verify_repair_s": round(elapsed, 4),
        "latency_estimated_s": round(float(base_latency_s) + elapsed, 4),
    }


def _make_record(
    run_id: str,
    case: dict[str, Any],
    arm: str,
    execution: dict[str, Any],
    det_support: Any,
    det_context: Any,
    det_repair: ExtractiveRepair,
    cpu_start: float,
    timed_out: bool,
) -> dict[str, Any]:
    case_id = str(case.get("case_id"))
    raw_answer = execution.get("answer") or ""
    final_answer = execution.get("repaired_answer") or ""
    raw_abstain = bool((execution.get("generation") or {}).get("abstain", False)) or detect_abstention(raw_answer)
    final_abstain = bool(execution.get("abstained", False)) or detect_abstention(final_answer)
    citations = execution.get("citations") or []
    context_ids = execution.get("context_doc_ids") or []
    generation = execution.get("generation") or {}
    raw_language = language_diagnostics(case, raw_answer, raw_abstain)
    raw_acceptable = _raw_acceptable(case, raw_answer, raw_abstain, raw_language)
    scoring = _score_answer(case, final_answer, final_abstain, det_context)
    final_verification = det_context.verify(
        question=case.get("question") or "",
        answer=final_answer,
        citations=citations,
        context_doc_ids=context_ids,
        parse_ok=bool(generation.get("parse_ok", True)),
        raw_response=generation.get("raw_response"),
        qid=case_id,
        language=case.get("language_label"),
    )
    verifier_action = execution.get("verifier_action")
    flagged = verifier_action == "flag" if arm in {"B", "C", "D"} else None
    if arm in {"B", "C", "D"}:
        tp = bool(flagged and not raw_acceptable)
        fp = bool(flagged and raw_acceptable)
        fn = bool((not flagged) and not raw_acceptable)
        tn = bool((not flagged) and raw_acceptable)
    else:
        tp = fp = fn = tn = None
    repair = {
        "changed": bool(execution.get("repair_changed", False)),
        "reason": execution.get("repair_reason"),
        "details": execution.get("repair_details") or {},
    }
    repair_attempted = bool(
        arm == "D"
        and (repair["changed"] or repair["reason"] not in {"not_flagged", "not_applicable"})
    )
    repair_success = bool(repair_attempted and scoring["correct"])
    final_support_status = ((final_verification.get("support") or {}).get("status"))
    unsupported_repair = bool(
        repair["changed"]
        and not final_abstain
        and final_support_status not in {"supported", "not_checked"}
    )
    evidence_grounded = bool(
        not final_abstain and final_support_status == "supported"
    )
    timings = execution.get("timings") or {}
    base_latency_s = 0.0
    if isinstance(timings, dict) and isinstance(timings.get("total_ms"), (int, float)):
        base_latency_s = float(timings["total_ms"]) / 1000.0
    if base_latency_s <= 0:
        base_latency_s = float(execution.get("pipeline_elapsed_s", 0.0) or 0.0)
    legacy = _legacy_comparison(
        case,
        arm,
        raw_answer,
        raw_abstain,
        citations,
        context_ids,
        bool(generation.get("parse_ok", True)),
        generation.get("raw_response"),
        base_latency_s,
        det_support,
        det_context,
        det_repair,
    )
    baseline = {
        "correct": legacy_correct(case, raw_answer, raw_abstain),
        "language": raw_language,
        "acceptable": raw_acceptable,
    }
    extracted_claims = execution.get("extracted_claims")
    if not isinstance(extracted_claims, list) or not extracted_claims:
        try:
            intent = det_context.parse_intent(case.get("question") or "")
            from diagnose_fix.semantic import decompose_claims  # noqa: E402

            extracted_claims = decompose_claims(raw_answer, intent, det_context)
        except Exception:
            extracted_claims = []
    verification = execution.get("verifier_details")
    semantic = None
    claim_results: list[Any] = list(execution.get("claim_results") or [])
    if isinstance(verification, dict):
        semantic = verification.get("semantic_analysis")
        if not claim_results:
            claim_results = (verification.get("support") or {}).get("claim_results", [])
    record = {
        "run_id": run_id,
        "case_id": case_id,
        "arm": arm,
        "status": execution.get("status", "error"),
        "timestamp_utc": execution.get("timestamp_utc") or now_iso(),
        "case": {
            "case_id": case_id,
            "split": case.get("split"),
            "category": case.get("category"),
            "lang_tag": case.get("lang_tag"),
            "language_label": case.get("language_label"),
            "question": case.get("question"),
            "expected": case.get("expected"),
            "expected_behavior": case.get("expected_behavior"),
            "source_doc_ids": case.get("source_doc_ids"),
        },
        "question": case.get("question"),
        "language_label": case.get("language_label"),
        "retrieved_doc_ids": execution.get("retrieved_doc_ids") or [],
        "context_doc_ids": context_ids,
        "raw_answer": raw_answer,
        "generated_answer": raw_answer,
        "final_answer": final_answer,
        "citations": citations,
        "extracted_claims": extracted_claims,
        "claim_results": claim_results,
        "verification": verification,
        "semantic_analysis": semantic,
        "repair": repair,
        "scoring": scoring,
        "correctness": scoring["correct"],
        "abstention": final_abstain,
        "raw_baseline": baseline,
        "verification_metrics": {
            "flagged": flagged,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
        },
        "repair_metrics": {
            "attempted": repair_attempted,
            "success": repair_success,
            "unsupported": unsupported_repair,
            "evidence_grounded": evidence_grounded,
        },
        "final_verification": {
            "verifier_version": final_verification.get("verifier_version"),
            "action": final_verification.get("action"),
            "support_status": final_support_status,
            "scope_status": (final_verification.get("scope") or {}).get("status"),
            "language_status": (final_verification.get("language_check") or {}).get("status"),
        },
        "legacy_comparison": legacy,
        "latency": {
            "pipeline_elapsed_s": execution.get("pipeline_elapsed_s"),
            "latency_s": execution.get("latency_s"),
            "base_retrieval_generation_s": round(base_latency_s, 4),
            "verification_model_ms": (
                (semantic or {}).get("latency_ms")
                if isinstance(semantic, dict)
                else None
            ),
        },
        "resource": {
            "cpu_time_s": round(time.process_time() - cpu_start, 4),
            "rss_mb": _rss_mb(),
            "peak_rss_mb": _peak_rss_mb(),
        },
        "timed_out": bool(timed_out),
        "error": execution.get("verifier_reason")
        if execution.get("status") != "ok"
        else None,
        "errors": execution.get("errors") or [],
        "execution": execution,
    }
    return record


def _run_with_timeout(pipeline: Any, kwargs: dict[str, Any], timeout_s: float | None) -> tuple[dict[str, Any], bool]:
    if not timeout_s or timeout_s <= 0:
        return pipeline.run_pipeline(**kwargs), False
    use_signal = hasattr(signal, "SIGALRM") and hasattr(signal, "setitimer")
    previous_handler = None

    def _handler(_signum, _frame):
        raise TimeoutError(f"execution exceeded {timeout_s}s timeout")

    if use_signal:
        previous_handler = signal.getsignal(signal.SIGALRM)
        signal.signal(signal.SIGALRM, _handler)
        signal.setitimer(signal.ITIMER_REAL, float(timeout_s))
    try:
        result = pipeline.run_pipeline(**kwargs)
        return result, False
    except TimeoutError as exc:
        return {
            "status": "error",
            "source": "live",
            "question": kwargs.get("question"),
            "language": kwargs.get("language"),
            "arm": kwargs.get("arm"),
            "answer": "",
            "repaired_answer": "",
            "abstained": False,
            "verifier_action": "error",
            "verifier_reason": str(exc),
            "retrieved_doc_ids": [],
            "retrieved_documents": [],
            "citations": [],
            "context_doc_ids": [],
            "generation": {},
            "latency_s": float(timeout_s),
            "pipeline_elapsed_s": float(timeout_s),
            "repair_changed": False,
            "repair_reason": "pipeline_error",
            "verifier_details": None,
            "errors": [str(exc)],
        }, True
    finally:
        if use_signal:
            signal.setitimer(signal.ITIMER_REAL, 0)
            if previous_handler is not None:
                signal.signal(signal.SIGALRM, previous_handler)


def run_benchmark_loop(
    pipeline: Any,
    cases: list[dict[str, Any]],
    arms: list[str],
    run_id: str,
    run_dir: Path,
    manifest: dict[str, Any],
    *,
    generation_mode: str = "shared",
    resume: bool = False,
    retry_errors: bool = False,
    timeout_s: float | None = None,
    documents: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Execute pending arm/case combinations with resumable persistence."""
    if generation_mode not in {"shared", "independent"}:
        raise ValueError("generation_mode must be 'shared' or 'independent'")
    results_path = run_dir / "results.jsonl"
    manifest_path = run_dir / "run_manifest.json"
    records = read_results(results_path) if resume else []
    if not resume:
        manifest["records_existing_at_start"] = 0
    existing = existing_result_map(records)
    pending = pending_arm_keys(cases, arms, existing, retry_errors=retry_errors)
    pending_keys = {_key(case_id, arm) for case_id, arm in pending}
    manifest.setdefault("attempted_keys", [])
    for case_id, arm in pending:
        key = _key(case_id, arm)
        if key not in manifest["attempted_keys"]:
            manifest["attempted_keys"].append(key)
    manifest["status"] = "running"
    manifest["selected_case_ids"] = [str(case.get("case_id")) for case in cases]
    manifest["arms"] = arms
    manifest["generation_mode"] = generation_mode
    _write_manifest(manifest_path, manifest)

    det_support = build_verifier("support_only")
    det_context = build_verifier("context_aware")
    det_repair = ExtractiveRepair(det_context)
    cases_by_id = {str(case.get("case_id")): case for case in cases}
    try:
        for case in cases:
            case_id = str(case.get("case_id"))
            case_pending = [arm for arm in arms if _key(case_id, arm) in pending_keys]
            if not case_pending:
                continue
            baseline = None
            if generation_mode == "shared":
                a_record = existing.get(_key(case_id, "A"))
                if a_record is not None:
                    baseline = _baseline_from_record(a_record)
                elif "A" in case_pending:
                    baseline = None
            if "A" in case_pending:
                cpu_start = time.process_time()
                started = time.perf_counter()
                execution, timed_out = _run_with_timeout(
                    pipeline,
                    {
                        "question": case["question"],
                        "language": case.get("language_label"),
                        "arm": "A",
                    },
                    timeout_s,
                )
                execution = dict(execution or {})
                execution.setdefault("status", "error")
                execution.setdefault("pipeline_elapsed_s", round(time.perf_counter() - started, 4))
                execution.setdefault("timestamp_utc", now_iso())
                record = _make_record(
                    run_id, case, "A", execution, det_support, det_context, det_repair,
                    cpu_start, timed_out,
                )
                _append_result(results_path, record)
                records.append(record)
                existing[_key(case_id, "A")] = record
                if generation_mode == "shared" and record.get("status") == "ok":
                    baseline = _baseline_from_record(record)
                _update_progress(manifest_path, manifest, records, cases, arms)
            if "A" in case_pending:
                case_pending = [arm for arm in case_pending if arm != "A"]
            for arm in case_pending:
                if generation_mode == "independent":
                    baseline_for_arm = None
                else:
                    baseline_for_arm = baseline
                cpu_start = time.process_time()
                started = time.perf_counter()
                call_kwargs = {
                    "question": case["question"],
                    "language": case.get("language_label"),
                    "arm": arm,
                }
                if baseline_for_arm is not None:
                    call_kwargs["baseline_record"] = baseline_for_arm
                execution, timed_out = _run_with_timeout(
                    pipeline, call_kwargs, timeout_s
                )
                execution = dict(execution or {})
                execution.setdefault("status", "error")
                execution.setdefault("pipeline_elapsed_s", round(time.perf_counter() - started, 4))
                execution.setdefault("timestamp_utc", now_iso())
                record = _make_record(
                    run_id, case, arm, execution, det_support, det_context, det_repair,
                    cpu_start, timed_out,
                )
                _append_result(results_path, record)
                records.append(record)
                existing[_key(case_id, arm)] = record
                _update_progress(manifest_path, manifest, records, cases, arms)
    except KeyboardInterrupt:
        manifest["status"] = "interrupted"
        _update_progress(manifest_path, manifest, records, cases, arms)
        raise
    finally:
        _update_progress(
            manifest_path, manifest, records, cases, arms, final=True
        )
    return records


def _update_progress(
    manifest_path: Path,
    manifest: dict[str, Any],
    records: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    arms: list[str],
    *,
    final: bool = False,
) -> None:
    expected_keys = [_key(str(case.get("case_id")), arm) for case in cases for arm in arms]
    latest = existing_result_map(records)
    ok_keys = [key for key in expected_keys if latest.get(key, {}).get("status") == "ok"]
    failed_keys = [
        key for key in expected_keys
        if key in latest and latest[key].get("status") != "ok"
    ]
    unfinished = [key for key in expected_keys if key not in latest]
    manifest["progress"] = {
        "expected_executions": len(expected_keys),
        "saved_records": len(latest),
        "completed_ok": len(ok_keys),
        "failed": len(failed_keys),
        "unfinished": len(unfinished),
        "failed_keys": failed_keys[:50],
        "unfinished_sample": unfinished[:20],
    }
    if final:
        if unfinished:
            manifest["status"] = "incomplete"
        elif failed_keys:
            manifest["status"] = "complete_with_failures"
        else:
            manifest["status"] = "complete"
        manifest["completed_at"] = now_iso()
    _write_manifest(manifest_path, manifest)


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    return float(statistics.median(values))


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(sum(values) / len(values))


def _metric_bucket(records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    ok = [r for r in records if r.get("status") == "ok"]
    n_ok = len(ok)
    answerable = [r for r in ok if r.get("case", {}).get("expected_behavior") == "answer"]
    abstain_expected = [r for r in ok if r.get("case", {}).get("expected_behavior") == "abstain"]
    answered_answerable = [r for r in answerable if not r.get("abstention")]
    non_abstained = [r for r in ok if not r.get("abstention")]

    def count(rows: list[dict[str, Any]], path: tuple[str, ...]) -> int:
        value_rows = 0
        for row in rows:
            current: Any = row
            for key in path:
                if not isinstance(current, dict):
                    current = None
                    break
                current = current.get(key)
            if current:
                value_rows += 1
        return value_rows

    correct_n = count(ok, ("scoring", "correct"))
    entity_n = count(ok, ("scoring", "entity_scoped_correct"))
    correct_lang_n = count(ok, ("scoring", "correct_with_language"))
    false_abstention = sum(1 for r in answerable if r.get("abstention"))
    unsafe = sum(1 for r in abstain_expected if not r.get("abstention"))
    lang_mismatch = sum(
        1
        for r in answered_answerable
        if (r.get("scoring", {}).get("language") or {}).get("status") == "mismatch"
    )
    repair_attempts = [r for r in ok if r.get("repair_metrics", {}).get("attempted")]
    repair_success = sum(1 for r in repair_attempts if r.get("repair_metrics", {}).get("success"))
    unsupported_repairs = sum(
        1 for r in repair_attempts if r.get("repair_metrics", {}).get("unsupported")
    )
    grounded = sum(
        1 for r in non_abstained if r.get("repair_metrics", {}).get("evidence_grounded")
    )
    tp = sum(1 for r in ok if r.get("verification_metrics", {}).get("tp"))
    fp = sum(1 for r in ok if r.get("verification_metrics", {}).get("fp"))
    fn = sum(1 for r in ok if r.get("verification_metrics", {}).get("fn"))
    tn = sum(1 for r in ok if r.get("verification_metrics", {}).get("tn"))
    latencies = [
        float(r.get("latency", {}).get("pipeline_elapsed_s"))
        for r in records
        if isinstance(r.get("latency", {}).get("pipeline_elapsed_s"), (int, float))
    ]
    verification_latencies = [
        float(r.get("latency", {}).get("verification_model_ms"))
        for r in ok
        if isinstance(r.get("latency", {}).get("verification_model_ms"), (int, float))
    ]
    cpu_values = [
        float(r.get("resource", {}).get("cpu_time_s"))
        for r in records
        if isinstance(r.get("resource", {}).get("cpu_time_s"), (int, float))
    ]
    rss_values = [
        float(r.get("resource", {}).get("rss_mb"))
        for r in records
        if isinstance(r.get("resource", {}).get("rss_mb"), (int, float))
    ]
    by_language: dict[str, Any] = {}
    by_language_raw: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        by_language_raw[str(row.get("language_label"))].append(row)
    for language, rows in sorted(by_language_raw.items()):
        ok_rows = [r for r in rows if r.get("status") == "ok"]
        by_language[language] = {
            "total": len(rows),
            "completed_ok": len(ok_rows),
            "accuracy": (sum(1 for r in ok_rows if r.get("correctness")) / len(ok_rows)) if ok_rows else None,
            "correct_with_language_accuracy": (
                sum(1 for r in ok_rows if r.get("scoring", {}).get("correct_with_language")) / len(ok_rows)
                if ok_rows else None
            ),
            "abstention_rate": (
                sum(1 for r in ok_rows if r.get("abstention")) / len(ok_rows)
                if ok_rows else None
            ),
        }
    categories = sorted({str(r.get("case", {}).get("category")) for r in records})
    by_category = {}
    for category in categories:
        rows = [r for r in records if str(r.get("case", {}).get("category")) == category]
        ok_rows = [r for r in rows if r.get("status") == "ok"]
        by_category[category] = {
            "total": len(rows),
            "completed_ok": len(ok_rows),
            "accuracy": (sum(1 for r in ok_rows if r.get("correctness")) / len(ok_rows)) if ok_rows else None,
            "correct_with_language_accuracy": (
                sum(1 for r in ok_rows if r.get("scoring", {}).get("correct_with_language")) / len(ok_rows)
                if ok_rows else None
            ),
        }
    multi_doc_rows = [
        r for r in ok if r.get("case", {}).get("category") == "multi_doc"
    ]
    multi_entity_rows = [
        r for r in ok
        if len({
            check.get("doc_id")
            for check in ((r.get("case", {}).get("expected") or {}).get("checks") or [])
            if isinstance(check, dict)
        }) > 1
    ]
    escalated = [r for r in ok if isinstance(r.get("semantic_analysis"), dict) and r["semantic_analysis"].get("status") == "escalated"]
    semantic_usable = [r for r in escalated if r["semantic_analysis"].get("usable")]
    semantic_counts = Counter(
        str(r["semantic_analysis"].get("verdict"))
        for r in escalated
    )
    semantic_cache_hits = sum(
        1 for r in escalated if r["semantic_analysis"].get("cache_hit")
    )
    semantic_model_latencies = [
        float(r["semantic_analysis"].get("model_latency_ms", 0.0) or 0.0)
        for r in escalated
        if not r["semantic_analysis"].get("cache_hit")
    ]
    return {
        "total_attempted": total,
        "completed_ok": n_ok,
        "failures": total - n_ok,
        "failure_rate": ((total - n_ok) / total) if total else None,
        "accuracy": (correct_n / n_ok) if n_ok else None,
        "correct": correct_n,
        "entity_scoped_accuracy": (entity_n / n_ok) if n_ok else None,
        "correct_with_language_accuracy": (correct_lang_n / n_ok) if n_ok else None,
        "abstention_rate": (
            sum(1 for r in ok if r.get("abstention")) / n_ok if n_ok else None
        ),
        "false_abstention_rate_on_answerable": (
            false_abstention / len(answerable) if answerable else None
        ),
        "unsafe_answer_rate_on_abstain_expected": (
            unsafe / len(abstain_expected) if abstain_expected else None
        ),
        "language_mismatch_rate_on_answered_answerable": (
            lang_mismatch / len(answered_answerable) if answered_answerable else None
        ),
        "verification_precision": (
            tp / (tp + fp) if (tp + fp) else None
        ),
        "verification_recall": (
            tp / (tp + fn) if (tp + fn) else None
        ),
        "verification_confusion": {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "positive_definition": "verifier flagged raw answer",
            "actual_positive_definition": "raw answer not acceptable (factually wrong or language mismatch on answerable case)",
        },
        "repair_attempts": len(repair_attempts),
        "repair_successes": repair_success,
        "repair_success_rate": (
            repair_success / len(repair_attempts) if repair_attempts else None
        ),
        "unsupported_repairs": unsupported_repairs,
        "unsupported_repair_rate": (
            unsupported_repairs / len(repair_attempts) if repair_attempts else None
        ),
        "evidence_grounding_rate": (
            grounded / len(non_abstained) if non_abstained else None
        ),
        "evidence_grounding_denominator": len(non_abstained),
        "multi_doc_accuracy": (
            sum(1 for r in multi_doc_rows if r.get("correctness")) / len(multi_doc_rows)
            if multi_doc_rows else None
        ),
        "multi_doc_count": len(multi_doc_rows),
        "multi_entity_accuracy": (
            sum(1 for r in multi_entity_rows if r.get("correctness")) / len(multi_entity_rows)
            if multi_entity_rows else None
        ),
        "multi_entity_count": len(multi_entity_rows),
        "latency_mean_s": _mean(latencies),
        "latency_median_s": _median(latencies),
        "verification_model_latency_mean_ms": _mean(verification_latencies),
        "cpu_time_mean_s": _mean(cpu_values),
        "rss_mean_mb": _mean(rss_values),
        "rss_max_mb": max(rss_values) if rss_values else None,
        "semantic_escalated_executions": len(escalated),
        "semantic_usable_executions": len(semantic_usable),
        "semantic_cache_hits": semantic_cache_hits,
        "semantic_model_calls": len(semantic_model_latencies),
        "semantic_model_latency_mean_ms": _mean(semantic_model_latencies),
        "semantic_model_latency_median_ms": (
            _median(semantic_model_latencies) if semantic_model_latencies else None
        ),
        "semantic_verdict_counts": dict(semantic_counts),
        "by_language": by_language,
        "by_category": by_category,
    }


def _legacy_bucket(records: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [r for r in records if r.get("status") == "ok" and isinstance(r.get("legacy_comparison"), dict)]
    total = len(ok)
    answerable = [r for r in ok if r.get("case", {}).get("expected_behavior") == "answer"]
    abstain_expected = [r for r in ok if r.get("case", {}).get("expected_behavior") == "abstain"]
    answered_answerable = [
        r for r in ok
        if r.get("case", {}).get("expected_behavior") == "answer"
        and not r["legacy_comparison"].get("abstain")
    ]
    correct_n = sum(1 for r in ok if r["legacy_comparison"].get("correct"))
    flagged_rows = [r for r in ok if r["legacy_comparison"].get("flagged")]
    tp = sum(
        1 for r in ok
        if r["legacy_comparison"].get("flagged")
        and not (r.get("raw_baseline") or {}).get("acceptable")
    )
    fp = sum(
        1 for r in ok
        if r["legacy_comparison"].get("flagged")
        and (r.get("raw_baseline") or {}).get("acceptable")
    )
    fn = sum(
        1 for r in ok
        if not r["legacy_comparison"].get("flagged")
        and not (r.get("raw_baseline") or {}).get("acceptable")
    )
    repair_attempts = [
        r for r in ok
        if r.get("arm") == "D"
        and (
            r["legacy_comparison"].get("changed")
            or r["legacy_comparison"].get("repair_reason") not in {"not_flagged", "not_applicable"}
        )
    ]
    repair_success = sum(1 for r in repair_attempts if r["legacy_comparison"].get("correct"))
    latencies = [
        float(r["legacy_comparison"].get("latency_estimated_s"))
        for r in ok
        if isinstance(r["legacy_comparison"].get("latency_estimated_s"), (int, float))
    ]
    verify_latencies = [
        float(r["legacy_comparison"].get("latency_verify_repair_s"))
        for r in ok
        if isinstance(r["legacy_comparison"].get("latency_verify_repair_s"), (int, float))
    ]
    return {
        "completed_ok": total,
        "accuracy": (correct_n / total) if total else None,
        "correct": correct_n,
        "abstention_rate": (
            sum(1 for r in ok if r["legacy_comparison"].get("abstain")) / total
            if total else None
        ),
        "false_abstention_rate_on_answerable": (
            sum(1 for r in answerable if r["legacy_comparison"].get("abstain")) / len(answerable)
            if answerable else None
        ),
        "unsafe_answer_rate_on_abstain_expected": (
            sum(1 for r in abstain_expected if not r["legacy_comparison"].get("abstain")) / len(abstain_expected)
            if abstain_expected else None
        ),
        "verification_precision": tp / (tp + fp) if (tp + fp) else None,
        "verification_recall": tp / (tp + fn) if (tp + fn) else None,
        "verification_confusion": {"tp": tp, "fp": fp, "fn": fn},
        "repair_attempts": len(repair_attempts),
        "repair_successes": repair_success,
        "repair_success_rate": (
            repair_success / len(repair_attempts) if repair_attempts else None
        ),
        "verification_latency_mean_s": _mean(verify_latencies),
        "latency_mean_s": _mean(latencies),
        "latency_median_s": _median(latencies),
    }


def summarize_records(
    records: list[dict[str, Any]],
    cases: list[dict[str, Any]],
    arms: list[str],
) -> dict[str, Any]:
    expected_keys = [_key(str(case.get("case_id")), arm) for case in cases for arm in arms]
    latest = existing_result_map(records)
    by_arm_records = {
        arm: [latest[key] for key in expected_keys if key.endswith(f"::{arm}") and key in latest]
        for arm in arms
    }
    by_arm: dict[str, Any] = {}
    for arm in arms:
        rows = by_arm_records[arm]
        live = _metric_bucket(rows)
        live["by_language"] = {
            language: _metric_bucket([r for r in rows if str(r.get("language_label")) == language])
            for language in sorted({str(r.get("language_label")) for r in rows})
        } if rows else {}
        live["legacy_comparison"] = _legacy_bucket(rows)
        live["unfinished"] = len([
            key for key in expected_keys
            if key.endswith(f"::{arm}") and key not in latest
        ])
        by_arm[arm] = live
    expected_total = len(expected_keys)
    attempted = sum(1 for key in expected_keys if key in latest)
    ok_total = sum(1 for key in expected_keys if latest.get(key, {}).get("status") == "ok")
    failed_keys = [
        key for key in expected_keys
        if key in latest and latest[key].get("status") != "ok"
    ]
    unfinished_keys = [key for key in expected_keys if key not in latest]
    comparison: dict[str, Any] = {}
    for arm in arms:
        live = by_arm[arm]
        legacy = live["legacy_comparison"]
        comparison[arm] = {
            "live_accuracy": live["accuracy"],
            "legacy_accuracy": legacy.get("accuracy"),
            "live_correct_with_language_accuracy": live["correct_with_language_accuracy"],
            "live_abstention_rate": live["abstention_rate"],
            "legacy_abstention_rate": legacy.get("abstention_rate"),
            "live_verification_precision": live["verification_precision"],
            "legacy_verification_precision": legacy.get("verification_precision"),
            "live_verification_recall": live["verification_recall"],
            "legacy_verification_recall": legacy.get("verification_recall"),
            "live_repair_success_rate": live["repair_success_rate"],
            "legacy_repair_success_rate": legacy.get("repair_success_rate"),
            "live_unsupported_repair_rate": live["unsupported_repair_rate"],
            "live_latency_mean_s": live["latency_mean_s"],
            "legacy_latency_mean_s": legacy.get("latency_mean_s"),
            "legacy_note": "Legacy results are deterministic verifier/repair evaluations on the same live raw answers; they are not separate live generations.",
        }
    return {
        "created_at": now_iso(),
        "expected_executions": expected_total,
        "attempted_executions": attempted,
        "completed_ok": ok_total,
        "failed_executions": len(failed_keys),
        "unfinished_executions": len(unfinished_keys),
        "failed_keys": failed_keys,
        "unfinished_keys": unfinished_keys,
        "by_arm": by_arm,
        "old_vs_new": comparison,
        "metric_definitions": {
            "accuracy": "legacy correct (numeric values/polarity/abstention) / completed_ok",
            "correct_with_language_accuracy": "legacy correct and language matched/neutral on answerable / completed_ok",
            "verification_precision": "flagged raw answers that are unacceptable / all flagged raw answers; unacceptable = incorrect or language mismatch",
            "verification_recall": "flagged raw answers that are unacceptable / all unacceptable raw answers",
            "repair_success_rate": "correct final answers / arm D repair attempts (flagged or changed)",
            "unsupported_repair_rate": "changed non-abstention arm D answers whose deterministic final evidence support is not supported / repair attempts",
            "evidence_grounding_rate": "non-abstained final answers with deterministic support supported / all non-abstained completed answers",
            "latency_medians": "pipeline wall seconds (mean/median) from recorded executions",
        },
    }


def write_reports(run_dir: Path, manifest: dict[str, Any], summary: dict[str, Any]) -> None:
    write_json(run_dir / "summary.json", portable(summary))
    lines = [
        "# Live A/B/C/D Benchmark Report",
        "",
        f"- Run: `{manifest.get('run_id')}`",
        f"- Status: `{manifest.get('status')}`",
        f"- Generation mode: `{manifest.get('generation_mode')}`",
        f"- Attempted / expected: {summary['attempted_executions']}/{summary['expected_executions']}",
        f"- Completed OK: {summary['completed_ok']}; failed: {summary['failed_executions']}; unfinished: {summary['unfinished_executions']}",
        f"- Semantic version: `{manifest.get('semantic_version')}`; verifier version: `{manifest.get('verifier_version')}`",
        f"- Cases: " + ", ".join(
            f"`{source.get('path')}` ({source.get('count')} cases, SHA-256 `{source.get('sha256')}`)"
            for source in manifest.get("cases", [])
        ),
        "",
        "## Live Arm Results",
        "",
        "Metrics use completed-OK executions as denominators unless stated. Verification precision/recall use "
        "raw-answer unacceptability (incorrect fact or language mismatch) as ground truth; they are proxy labels, "
        "not gold verifier annotations.",
        "",
        "| arm | ok/total | accuracy | correct+language | abstention | false abstain (answerable) | unsafe (abstain expected) | verification P/R | repair success | unsupported repair | latency mean/median s |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|",
    ]
    report_arms = [arm for arm in ARMS if arm in summary["by_arm"]]
    for arm in report_arms:
        bucket = summary["by_arm"][arm]
        attempts = bucket["total_attempted"]
        expected = attempts + bucket["unfinished"] if attempts + bucket["unfinished"] else 0
        fmt = lambda v, nd=4: "N/A" if v is None else f"{v:.{nd}f}"
        lines.append(
            f"| {arm} | {bucket['completed_ok']}/{attempts} | {fmt(bucket['accuracy'])} | "
            f"{fmt(bucket['correct_with_language_accuracy'])} | {fmt(bucket['abstention_rate'])} | "
            f"{fmt(bucket['false_abstention_rate_on_answerable'])} | "
            f"{fmt(bucket['unsafe_answer_rate_on_abstain_expected'])} | "
            f"{fmt(bucket['verification_precision'], 3)}/{fmt(bucket['verification_recall'], 3)} | "
            f"{fmt(bucket['repair_success_rate'], 3)} | {fmt(bucket['unsupported_repair_rate'], 3)} | "
            f"{fmt(bucket['latency_mean_s'], 2)} / {fmt(bucket['latency_median_s'], 2)} |"
        )
    lines += [
        "",
        "## Per Language Accuracy (live)",
        "",
        "| arm | language | ok | accuracy | correct+language | abstention |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for arm in report_arms:
        for language, bucket in summary["by_arm"][arm]["by_language"].items():
            if not bucket["completed_ok"]:
                continue
            fmt = lambda v: "N/A" if v is None else f"{v:.4f}"
            lines.append(
                f"| {arm} | {language} | {bucket['completed_ok']} | {fmt(bucket['accuracy'])} | "
                f"{fmt(bucket['correct_with_language_accuracy'])} | {fmt(bucket['abstention_rate'])} |"
            )
    lines += [
        "",
        "## Subsets (live)",
        "",
        "| arm | multi-doc accuracy (n) | multi-entity accuracy (n) | evidence grounding (n answered) |",
        "|---|---:|---:|---:|",
    ]
    for arm in report_arms:
        b = summary["by_arm"][arm]
        fmt = lambda v: "N/A" if v is None else f"{v:.4f}"
        lines.append(
            f"| {arm} | {fmt(b['multi_doc_accuracy'])} ({b['multi_doc_count']}) | "
            f"{fmt(b['multi_entity_accuracy'])} ({b['multi_entity_count']}) | "
            f"{fmt(b['evidence_grounding_rate'])} ({b['evidence_grounding_denominator']}) |"
        )
    lines += [
        "",
        "## Old Deterministic Comparison (derived on identical live raw answers)",
        "",
        "| arm | live accuracy | legacy accuracy | live verification P/R | legacy verification P/R | live repair success | legacy repair success | live latency mean | legacy latency mean |",
        "|---|---:|---:|---|---|---:|---:|---:|---:|",
    ]
    for arm in report_arms:
        cmp = summary["old_vs_new"][arm]
        fmt = lambda v, nd=4: "N/A" if v is None else f"{v:.{nd}f}"
        lines.append(
            f"| {arm} | {fmt(cmp['live_accuracy'])} | {fmt(cmp['legacy_accuracy'])} | "
            f"{fmt(cmp['live_verification_precision'], 3)}/{fmt(cmp['live_verification_recall'], 3)} | "
            f"{fmt(cmp['legacy_verification_precision'], 3)}/{fmt(cmp['legacy_verification_recall'], 3)} | "
            f"{fmt(cmp['live_repair_success_rate'], 3)} | {fmt(cmp['legacy_repair_success_rate'], 3)} | "
            f"{fmt(cmp['live_latency_mean_s'], 2)} | {fmt(cmp['legacy_latency_mean_s'], 2)} |"
        )
    semantic_bits = []
    for arm in report_arms:
        b = summary["by_arm"][arm]
        semantic_bits.append(
            f"{arm}: escalated {b['semantic_escalated_executions']}, usable {b['semantic_usable_executions']}, model calls {b['semantic_model_calls']}, cache hits {b['semantic_cache_hits']}, verdicts {b['semantic_verdict_counts']}"
        )
    lines += [
        "",
        "## Semantic Backend Usage",
        "",
        "- " + "; ".join(semantic_bits),
        "- Semantic calls are selectively escalated when deterministic support is inconclusive/complex (or per configured policy); skipped calls are recorded as `not_escalated`.",
        "",
        "## Failures and Unfinished",
        "",
        f"- Failed keys: `{summary['failed_keys']}`",
        f"- Unfinished keys: `{summary['unfinished_keys'][:50]}` (total {len(summary['unfinished_keys'])})",
        "",
        "## Reproducibility",
        "",
        "- Model/config/index metadata and file hashes are in `run_manifest.json`.",
        "- Per-execution raw outputs, retrieved documents, citations, extracted claims, claim verification, semantic analysis, repair decisions, final verification, latency and errors are in `results.jsonl`.",
        "- Legacy comparison uses the deterministic verifier/repair implementation on the same captured live raw answers and is not presented as a separate live run.",
        "",
    ]
    (run_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")


def build_pipeline(args: argparse.Namespace) -> tuple[Any, dict[str, Any]]:
    index_dir = Path(args.index_dir).expanduser().resolve()
    embedding_path = Path(args.embedding_model).expanduser().resolve()
    llm_path = Path(args.llm_model).expanduser().resolve()
    if not index_dir.is_dir() or not (index_dir / "index.faiss").is_file():
        raise FileNotFoundError(f"FAISS index directory missing or incomplete: {index_dir}")
    if not embedding_path.exists():
        raise FileNotFoundError(f"Embedding model path missing: {embedding_path}")
    if not llm_path.is_file():
        raise FileNotFoundError(f"LLM model file missing: {llm_path}")
    cfg = ExperimentConfig(
        embedding=EmbeddingConfig(model_path=str(embedding_path)),
        llm=LLMConfig(model_path=str(llm_path)),
    )
    pipeline = LivePipeline.from_config(
        cfg,
        str(index_dir),
        semantic_mode=args.semantic_mode,
        semantic_policy=args.semantic_policy,
    )
    metadata = {
        "config": cfg.to_dict(),
        "model_hashes": None if getattr(args, "skip_model_hash", False) else _model_hashes(embedding_path, llm_path),
        "index": _index_metadata(index_dir),
        "pipeline": pipeline.info(),
        "rag": pipeline.rag.info() if hasattr(pipeline.rag, "info") else None,
        "prompt": {
            "system_prompt": SYSTEM_PROMPT,
            "user_template": USER_TEMPLATE,
            "system_sha256": sha256_text(SYSTEM_PROMPT),
            "user_template_sha256": sha256_text(USER_TEMPLATE),
        },
        "versions": {
            "verifier_version": VERIFIER_VERSION,
            "hybrid_verifier_version": HYBRID_VERIFIER_VERSION,
            "semantic_version": SEMANTIC_VERSION,
        },
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "argv": sys.argv,
        },
    }
    return pipeline, metadata


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", nargs="+", required=True)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--out-root", default=str(DEFAULT_OUT_ROOT))
    parser.add_argument("--index-dir", default=str(_default_path("artifacts/index", "artifacts/index")))
    parser.add_argument("--embedding-model", default=str(_default_path("models/bge-m3", "models/bge-m3")))
    parser.add_argument("--llm-model", default=str(
        _default_path(
            "models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
            "models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        )
    ))
    parser.add_argument("--arms", default="ABCD")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--case-ids", nargs="*", default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--retry-errors", action="store_true")
    parser.add_argument("--generation-mode", choices=["shared", "independent"], default="shared")
    parser.add_argument("--semantic-mode", choices=["hybrid", "deterministic"], default="hybrid")
    parser.add_argument("--semantic-policy", choices=["selective", "always", "off"], default="selective")
    parser.add_argument("--per-execution-timeout-s", type=float, default=None)
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--skip-model-hash", action="store_true")
    args = parser.parse_args()

    arms = [arm for arm in str(args.arms).upper() if arm in ARMS]
    if not arms:
        parser.error("--arms must contain at least one of A, B, C, D")
    all_cases, sources = load_cases(args.cases)
    selected_cases = select_cases(all_cases, args.limit, args.case_ids)
    if not selected_cases:
        parser.error("No cases selected")
    run_id = args.run_id or datetime.now(timezone.utc).strftime(
        "live_%Y%m%dT%H%M%SZ"
    )
    run_dir = Path(args.out_root).expanduser() / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    results_path = run_dir / "results.jsonl"
    manifest_path = run_dir / "run_manifest.json"
    if args.report_only:
        if not manifest_path.is_file() or not results_path.is_file():
            raise SystemExit(f"No saved run found at {run_dir}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        records = read_results(results_path)
        summary = summarize_records(records, selected_cases, arms)
        write_reports(run_dir, manifest, summary)
        print(f"Wrote report for {run_dir}")
        return
    if results_path.exists() and results_path.stat().st_size > 0 and not args.resume:
        raise SystemExit(
            f"Run already has results at {results_path}; pass --resume or choose a new --run-id"
        )
    try:
        pipeline, metadata = build_pipeline(args)
    except Exception as exc:
        manifest = {
            "run_id": run_id,
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "status": "blocked_error",
            "error": f"{type(exc).__name__}: {exc}",
            "generation_mode": args.generation_mode,
            "semantic_mode": args.semantic_mode,
            "semantic_policy": args.semantic_policy,
            "cases": sources,
            "selected_case_count": len(selected_cases),
            "selected_case_ids": [str(c.get("case_id")) for c in selected_cases],
            "arms": arms,
            "arguments": vars(args),
            "versions": {
                "verifier_version": VERIFIER_VERSION,
                "hybrid_verifier_version": HYBRID_VERIFIER_VERSION,
                "semantic_version": SEMANTIC_VERSION,
            },
        }
        if not args.skip_model_hash:
            manifest["model_hashes"] = portable(_model_hashes(
                Path(args.embedding_model).expanduser().resolve(),
                Path(args.llm_model).expanduser().resolve(),
            )) if Path(args.embedding_model).exists() else None
        write_json(manifest_path, portable(manifest))
        print(f"Initialization blocked: {manifest['error']}", file=sys.stderr)
        raise SystemExit(2)
    if args.skip_model_hash:
        metadata["model_hashes"] = None
    existing_records = read_results(results_path) if args.resume else []
    manifest = {
        "run_id": run_id,
        "created_at": now_iso(),
        "status": "initialized",
        "semantic_version": SEMANTIC_VERSION,
        "verifier_version": VERIFIER_VERSION,
        "hybrid_verifier_version": HYBRID_VERIFIER_VERSION,
        "cases": sources,
        "selected_case_count": len(selected_cases),
        "selected_case_ids": [str(c.get("case_id")) for c in selected_cases],
        "arguments": vars(args),
        "results_file": "results.jsonl",
        "generation_mode": args.generation_mode,
        "records_existing_at_start": len(existing_records),
        **metadata,
    }
    manifest.pop("config", None)
    manifest["config"] = metadata["config"]
    print(
        f"Starting live benchmark run={run_id} cases={len(selected_cases)} arms={''.join(arms)} "
        f"mode={args.generation_mode} semantic={args.semantic_mode}/{args.semantic_policy}"
    )
    try:
        records = run_benchmark_loop(
            pipeline,
            selected_cases,
            arms,
            run_id,
            run_dir,
            manifest,
            generation_mode=args.generation_mode,
            resume=args.resume,
            retry_errors=args.retry_errors,
            timeout_s=args.per_execution_timeout_s,
        )
    except KeyboardInterrupt:
        records = read_results(results_path)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        summary = summarize_records(records, selected_cases, arms)
        write_reports(run_dir, manifest, summary)
        print(f"Interrupted; saved progress in {run_dir}")
        return
    summary = summarize_records(records, selected_cases, arms)
    current_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    write_reports(run_dir, current_manifest, summary)
    print(
        f"Finished run={run_id} status={current_manifest.get('status')} "
        f"ok={summary['completed_ok']}/{summary['expected_executions']} "
        f"failed={summary['failed_executions']} unfinished={summary['unfinished_executions']}"
    )
    print(f"Artifacts: {run_dir}")


if __name__ == "__main__":
    main()
