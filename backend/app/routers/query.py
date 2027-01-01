"""Role 1 live query endpoints.

- ``POST /api/query``: contract endpoint (docs/api_contract.md section 4). Runs one
  question through ``run_pipeline`` on the single CPU worker and returns the live
  response dict once it is done.
- ``POST /api/query/jobs`` + ``GET /api/query/jobs/{job_id}``: the same work as an
  async job, so the Test screen can show progress stages while the ~28 s
  generation runs.
- ``GET /api/query/status``: worker, pipeline and cache status for the UI.
"""

from __future__ import annotations

import os
from typing import Any

import anyio
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.app.services.live_service import LiveServiceError, get_live_service

router = APIRouter(prefix="/api", tags=["query"])


def _error(status_code: int, code: str, message: str, **extra: Any) -> JSONResponse:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    body["error"].update(extra)
    return JSONResponse(status_code=status_code, content=body)


async def _read_body(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise LiveServiceError(400, "invalid_request", "Request body must be valid JSON.") from exc
    if not isinstance(payload, dict):
        raise LiveServiceError(400, "invalid_request", "Request body must be a JSON object.")
    return payload


def _job_payload(job) -> dict[str, Any]:
    payload = job.to_dict()
    payload["queue_position"] = get_live_service().queue_position(job)
    return payload


@router.post("/query", response_model=None)
async def post_query(request: Request):
    service = get_live_service()
    try:
        body = await _read_body(request)
        job = service.submit_query(
            body.get("question"), body.get("language"), body.get("arm", "A"), body.get("fixes")
        )
    except LiveServiceError as exc:
        return _error(exc.status_code, exc.code, exc.message)

    timeout = float(os.environ.get("LIVE_QUERY_TIMEOUT_S", "900"))
    finished = await anyio.to_thread.run_sync(job.done_event.wait, timeout)
    if not finished:
        return _error(
            504,
            "query_timeout",
            "The live query is still running. Poll GET /api/query/jobs/{job_id} for the result.",
            job_id=job.job_id,
        )
    if job.result is not None:
        status_code = 200 if job.result.get("status") == "ok" else 500
        return JSONResponse(status_code=status_code, content=job.result)
    err = job.error or {"code": "pipeline_error", "message": "Unknown error", "http_status": "500"}
    return _error(int(err.get("http_status", 500)), err["code"], err["message"])


@router.post("/query/jobs", response_model=None)
async def post_query_job(request: Request):
    service = get_live_service()
    try:
        body = await _read_body(request)
        job = service.submit_query(
            body.get("question"), body.get("language"), body.get("arm", "A"), body.get("fixes")
        )
    except LiveServiceError as exc:
        return _error(exc.status_code, exc.code, exc.message)
    return JSONResponse(status_code=200 if job.status == "done" else 202, content=_job_payload(job))


@router.get("/query/jobs/{job_id}", response_model=None)
def get_query_job(job_id: str):
    try:
        job = get_live_service().get_job(job_id)
    except LiveServiceError as exc:
        return _error(exc.status_code, exc.code, exc.message)
    return _job_payload(job)


@router.get("/query/status")
def get_query_status() -> dict[str, Any]:
    return get_live_service().status()
