"""Role 4 health-check endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter

from backend.app.config import REPO_ROOT, get_settings
from backend.app.services.report_generator import list_evaluation_artifacts

router = APIRouter(prefix="/api", tags=["health"])


def _count_migrations() -> int:
    migrations_dir = REPO_ROOT / "db" / "migrations"
    if not migrations_dir.exists():
        return 0
    return sum(1 for p in migrations_dir.glob("*.sql") if p.is_file())


def _probe_database(database_url: str) -> dict[str, Any]:
    try:
        import psycopg
    except ImportError:
        return {"status": "driver_missing"}

    try:
        with psycopg.connect(database_url, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return {"status": "ok"}
    except Exception as exc:
        return {"status": "unavailable", "detail": type(exc).__name__}


@router.get("/health")
def health_check() -> dict[str, Any]:
    """Liveness and dependency overview for Docker healthchecks and UI status."""
    settings = get_settings()
    part_b_dir = settings.part_b_artifacts_dir
    evaluations = list_evaluation_artifacts(part_b_dir)

    return {
        "status": "ok",
        "service": "diagnose-and-fix-api",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "artifacts": {
            "part_b_dir_exists": part_b_dir.exists(),
            "evaluation_count": len(evaluations),
        },
        "migrations_count": _count_migrations(),
        "database": _probe_database(settings.database_url),
    }


@router.get("/health/ready")
def readiness_check() -> dict[str, Any]:
    """Readiness check indicating whether backend dependencies are available."""
    settings = get_settings()
    db_status = _probe_database(settings.database_url)
    evaluations = list_evaluation_artifacts(settings.part_b_artifacts_dir)

    return {
        "ready": True,
        "database": db_status,
        "evaluation_artifacts_available": len(evaluations) > 0,
    }
