"""Role 4 report endpoints (JSON + downloadable self-contained HTML)."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse, JSONResponse, Response

from backend.app.config import get_settings
from backend.app.services.report_generator import (
    InvalidReportIdError,
    ReportLoadError,
    ReportNotFoundError,
    build_report_from_evaluation,
    list_evaluation_artifacts,
    load_evaluation_artifact,
    render_report_html,
)

router = APIRouter(prefix="/api", tags=["report"])


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


@router.get("/reports")
def list_reports() -> dict[str, object]:
    """List available precomputed evaluation artifacts that can generate a report."""
    settings = get_settings()
    items = list_evaluation_artifacts(settings.part_b_artifacts_dir)
    return {
        "source": "evaluation_artifact",
        "reports": items,
    }


@router.get("/report/{run_id}", response_model=None)
def get_report(
    run_id: str,
    format: Literal["json", "html"] = Query(default="json"),
):
    """
    Return plain-language report content for a stored evaluation/run artifact.

    Pass run_id='latest' to select the most recent evaluation.json by created_at.
    Supports ?format=json (default) or ?format=html (self-contained printable HTML).
    """
    settings = get_settings()
    try:
        evaluation_id, artifact = load_evaluation_artifact(settings.part_b_artifacts_dir, run_id)
        report = build_report_from_evaluation(evaluation_id, artifact)
    except InvalidReportIdError as exc:
        return _error_response(400, "invalid_report_id", str(exc))
    except ReportNotFoundError as exc:
        return _error_response(404, "report_not_found", str(exc))
    except ReportLoadError as exc:
        return _error_response(500, "report_load_failed", str(exc))

    if format == "html":
        html_doc = render_report_html(report)
        return HTMLResponse(content=html_doc, status_code=200)

    return report


@router.get("/report/{run_id}/download", response_model=None)
def download_report(
    run_id: str,
    format: Literal["html", "json"] = Query(default="html"),
):
    """Download a self-contained printable HTML report or structured JSON report."""
    settings = get_settings()
    try:
        evaluation_id, artifact = load_evaluation_artifact(settings.part_b_artifacts_dir, run_id)
        report = build_report_from_evaluation(evaluation_id, artifact)
    except InvalidReportIdError as exc:
        return _error_response(400, "invalid_report_id", str(exc))
    except ReportNotFoundError as exc:
        return _error_response(404, "report_not_found", str(exc))
    except ReportLoadError as exc:
        return _error_response(500, "report_load_failed", str(exc))

    if format == "json":
        filename = f"diagnose-fix-report-{evaluation_id}.json"
        payload = json.dumps(report, indent=2, ensure_ascii=False)
        return Response(
            content=payload,
            media_type="application/json; charset=utf-8",
            status_code=200,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    html_doc = render_report_html(report)
    filename = f"diagnose-fix-report-{evaluation_id}.html"
    return HTMLResponse(
        content=html_doc,
        status_code=200,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
