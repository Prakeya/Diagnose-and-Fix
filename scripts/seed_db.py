#!/usr/bin/env python3
"""
Role 4 database bootstrap & seed runner.

Responsibilities (per docs/work_plan.md Sections 4 & 5):
- Role 4 owns Docker Compose and the seeding step that runs the other owners'
  migrations and import scripts, without creating or owning tables of its own.
- Applies numbered SQL migrations in db/migrations/*.sql in sorted order.
- Runs Role 2's import scripts (scripts/import_*.py or scripts/db/import_*.py)
  in sorted order when present.

Usage:
    python scripts/seed_db.py
    python scripts/seed_db.py --dry-run
    docker compose --profile seed run --rm seed
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = ROOT / "db" / "migrations"
IMPORT_SEARCH_DIRS = [
    ROOT / "scripts" / "db",
    ROOT / "scripts",
]


def discover_migrations() -> list[Path]:
    if not MIGRATIONS_DIR.exists():
        return []
    return sorted(p for p in MIGRATIONS_DIR.glob("*.sql") if p.is_file())


def discover_import_scripts() -> list[Path]:
    scripts: list[Path] = []
    seen: set[Path] = set()
    for directory in IMPORT_SEARCH_DIRS:
        if not directory.exists():
            continue
        for path in sorted(directory.glob("import_*.py")):
            resolved = path.resolve()
            if path.is_file() and resolved not in seen:
                seen.add(resolved)
                scripts.append(path)
    return scripts


def apply_migrations(database_url: str, migrations: list[Path], dry_run: bool) -> None:
    if not migrations:
        print("[seed] No SQL migrations found in db/migrations/ yet (owned by Roles 1 & 2).")
        return

    if dry_run:
        for mig in migrations:
            print(f"[seed][dry-run] Would apply migration: {mig.relative_to(ROOT)}")
        return

    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError(
            "psycopg is required to apply SQL migrations. "
            "Install backend requirements or run inside the Docker seed service."
        ) from exc

    with psycopg.connect(database_url, autocommit=False) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS _schema_migrations (
                        filename TEXT PRIMARY KEY,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute("SELECT filename FROM _schema_migrations")
                applied = {row[0] for row in cur.fetchall()}

        for mig in migrations:
            if mig.name in applied:
                print(f"[seed] Skipping already-applied migration: {mig.name}")
                continue
            print(f"[seed] Applying migration: {mig.name}")
            sql = mig.read_text(encoding="utf-8")
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(sql)
                    cur.execute(
                        "INSERT INTO _schema_migrations (filename) VALUES (%s) ON CONFLICT DO NOTHING",
                        (mig.name,),
                    )


def run_import_scripts(scripts: list[Path], dry_run: bool) -> None:
    if not scripts:
        print("[seed] No Role 2 import scripts (scripts/import_*.py or scripts/db/import_*.py) found yet.")
        return

    for script in scripts:
        rel = script.relative_to(ROOT)
        if dry_run:
            print(f"[seed][dry-run] Would run import script: {rel}")
            continue

        print(f"[seed] Running import script: {rel}")
        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=str(ROOT),
            env=os.environ.copy(),
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Import script {rel} failed with exit code {result.returncode}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run migrations and Role 2 import scripts.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List discovered migrations and import scripts without executing them.",
    )
    args = parser.parse_args()

    database_url = os.environ.get(
        "DATABASE_URL",
        "postgresql://diagnose_fix:diagnose_fix_dev@localhost:5432/diagnose_fix",
    )

    migrations = discover_migrations()
    import_scripts = discover_import_scripts()

    print(f"[seed] Repo root: {ROOT}")
    print(f"[seed] Found {len(migrations)} migration(s) and {len(import_scripts)} import script(s).")

    apply_migrations(database_url, migrations, dry_run=args.dry_run)
    run_import_scripts(import_scripts, dry_run=args.dry_run)

    print("[seed] Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
