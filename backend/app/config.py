"""Backend configuration sourced from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


@dataclass(frozen=True)
class Settings:
    artifacts_dir: Path
    data_dir: Path
    database_url: str
    cors_origins: tuple[str, ...]

    @property
    def part_b_artifacts_dir(self) -> Path:
        return self.artifacts_dir / "part_b"


def get_settings() -> Settings:
    artifacts_dir = Path(os.environ.get("ARTIFACTS_DIR", str(REPO_ROOT / "artifacts")))
    data_dir = Path(os.environ.get("DATA_DIR", str(REPO_ROOT / "data")))
    database_url = os.environ.get(
        "DATABASE_URL",
        "postgresql://diagnose_fix:diagnose_fix_dev@localhost:5432/diagnose_fix",
    )
    raw_origins = os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    cors_origins = tuple(origin.strip() for origin in raw_origins.split(",") if origin.strip())
    return Settings(
        artifacts_dir=artifacts_dir,
        data_dir=data_dir,
        database_url=database_url,
        cors_origins=cors_origins,
    )
