"""Role 2 GET /api/compare endpoint matching docs/api_contract.md Section 2."""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from backend.app.config import get_settings
from backend.app.services.report_generator import (
    InvalidReportIdError,
    ReportLoadError,
    ReportNotFoundError,
    load_evaluation_artifact,
)

router = APIRouter(prefix="/api", tags=["compare"])

SOURCE_FIELDS = (
    "created_at",
    "cases_path",
    "cases_sha256",
    "answers_path",
    "answers_sha256",
    "summaries",
    "verifier_flag_stats",
)


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


@router.get("/compare", response_model=None)
def get_compare(
    evaluation_id: str | None = Query(
        default=None,
        description="Optional directory name under artifacts/part_b/ containing evaluation.json.",
    ),
):
    """
    Return aggregate A/B/C/D arm comparison metrics from a stored evaluation.json.

    Per docs/api_contract.md Section 2.4, per-case `records` are intentionally excluded.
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

    missing = [field for field in SOURCE_FIELDS if field not in artifact]
    if missing:
        return _error_response(
            500,
            "evaluation_load_failed",
            f"Evaluation artifact missing required key(s): {', '.join(missing)}.",
        )

    return {
        "source": "evaluation_artifact",
        "evaluation_id": resolved_id,
        **{field: artifact[field] for field in SOURCE_FIELDS},
    }
