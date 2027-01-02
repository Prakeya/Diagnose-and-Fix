# Team Ownership & Implementation Reconciliation

This document reconciles the original proposal in [docs/work_plan.md](work_plan.md) against the actual merged repository implementation and Git commit history (`git log`).

---

## 1. Role Allocation vs. Verified Repository Implementation

| Team Member | Role | Planned Scope (`docs/work_plan.md`) | Verified Implemented Files & Commits (from `git log`) | Remaining / Deferred Scope |
|---|---|---|---|---|
| **Navikesh S** | **Role 1** — Live Test & Pipeline Service | Test screen, `/api/query`, `/api/runs`, single-worker CPU queue, cache, `runs`/`answers` tables | PR #9 (`4c00648`, `8f71cbe`): `frontend/src/pages/TestPage.tsx`, `backend/app/routers/query.py`, `backend/app/routers/runs.py`, `backend/app/services/live_service.py`, `db/migrations/002_role1_runs_and_answers.sql`, `backend/tests/test_role1_backend.py` | Live CPU query execution requires model weights downloaded on the demo host (`scripts/download_models.py`). |
| **Nithin Sai K** *(Team Lead)* | **Role 2** — Diagnose, Compare & Data + Tamil Lead | Diagnose screen, `/api/compare`, `/api/fixes`, `/api/runs/{id}/summary`, `/api/cases/{id}/diagnosis`, Wilson stats, Role 2 SQL migrations, Tamil review | PR #3 (`8be1758`, `4c766e8`, `8223fc8`), `f660ab9`, `149ae18`, `8b2f582`, `7a32ff3`, `98f2527`: `backend/app/routers/compare.py`, `fixes.py`, `diagnose.py`, `backend/app/services/stats.py`, `db/migrations/001_*.sql`, `003_*.sql`, `frontend/src/pages/DiagnosePage.tsx`, `WilsonBar.tsx`, `CaseDiagnosisPanel.tsx`, `diagnoseFixtures.ts`, `backend/tests/test_role2_backend.py`, plus Round 2 audit hardening (`repair.py` polarity guard, `test_audit_adversarial_probes.py`, default artifact & provenance docs) | `scripts/import_*.py` omitted (Compare/Diagnose/Report read JSON artifacts directly); broader native review for Telugu/Kannada templates deferred post-submission. |
| **Prakeya S** | **Pipeline Owner & Role 3** — Verify & Repair | `src/live_pipeline.py`, RAG pipeline, deterministic & hybrid verifiers, extractive & constrained repair, benchmarks | `4099bb6`, PR #4 (`c73b0f2`), PR #5 (`b6b1fb7`), `bd0746e`, `e92fc08`: `src/rag/*`, `src/live_pipeline.py`, `src/diagnose_fix/*`, `data/*`, `artifacts/index/*`, `artifacts/part_b/*`, `artifacts/part_b_live/hybrid_shared_v1/*`, `scripts/*`, `tests/test_verifier.py`, `test_role3_verification_repair.py`, `test_hybrid_semantic.py`, `test_live_benchmark_runner.py`, `docs/hybrid_semantic_verification.md`, `docs/role3_changelog.md`, `docs/final_verification_report.md` | `_ABSENT_PRODUCT_TERMS` removal & unit-conversion formatting in `format_fact` deferred post-submission. |
| **Hariharasudhan D** | **Role 4** — App Shell, Fix, Report & Infra | Docker Compose, FastAPI skeleton, `/api/health`, `/api/report/{run_id}`, App Shell, Fix & Report screens, UI design system | PR #1 (`673da12`, `8270f00`), PR #2 (`f73ce2b`, `ea454b3`), PR #6 (`2811946`, `db57279`), PR #7 (`dec79be`, `0538d5c`), PR #8 (`75b0d52`, `c5f564c`, `41e8758`): `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `backend/app/main.py`, `routers/health.py`, `routers/report.py`, `services/report_generator.py`, `scripts/seed_db.py`, `frontend/src/components/*`, `FixPage.tsx`, `ReportPage.tsx`, `reportBuilder.ts`, `reportBuilder.test.ts`, `backend/tests/test_role4_backend.py` | Final demo video editing & PPT assembly coordinated with the team. |

---

## 2. Historical Workspace Note (`role3-work/`)

Older verification documents (`docs/role3_changelog.md`, `docs/final_verification_report.md`, `docs/hybrid_semantic_verification.md`, `docs/smoke_test_results.md`) refer to a temporary staging folder named `role3-work/`.

- In commits `8251ea4` (*"feat: integrate Role 3 verification and repair at repository root"*) and `fea98f3` (*"chore: remove redundant role3-work directory"*), all Role 3 source code, tests, scripts, datasets, and evaluation artifacts were consolidated directly into the repository root (`src/`, `tests/`, `scripts/`, `data/`, `artifacts/`).
- `role3-work/` no longer exists and should **not** be recreated; all commands now run directly from the repository root.
