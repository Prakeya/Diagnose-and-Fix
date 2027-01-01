"""
Diagnose-and-Fix FastAPI application entrypoint.

Router ownership (per docs/work_plan.md Section 5):
- Role 1: POST /api/query, GET/POST /api/runs (mount under routers/query.py & routers/runs.py)
- Role 2: GET /api/compare, GET /api/fixes, GET /api/suites, GET /api/cases/...
- Role 4: GET /api/health, GET /api/health/ready, GET /api/reports, GET /api/report/{run_id}
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import get_settings
from backend.app.routers import health, report


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Diagnose-and-Fix API",
        version="0.1.0",
        description=(
            "Multilingual RAG diagnostic, verification, repair, and reporting API "
            "(GHCI 27 Hackathon PS3)."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Role 4 routers
    app.include_router(health.router)
    app.include_router(report.router)

    # Role 1 & Role 2 mount points:
    from backend.app.routers import compare, diagnose, fixes

    app.include_router(compare.router)
    app.include_router(fixes.router)
    app.include_router(diagnose.router)
    # Role 1: live query, suite runs, single-worker job queue.
    from backend.app.routers import query, runs

    app.include_router(query.router)
    app.include_router(runs.router)

    if os.environ.get("LIVE_PIPELINE_PRELOAD", "0") in {"1", "true", "yes"}:
        from backend.app.services.live_service import get_live_service

        # Load the models on the worker thread at startup so the first live
        # question does not also pay the model load time.
        app.add_event_handler("startup", lambda: get_live_service().preload())

    return app


app = create_app()
