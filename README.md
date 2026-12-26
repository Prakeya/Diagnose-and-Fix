# Diagnose-and-Fix

> **GHCI 27 Hackathon · PS3 (Break the Machine) · Round 2 Prototype**
>
> *Upload or pick test questions, click Run, get a doctor's report for a multilingual RAG pipeline, then switch on verified fixes (Arms A–D) and watch the numbers improve.*

---

## 1. Architecture & Four-Screen Flow

```text
Browser (React + TypeScript + Vite)
   ├── /test      (Role 1) Live multilingual query & suite runner
   ├── /diagnose  (Role 2) Failure-type × language matrix & oracle replay
   ├── /fix       (Role 4) Frozen Arm A–D selector & before/after charts
   └── /report    (Role 4) Plain-language summary + HTML / Print-to-PDF export
          │
          ▼ HTTP (/api/*)
FastAPI Backend (backend/app/main.py)
   ├── Role 4: GET /api/health, GET /api/health/ready, GET /api/reports, GET /api/report/{run_id}
   ├── Role 1: POST /api/query, GET/POST /api/runs  [plug into backend/app/routers/]
   └── Role 2: GET /api/compare, GET /api/fixes, GET /api/cases/...  [plug into backend/app/routers/]
          │
          ├── src/live_pipeline.py (RAG + Role 3 verifier & repair)
          ├── File-backed artifacts (artifacts/part_b/<evaluation_id>/evaluation.json)
          └── PostgreSQL 16 (local Docker Compose / optional shared Supabase Postgres)
```

Contracts:
- [docs/work_plan.md](docs/work_plan.md) — Role split, working rules, and Round 2 checklist.
- [docs/api_contract.md](docs/api_contract.md) — HTTP request/response contract for `/api/query`, `/api/runs`, `/api/compare`, and `/api/fixes`.
- [docs/verifier_repair_contract.md](docs/verifier_repair_contract.md) — Python contract for verifiers, repair engine, and `src/live_pipeline.py`.

---

## 2. Quickstart (Docker Compose — Role 4)

Prerequisites: Docker Engine + Docker Compose v2.

```bash
# 1. Optional: copy environment template
cp .env.example .env

# 2. Start Postgres, FastAPI backend (port 8000), and React frontend (port 5173)
docker compose up --build

# 3. Optional: run DB migrations (db/migrations/*.sql) and Role 2 import scripts
docker compose --profile seed run --rm seed
```

Open:
- Web UI: <http://localhost:5173>
- API health check: <http://localhost:8000/api/health>
- OpenAPI docs: <http://localhost:8000/docs>

> **Note on Sample Mode:** Until evaluation artifacts are present under `artifacts/part_b/<evaluation_id>/evaluation.json` and Role 2 mounts `/api/compare` + `/api/fixes`, the **Fix** and **Report** screens display a clearly badged **Contract Sample** (`eval_heldout_full_90` verbatim from `docs/api_contract.md`). Every metric switches automatically to real stored artifacts as soon as they are mounted.

---

## 3. Local Development (Without Docker)

### Backend (FastAPI)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

# Run backend API (reloads on edit)
uvicorn backend.app.main:app --reload --port 8000

# Run Role 4 backend tests
pytest backend/tests/test_role4_backend.py

# Dry-run database migrations & seed script discovery
python scripts/seed_db.py --dry-run
```

### Frontend (React + TypeScript + Vite)

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173 (proxies /api -> http://localhost:8000)
npm run typecheck
npm run build
```

---

## 4. Pipeline Models, Index & Offline Evaluation (Teammate Sections)

### Pipeline Owner — Model Downloads & FAISS Index
> *TODO (Pipeline Owner): add exact commands once `requirements.txt`, `scripts/download_models.py`, `scripts/build_index.py`, and `scripts/demo.py` are pushed to `main`.*

Expected steps (per `docs/work_plan.md` Section 10):
1. Python 3.11 virtual environment, ~10 GB free disk, ≥8 GB RAM, CPU-only.
2. `pip install -r requirements.txt`
3. `python scripts/download_models.py` (weights stay out of git via `.gitignore`)
4. `python scripts/build_index.py` (FAISS index under `artifacts/index/` stays out of git)
5. `python scripts/demo.py`

### Role 1 — Live Query Service & Worker Queue
> *TODO (Role 1): document `initialize_pipeline(...)` startup configuration, single-worker queue settings, and how to run `POST /api/query` and `POST /api/runs`.*

### Role 2 — Data Import, Oracle Replay & Compare Endpoints
> *TODO (Role 2): document `db/migrations/` schema files, `scripts/import_*.py` usage (auto-invoked by `scripts/seed_db.py`), and oracle replay rerun steps.*

### Role 3 — Verifier & Repair Engine Reproduction
> *TODO (Role 3): document commands to reproduce frozen Arms A–D (`scripts/part_b/evaluate_arms.py`) and any new versioned improvements (language-matched repair, per-entity multi-doc checking).*

---

## 5. Models, Licenses & Artifact Hashes

| Component | Model / Source | License | Notes |
| --- | --- | --- | --- |
| Embeddings | `BAAI/bge-m3` | MIT | Downloaded via script; not committed |
| Local LLM | `unsloth/Qwen3-4B-Instruct-2507-GGUF` (`Q4_K_M`) | Apache-2.0 | CPU-only via `llama.cpp`; ~28s/query |

Frozen held-out evaluation hashes (`eval_heldout_full_90`, per `docs/api_contract.md`):
- `cases_sha256`: `97ce4229bb4c576b5f0a68e168563ae9141b8e6ac74062c4598cc5cc5212ff2c`
- `answers_sha256`: `c5a300476f4ff2f5f3543b8a834eeddfdda9cb4ee534854f0d18df690d60f5a4`
- `prompt_sha256`: `15a25be22bef2adbf313e5717dae1996cb4d5c5bb3edabb13869cc51f7059134`

---

## 6. Honest Limitations

- **Small, controlled benchmark:** 30 documents, 50 baseline queries, and 90 held-out template-based adversarial cases — results are directional, not proof of open-world performance.
- **Template-tuned repair:** The 94.4% Arm D held-out result reflects structured benchmark cases and a deterministic repair step tuned for those failure types, not general RAG accuracy.
- **Oracle replay needs labels:** Works on labeled benchmark suites; cannot run on arbitrary unlabeled live questions.
- **CPU-only latency:** Live demo queries run one at a time (~28s/query on CPU); full suite results are loaded from precomputed artifacts and explicitly badged as **Precomputed** vs **Live**.
- **Native-speaker review:** Translated Tamil, Telugu, and Kannada test templates require ongoing native-speaker validation.
