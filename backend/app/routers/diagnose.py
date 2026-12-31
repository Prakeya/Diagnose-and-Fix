"""Role 2 diagnostic endpoints: /api/suites, /api/runs/{run_id}/summary, /api/cases/{case_id}/diagnosis."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from backend.app.config import get_settings
from backend.app.services.report_generator import (
    InvalidReportIdError,
    ReportLoadError,
    ReportNotFoundError,
    load_evaluation_artifact,
)
from backend.app.services.stats import wilson_interval

router = APIRouter(prefix="/api", tags=["diagnose"])

HIGHLIGHT_LANGUAGES = {"Tamil", "Romanized Tamil (Tanglish)"}


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def _load_latest_baseline_diagnosis(part_b_dir: Path) -> tuple[str | None, dict[str, Any] | None]:
    """Load the newest artifacts/part_b/diagnosis_*/diagnosis.json oracle replay file."""
    if not part_b_dir.is_dir():
        return None, None
    candidates = sorted(
        (d for d in part_b_dir.glob("diagnosis_*") if d.is_dir() and (d / "diagnosis.json").is_file()),
        key=lambda d: d.name,
        reverse=True,
    )
    for directory in candidates:
        try:
            payload = json.loads((directory / "diagnosis.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and isinstance(payload.get("records"), list):
            return directory.name, payload
    return None, None


def _normalize_baseline_oracle_record(rec: dict[str, Any]) -> dict[str, Any]:
    """Normalize a diagnosis_*.json record into a consistent UI-friendly shape."""
    runs = rec.get("runs") if isinstance(rec.get("runs"), dict) else {}
    oracle_run = runs.get("oracle_gold_only") if isinstance(runs.get("oracle_gold_only"), dict) else {}
    baseline_run = runs.get("baseline_replay") if isinstance(runs.get("baseline_replay"), dict) else {}
    diag = rec.get("diagnosis") if isinstance(rec.get("diagnosis"), dict) else {}
    return {
        "qid": str(rec.get("qid") or ""),
        "question": rec.get("query"),
        "gold_answer": rec.get("gold_answer"),
        "original_answer": rec.get("baseline_answer") or baseline_run.get("answer"),
        "oracle_answer": oracle_run.get("answer"),
        "relevant_doc_ids": rec.get("relevant_doc_ids") or [],
        "original_context_doc_ids": rec.get("original_context_doc_ids") or [],
        "oracle_context_doc_ids": oracle_run.get("context_doc_ids") or [],
        "diagnosis_label": diag.get("stage") or "unknown",
        "explanation": diag.get("explanation") or "",
        "oracle_corrected": bool(diag.get("oracle_corrected", False)),
        "gold_in_original_context": bool(diag.get("gold_in_original_context", False)),
        "original_support": diag.get("original_support"),
        "oracle_support": diag.get("oracle_support"),
        "oracle_action": diag.get("oracle_action"),
    }


def _load_sibling_diagnoses(part_b_dir: Path, resolved_id: str) -> dict[str, dict[str, Any]]:
    """
    Look for an optional oracle-replay diagnosis map saved beside evaluation.json.

    Supports either a JSON list of records (keyed by case_id/qid) or a dict keyed
    by case_id/qid (or wrapped under "diagnoses"/"records").
    """
    eval_dir = part_b_dir / resolved_id
    for filename in ("diagnoses.json", "diagnosis.json"):
        path = eval_dir / filename
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue

        result: dict[str, dict[str, Any]] = {}
        if isinstance(payload, dict):
            nested = payload.get("diagnoses") or payload.get("records")
            if isinstance(nested, list):
                for item in nested:
                    if isinstance(item, dict):
                        cid = item.get("case_id") or item.get("qid")
                        if cid:
                            result[str(cid)] = item
            elif isinstance(nested, dict):
                for cid, item in nested.items():
                    if isinstance(item, dict):
                        result[str(cid)] = item
            else:
                for cid, item in payload.items():
                    if isinstance(item, dict):
                        result[str(cid)] = item
        elif isinstance(payload, list):
            for item in payload:
                if isinstance(item, dict):
                    cid = item.get("case_id") or item.get("qid")
                    if cid:
                        result[str(cid)] = item
        if result:
            return result
    return {}


def _record_language(rec: dict[str, Any]) -> str:
    return str(rec.get("language_label") or rec.get("language") or "Unknown")


def _record_category(rec: dict[str, Any]) -> str:
    return str(rec.get("category") or "unknown")


def _build_matrix(
    records: list[Any],
    arm: str,
) -> dict[str, dict[str, dict[str, Any]]]:
    """
    Build a real category x language accuracy matrix from per-case records.

    Why compute from records instead of estimating from marginals?
    Marginal category and language totals cannot reveal which specific slice
    failed; computing directly from stored records guarantees every cell traces
    to real benchmark cases.
    """
    counts: dict[str, dict[str, dict[str, Any]]] = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        arms = rec.get("arms")
        arm_entry = arms.get(arm) if isinstance(arms, dict) else None
        if not isinstance(arm_entry, dict):
            continue

        category = _record_category(rec)
        language = _record_language(rec)
        cell = counts.setdefault(category, {}).setdefault(
            language,
            {"total": 0, "correct": 0, "case_ids": []},
        )
        cell["total"] += 1
        if bool(arm_entry.get("correct")):
            cell["correct"] += 1
        case_id = rec.get("case_id")
        if case_id is not None:
            cell["case_ids"].append(str(case_id))

    matrix: dict[str, dict[str, dict[str, Any]]] = {}
    for category, lang_map in counts.items():
        matrix[category] = {}
        for language, cell in lang_map.items():
            total = cell["total"]
            correct = cell["correct"]
            matrix[category][language] = {
                "total": total,
                "correct": correct,
                "accuracy": (correct / total) if total > 0 else None,
                "wilson_95": wilson_interval(correct, total),
                "case_ids": cell["case_ids"],
            }
    return matrix


def _enrich_breakdown(buckets: dict[str, Any], *, highlight_languages: bool = False) -> dict[str, Any]:
    """Attach Wilson 95% confidence intervals (and Tamil/Tanglish flag) to each bucket."""
    enriched: dict[str, Any] = {}
    for key, stats in buckets.items():
        if not isinstance(stats, dict):
            continue
        total = int(stats.get("total", 0))
        correct = int(stats.get("correct", 0))
        accuracy = (correct / total) if total > 0 else None
        entry: dict[str, Any] = {
            "total": total,
            "correct": correct,
            "accuracy": accuracy,
            "wilson_95": wilson_interval(correct, total),
        }
        if highlight_languages:
            entry["highlighted"] = key in HIGHLIGHT_LANGUAGES
        enriched[key] = entry
    return enriched


@router.get("/suites")
def list_suites() -> dict[str, Any]:
    """
    List known benchmark suites and whether their JSONL files exist locally.

    Returns availability honestly so the UI never fakes suites that aren't in data/.
    """
    settings = get_settings()
    part_b_data = settings.data_dir / "part_b"

    candidates = [
        ("baseline_50", "Baseline 50", "50-query multilingual baseline suite", settings.data_dir / "test_queries.jsonl"),
        ("adversarial_dev_30", "Adversarial Dev 30", "30-case development adversarial split", part_b_data / "dev_cases.jsonl"),
        ("adversarial_heldout_90", "Adversarial Held-out 90", "90-case frozen held-out adversarial split", part_b_data / "heldout_cases.jsonl"),
    ]

    suites = [
        {
            "id": suite_id,
            "name": name,
            "description": description,
            "available": path.is_file(),
        }
        for suite_id, name, description, path in candidates
    ]
    return {"source": "evaluation_artifact", "suites": suites}


@router.get("/diagnoses/baseline", response_model=None)
def get_baseline_diagnoses():
    """
    Return the baseline oracle-replay failures from artifacts/part_b/diagnosis_*/diagnosis.json.

    Separates `answer_support` errors (stayed wrong even with gold docs only) from
    `context_use_or_distractor_sensitivity` errors (fixed when distractors were removed).
    """
    settings = get_settings()
    diag_id, payload = _load_latest_baseline_diagnosis(settings.part_b_artifacts_dir)
    if diag_id is None or payload is None:
        return _error_response(
            404,
            "baseline_diagnosis_not_found",
            "No oracle-replay diagnosis_*.json artifact found under artifacts/part_b/.",
        )

    records = [
        _normalize_baseline_oracle_record(rec)
        for rec in payload.get("records", [])
        if isinstance(rec, dict)
    ]
    return {
        "source": "evaluation_artifact",
        "diagnosis_id": diag_id,
        "created_at": payload.get("created_at"),
        "verifier_version": payload.get("verifier_version"),
        "total": len(records),
        "failure_qids": payload.get("failure_qids") or [r["qid"] for r in records],
        "records": records,
    }


@router.get("/live-benchmarks/latest", response_model=None)
def get_latest_live_benchmark():
    """
    Return summary metrics from the newest artifacts/part_b_live/<run_id>/summary.json.

    Includes both the live hybrid semantic A-D scores and the derived legacy
    deterministic comparison on the identical raw answers so the UI reports both honestly.
    """
    settings = get_settings()
    live_root = settings.artifacts_dir / "part_b_live"
    if not live_root.is_dir():
        return _error_response(
            404,
            "live_benchmark_not_found",
            "No artifacts/part_b_live/ directory found.",
        )

    candidates = sorted(
        (d for d in live_root.iterdir() if d.is_dir() and (d / "summary.json").is_file()),
        key=lambda d: (d / "summary.json").stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        return _error_response(
            404,
            "live_benchmark_not_found",
            "No summary.json found under artifacts/part_b_live/.",
        )

    run_dir = candidates[0]
    try:
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _error_response(500, "live_benchmark_load_failed", str(exc))

    by_arm = summary.get("by_arm") if isinstance(summary.get("by_arm"), dict) else {}
    old_vs_new = summary.get("old_vs_new") if isinstance(summary.get("old_vs_new"), dict) else {}

    arms_out: dict[str, dict[str, Any]] = {}
    for arm in ("A", "B", "C", "D"):
        entry = by_arm.get(arm)
        if not isinstance(entry, dict):
            continue
        compare = old_vs_new.get(arm) if isinstance(old_vs_new.get(arm), dict) else {}
        arms_out[arm] = {
            "completed_ok": entry.get("completed_ok"),
            "correct": entry.get("correct"),
            "accuracy": entry.get("accuracy"),
            "correct_with_language_accuracy": entry.get("correct_with_language_accuracy"),
            "abstention_rate": entry.get("abstention_rate"),
            "false_abstention_rate_on_answerable": entry.get("false_abstention_rate_on_answerable"),
            "unsafe_answer_rate_on_abstain_expected": entry.get("unsafe_answer_rate_on_abstain_expected"),
            "repair_success_rate": entry.get("repair_success_rate"),
            "repair_attempts": entry.get("repair_attempts"),
            "repair_successes": entry.get("repair_successes"),
            "latency_mean_s": entry.get("latency_mean_s"),
            "semantic_escalated_executions": entry.get("semantic_escalated_executions", 0),
            "semantic_model_calls": entry.get("semantic_model_calls", 0),
            "semantic_cache_hits": entry.get("semantic_cache_hits", 0),
            "legacy_accuracy": compare.get("legacy_accuracy"),
            "legacy_repair_success_rate": compare.get("legacy_repair_success_rate"),
        }

    return {
        "source": "evaluation_artifact",
        "run_id": run_dir.name,
        "created_at": summary.get("created_at"),
        "expected_executions": summary.get("expected_executions"),
        "completed_ok": summary.get("completed_ok"),
        "failed_executions": summary.get("failed_executions"),
        "arms": arms_out,
    }


@router.get("/runs/{run_id}/summary", response_model=None)
def get_run_summary(
    run_id: str,
    arm: Literal["A", "B", "C", "D"] = Query(default="A"),
):
    """
    Return accuracy, counts, and Wilson 95% confidence intervals by category and language.

    Pass run_id='latest' to use the most recent evaluation.json artifact.
    """
    settings = get_settings()
    try:
        resolved_id, artifact = load_evaluation_artifact(settings.part_b_artifacts_dir, run_id)
    except InvalidReportIdError as exc:
        return _error_response(400, "invalid_run_id", str(exc))
    except ReportNotFoundError as exc:
        return _error_response(404, "run_not_found", str(exc))
    except ReportLoadError as exc:
        return _error_response(500, "run_load_failed", str(exc))

    summary = artifact["summaries"].get(arm)
    if not isinstance(summary, dict):
        return _error_response(404, "arm_not_found", f"Arm '{arm}' not found in '{resolved_id}'.")

    total = int(summary.get("total", 0))
    correct = int(summary.get("correct", 0))
    records = artifact.get("records")
    records_available = isinstance(records, list) and len(records) > 0

    return {
        "source": "evaluation_artifact",
        "evaluation_id": resolved_id,
        "arm": arm,
        "total": total,
        "correct": correct,
        "accuracy": (correct / total) if total > 0 else None,
        "wilson_95": wilson_interval(correct, total),
        "false_abstentions_on_answerable": int(summary.get("false_abstentions_on_answerable", 0)),
        "unsafe_answers_on_abstain_expected": int(summary.get("unsafe_answers_on_abstain_expected", 0)),
        "by_category": _enrich_breakdown(summary.get("by_category", {})),
        "by_language": _enrich_breakdown(summary.get("by_language", {}), highlight_languages=True),
        "records_available": records_available,
        "matrix": _build_matrix(records, arm) if records_available else None,
    }


@router.get("/cases", response_model=None)
def list_cases(
    evaluation_id: str | None = Query(default=None),
    category: str | None = Query(default=None),
    language: str | None = Query(default=None),
    arm: Literal["A", "B", "C", "D"] = Query(default="A"),
    only_failures: bool = Query(default=False),
):
    """
    List per-case evaluation records with optional filters for the Diagnose screen.

    Preserves the distinction between `base_answer` (raw RAG output) and
    `arms[arm].answer` (effective answer after arm processing) per docs/api_contract.md.
    """
    settings = get_settings()
    selected = "latest" if evaluation_id is None else evaluation_id

    try:
        resolved_id, artifact = load_evaluation_artifact(settings.part_b_artifacts_dir, selected)
    except InvalidReportIdError as exc:
        return _error_response(400, "invalid_evaluation_id", str(exc))
    except ReportNotFoundError as exc:
        return _error_response(404, "evaluation_not_found", str(exc))
    except ReportLoadError as exc:
        return _error_response(500, "evaluation_load_failed", str(exc))

    records = artifact.get("records")
    if not isinstance(records, list):
        return _error_response(
            404,
            "records_not_available",
            f"Evaluation artifact '{resolved_id}' does not contain per-case records.",
        )

    sibling_diagnoses = _load_sibling_diagnoses(settings.part_b_artifacts_dir, resolved_id)
    items: list[dict[str, Any]] = []

    for rec in records:
        if not isinstance(rec, dict):
            continue
        rec_category = _record_category(rec)
        rec_language = _record_language(rec)
        if category and rec_category != category:
            continue
        if language and rec_language != language:
            continue

        arms = rec.get("arms") if isinstance(rec.get("arms"), dict) else {}
        arm_entry = arms.get(arm) if isinstance(arms.get(arm), dict) else {}
        is_correct = bool(arm_entry.get("correct")) if "correct" in arm_entry else None
        if only_failures and is_correct is True:
            continue

        case_id = str(rec.get("case_id") or "")
        diag = sibling_diagnoses.get(case_id, {})
        oracle_answer = rec.get("oracle_answer") or diag.get("oracle_answer")

        items.append(
            {
                "case_id": case_id,
                "category": rec_category,
                "language": rec_language,
                "highlighted_language": rec_language in HIGHLIGHT_LANGUAGES,
                "question": rec.get("question"),
                "base_answer": rec.get("base_answer"),
                "arm": arm,
                "effective_answer": arm_entry.get("answer"),
                "abstain": arm_entry.get("abstain"),
                "correct": is_correct,
                "support_action": (rec.get("support_only") or {}).get("action")
                if isinstance(rec.get("support_only"), dict)
                else None,
                "context_action": (rec.get("context_aware") or {}).get("action")
                if isinstance(rec.get("context_aware"), dict)
                else None,
                "repair_reason": (rec.get("repair") or {}).get("reason")
                if isinstance(rec.get("repair"), dict)
                else None,
                "has_oracle": bool(oracle_answer),
                "diagnosis_label": rec.get("diagnosis_label") or diag.get("diagnosis_label"),
            }
        )

    return {
        "source": "evaluation_artifact",
        "evaluation_id": resolved_id,
        "arm": arm,
        "filters": {
            "category": category,
            "language": language,
            "only_failures": only_failures,
        },
        "total": len(items),
        "cases": items,
    }


@router.get("/cases/{case_id}/diagnosis", response_model=None)
def get_case_diagnosis(
    case_id: str,
    evaluation_id: str | None = Query(default=None),
):
    """
    Return original vs oracle answer (if available) and verifier diagnosis for a case.

    Oracle replay requires labeled gold documents and is only present when a
    diagnosis artifact has been generated; this endpoint says so honestly instead
    of guessing.
    """
    settings = get_settings()
    selected = "latest" if evaluation_id is None else evaluation_id

    try:
        resolved_id, artifact = load_evaluation_artifact(settings.part_b_artifacts_dir, selected)
    except InvalidReportIdError as exc:
        return _error_response(400, "invalid_evaluation_id", str(exc))
    except ReportNotFoundError as exc:
        return _error_response(404, "evaluation_not_found", str(exc))
    except ReportLoadError as exc:
        return _error_response(500, "evaluation_load_failed", str(exc))

    records = artifact.get("records")
    if not isinstance(records, list):
        return _error_response(
            404,
            "records_not_available",
            f"Evaluation artifact '{resolved_id}' does not contain per-case records.",
        )

    match = next(
        (rec for rec in records if isinstance(rec, dict) and rec.get("case_id") == case_id),
        None,
    )
    if match is None:
        return _error_response(
            404,
            "case_not_found",
            f"Case '{case_id}' not found in evaluation artifact '{resolved_id}'.",
        )

    sibling_diag = _load_sibling_diagnoses(settings.part_b_artifacts_dir, resolved_id).get(case_id, {})
    oracle_answer = match.get("oracle_answer") or sibling_diag.get("oracle_answer")
    diagnosis_label = match.get("diagnosis_label") or sibling_diag.get("diagnosis_label")
    explanation = match.get("explanation") or sibling_diag.get("explanation")

    if not oracle_answer:
        diagnosis_label = diagnosis_label or "oracle_not_run"
        explanation = explanation or (
            "Oracle replay output is not present for this case yet. "
            "Run scripts/part_b/diagnose_failures.py on the labeled suite to populate it."
        )

    return {
        "source": "evaluation_artifact",
        "evaluation_id": resolved_id,
        "case_id": case_id,
        "language": match.get("language_label") or match.get("language"),
        "category": match.get("category"),
        "question": match.get("question"),
        "original_answer": match.get("base_answer"),
        "oracle_answer": oracle_answer,
        "diagnosis_label": diagnosis_label,
        "explanation": explanation,
        "support_only": match.get("support_only"),
        "context_aware": match.get("context_aware"),
        "repair": match.get("repair"),
        "arms": match.get("arms"),
    }
