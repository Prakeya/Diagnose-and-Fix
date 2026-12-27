"""Role 2 diagnostic endpoints: /api/suites, /api/runs/{run_id}/summary, /api/cases/{case_id}/diagnosis."""

from __future__ import annotations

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
        ("baseline_50", "Baseline 50", "50-query multilingual baseline suite", settings.data_dir / "queries.jsonl"),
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

    oracle_answer = match.get("oracle_answer")
    diagnosis_label = match.get("diagnosis_label")
    explanation = match.get("explanation")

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
        "original_answer": match.get("base_answer"),
        "oracle_answer": oracle_answer,
        "diagnosis_label": diagnosis_label,
        "explanation": explanation,
        "support_only": match.get("support_only"),
        "context_aware": match.get("context_aware"),
        "repair": match.get("repair"),
        "arms": match.get("arms"),
    }
