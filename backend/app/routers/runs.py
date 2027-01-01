"""Role 1 run endpoints.

- ``GET /api/runs``: contract endpoint (docs/api_contract.md section 5). Lists the
  offline baseline run artifacts under ``artifacts/part_b/<run_id>/``. Adds one
  additive key, ``live_runs``, with live runs started from this app.
- ``POST /api/runs``: queue a live suite run on the single CPU worker.
- ``GET /api/runs/{run_id}``: live run status, progress and per-case answers.
- ``POST /api/runs/{run_id}/cancel``: stop a live suite run after the current case.

``GET /api/runs/{run_id}/summary`` belongs to Role 2 (routers/diagnose.py) and
reads evaluation artifacts; it is a different path from the live run detail here.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.app.config import get_settings
from backend.app.services.live_service import LiveServiceError, get_live_service

router = APIRouter(prefix="/api", tags=["runs"])

RUN_FILES = ("run_config.json", "run_summary.json", "answers.jsonl")


def _error(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": {"code": code, "message": message}})


def _load_artifact_run(run_dir: Path) -> dict[str, Any]:
    config = json.loads((run_dir / "run_config.json").read_text(encoding="utf-8"))
    summary = json.loads((run_dir / "run_summary.json").read_text(encoding="utf-8"))
    return {
        "run_id": config.get("run_id") or summary.get("run_id") or run_dir.name,
        "created_at": config["created_at"],
        "finished_at": summary["finished_at"],
        "cases_path": config["cases_path"],
        "cases_sha256": config["cases_sha256"],
        "num_cases": config["num_cases"],
        "new_cases_this_invocation": summary["new_cases_this_invocation"],
        "wall_seconds": summary["wall_seconds"],
        "answers_file": summary["answers_file"],
        "experiment": config["experiment"],
        "prompt_sha256": config["prompt_sha256"],
        "environment": config["environment"],
        "load_seconds": config["load_seconds"],
    }


def list_artifact_runs(part_b_dir: Path) -> list[dict[str, Any]]:
    if not part_b_dir.is_dir():
        return []
    runs = []
    for run_dir in sorted(p for p in part_b_dir.iterdir() if p.is_dir()):
        if not all((run_dir / name).is_file() for name in RUN_FILES):
            continue
        runs.append(_load_artifact_run(run_dir))
    runs.sort(key=lambda r: r.get("finished_at") or "", reverse=True)
    return runs


@router.get("/runs", response_model=None)
def get_runs():
    try:
        runs = list_artifact_runs(get_settings().part_b_artifacts_dir)
    except (OSError, ValueError, KeyError) as exc:
        return _error(500, "runs_load_failed", f"Could not load run artifacts: {exc}")
    return {"runs": runs, "live_runs": get_live_service().list_live_runs()}


@router.post("/runs", response_model=None)
async def post_run(request: Request):
    try:
        try:
            body = await request.json()
        except Exception as exc:
            raise LiveServiceError(400, "invalid_request", "Request body must be valid JSON.") from exc
        if not isinstance(body, dict):
            raise LiveServiceError(400, "invalid_request", "Request body must be a JSON object.")
        run = get_live_service().start_suite_run(
            body.get("suite_id"), body.get("arm", "A"), body.get("limit"), body.get("fixes")
        )
    except LiveServiceError as exc:
        return _error(exc.status_code, exc.code, exc.message)
    return JSONResponse(status_code=202, content=run.to_dict())


@router.get("/runs/{run_id}", response_model=None)
def get_run(run_id: str):
    try:
        return get_live_service().get_run(run_id)
    except LiveServiceError as exc:
        return _error(exc.status_code, exc.code, exc.message)


@router.post("/runs/{run_id}/cancel", response_model=None)
def cancel_run(run_id: str):
    try:
        return get_live_service().cancel_run(run_id).to_dict()
    except LiveServiceError as exc:
        return _error(exc.status_code, exc.code, exc.message)
