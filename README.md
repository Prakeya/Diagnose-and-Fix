# Diagnose-and-Fix

> **GHCI 27 Hackathon · PS3 (Break the Machine) · Round 2 Prototype**
>
> *Upload or pick test questions, click Run, get a doctor's report for a multilingual RAG pipeline, then switch on verified fixes (Arms A–D) and watch the numbers improve.*

---

<<<<<<< HEAD
## 1. Architecture & Four-Screen Flow
=======
## Contribution overview

Role 3 owns the deterministic verification and repair engine:

- **Scope and support verification** for entity, category, attribute, variant,
  unit and polarity claims, including conflicting evidence, extra claims and
  unnecessary abstention.
- **Language-aware verification and localized repair** for English, Hindi,
  Telugu, Kannada, Tamil, Tanglish and Hinglish, with deterministic neutral
  answer handling and safe fallback for unsupported labels.
- **Safe repair** that extracts grounded metadata facts, repairs polarity and
  language mismatches, and abstains safely on scope conflicts, conflicts,
  ambiguity or malformed verifier output.
- **Hybrid semantic verification and evidence-constrained repair**
  (`part_b_v4_hybrid`): optional Qwen-backed atomic claim analysis on
  deterministic uncertainty/complexity, strict schema/exact-substring/evidence
  validation, deterministic numeric safety gate, request caching, and
  exact-edit repair proposals with deterministic fallback.

Pipeline Owner owns integration and coordination:

- Arms A (baseline), B (support-only gate), C (context-aware gate), D
  (context-aware verification + extractive repair) in `src/live_pipeline.py`.
- Language resolution and propagation into generation and verification.
- Stable 17-field response/error contract, stage callbacks, input validation and
  malformed generation/retrieval normalization.
- Additive evaluation diagnostics and preservation of frozen benchmark
  artifacts.

## Architecture and component responsibilities

| Component | Responsibility |
|---|---|
| `src/diagnose_fix/language.py` | Deterministic language detection (script ranges + Romanized markers), localized unit/polarity formatting, answer-language classification and matching (`matched`/`mismatch`/`neutral`/`not_checked`). |
| `src/diagnose_fix/claims.py` | Multilingual numeric/unit/polarity/abstention claim extraction and detection; non-string safety. |
| `src/diagnose_fix/verifier.py` | Legacy `VERIFIER_VERSION = "part_b_v3"` plus `HYBRID_VERIFIER_VERSION = "part_b_v4_hybrid"`; deterministic and hybrid `SupportOnly`/`ContextAware` verifiers (`build_verifier`), entity-scoped variant ownership, scope/support/language checks, additive output fields. |
| `src/diagnose_fix/semantic.py` | `QwenSemanticEngine` (`SEMANTIC_VERSION = "part_b_v4_hybrid_semantic"`), atomic claims, strict JSON/quote validation, numeric gate, exact-edit repair validation, in-process semantic cache. |
| `src/diagnose_fix/repair.py` | `ExtractiveRepair`: deterministic localized fact/polarity repair, optional evidence-constrained semantic repair with fallback, safe abstention and malformed-output hardening. |
| `src/diagnose_fix/verifier_v2.py` | Backward-compatible `EntityClaimVerifier` / `build_verifier_v2` wrappers over the v3 engine. |
| `src/live_pipeline.py` | `LivePipeline`, `initialize_pipeline`, `run_pipeline`; arms A–D, optional hybrid semantic engine/policy, shared baseline records, stage callbacks, language propagation, response/error contract. |
| `src/rag/` | Real RAG dependencies used by the overlay: prompt construction (`prompting.py`), retrieval/generation pipeline (`pipeline.py`), configuration (`config.py`), embedding/LLM/FAISS wrappers and utilities. |
| `scripts/part_b/` | Case runner, evaluator, resumable live benchmark runner, explicit hybrid replay harness, baseline verifier, adversarial case generation and failure diagnosis. |
| `tests/` | Baseline verifier tests, deterministic Role 3 tests, hybrid semantic tests and live/replay runner tests (95 total). |
| `data/` | Documents and Part B test case files (no gold answers are read by the verifier/repair). |
| `artifacts/part_b/` | Frozen baseline answers, historical v3 outputs and deterministic v4 evaluation outputs. |
| `artifacts/part_b_live/` | Real live benchmark outputs; completed 120-case run `hybrid_shared_v1` (480/480 records, 0 failures) with `summary.json`, `report.md` and `run_manifest.json`. |
| `artifacts/part_b_live_replay/` | Explicitly labeled replay outputs using frozen live baseline answers with real Qwen verification/repair (not new RAG generation). |

### Directory layout (repository-relative)
>>>>>>> fbeaed0 (feat: complete 120-case live hybrid benchmark and report results)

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

<<<<<<< HEAD
- **Small, controlled benchmark:** 30 documents, 50 baseline queries, and 90 held-out template-based adversarial cases — results are directional, not proof of open-world performance.
- **Template-tuned repair:** The 94.4% Arm D held-out result reflects structured benchmark cases and a deterministic repair step tuned for those failure types, not general RAG accuracy.
- **Oracle replay needs labels:** Works on labeled benchmark suites; cannot run on arbitrary unlabeled live questions.
- **CPU-only latency:** Live demo queries run one at a time (~28s/query on CPU); full suite results are loaded from precomputed artifacts and explicitly badged as **Precomputed** vs **Live**.
- **Native-speaker review:** Translated Tamil, Telugu, and Kannada test templates require ongoing native-speaker validation.
=======
The hybrid layer is optional and disabled by default for legacy callers;
`build_verifier(...)` without a semantic engine still returns deterministic
`part_b_v3` behavior. See `docs/hybrid_semantic_verification.md` for the design,
strict grounding/numeric validation, cache behavior, Qwen-vs-NLI decision and
limits.

- **Selective policy** (default when hybrid is enabled): Qwen semantic analysis
  runs only when deterministic support is uncertain or complexity signals are
  present; `always` and `off` are also supported.
- **Replay harness**: `scripts/part_b/evaluate_hybrid_replay.py` explicitly
  replays frozen live baseline answers through real hybrid verification/repair
  (actual Qwen when enabled) and labels outputs `replay_only: true`; it does
  **not** generate new live answers.
- **Dev replay completed** (`artifacts/part_b_live_replay/dev_30_hybrid_replay_v1`,
  120 records, 994.8 s): accuracy A/B/C/D = 0.8667 / 0.8667 / 0.6667 / 1.0000;
  correct+language = 0.6333 / 0.6333 / 0.6667 / 1.0000; semantic escalated 6,
  model calls 6, cache hits 6; verdicts `SUPPORTED:3, INSUFFICIENT:3`.
- **Heldout replay completed** (`artifacts/part_b_live_replay/heldout_90_hybrid_replay_v1/`,
  360 records, 0 failures): accuracy A/B/C/D = 0.7889 / 0.8111 / 0.6778 /
  1.0000; correct+language = 0.6444 / 0.6667 / 0.6778 / 1.0000; semantic
  escalated 21 per hybrid arm (B: 20 model calls + 1 cache hit; C/D: all
  cache hits); verdicts `SUPPORTED:8, INSUFFICIENT:13`; D repairs 32/32.
  B is one case below legacy B on a doc-grounded rescue (`ADV-0035`); D equals
  legacy 90/90 after the Telugu `మాసాల` months-vocabulary fix.
- **Full live 120-case benchmark completed**: `hybrid_shared_v1` over
  dev_30 + heldout_90 with one shared live generation per case, real `bge-m3`
  + FAISS + Qwen3-4B GGUF and selective hybrid semantics — **480/480
  executions, all `status=ok`, 0 failures, 0 duplicate keys**; outputs in
  `artifacts/part_b_live/hybrid_shared_v1/` (`results.jsonl`, `summary.json`,
  `report.md`, `run_manifest.json` status `complete`).
  Live metrics:

  | Metric | A | B | C | D |
  |---|---:|---:|---:|---:|
  | accuracy | 0.6250 (75/120) | 0.6917 (83/120) | 0.7250 (87/120) | **0.9417 (113/120)** |
  | correct + language | 0.5917 | 0.6583 | 0.7250 | **0.9417** |
  | abstention rate | 0.3000 | 0.5500 | 0.6500 | 0.4333 |
  | verification precision / recall | — | 0.811 / 0.612 | 0.792 / 0.857 | 0.792 / 0.857 |
  | repair success | — | — | — | **1.000 (53/53)** |
  | mean / median latency (s) | 83.96 / 72.86 | 144.76 / 115.18 | 83.96 / 72.85 | 105.88 / 90.95 |

  Semantic backend: 53 fresh Qwen analyses (all arm B; C/D reused cache, 82
  hits total), verdicts B `SUPPORTED:22, INSUFFICIENT:29, CONTRADICTED:2`
  (C/D's 41 reused analyses: `SUPPORTED:16, INSUFFICIENT:23, CONTRADICTED:2`);
  B analysis latency mean/median 137.7 s / 117.4 s. D repair reasons:
  `semantic_evidence_repair` 13, `source_fact_unavailable` 12,
  `scope_guard:absent_variant` 10, `extractive_repair` 8, `polarity_repair` 5,
  `scope_guard:absent_target` 5 (53 changed; 67 `not_flagged`); unsupported
  repair rate 0.0. On identical live raw answers, legacy deterministic
  comparison accuracy: A 0.6250, B 0.7250, C 0.7333, D 0.9750 — hybrid B/C/D
  are net −4/−1/−4 lower due to documented semantic-policy disagreements
  (`docs/final_verification_report.md` §10.2). Frozen replay runs remain
  separately installed under `artifacts/part_b_live_replay/` and are still
  labeled replay-only.

Replay commands:

```bash
python scripts/part_b/evaluate_hybrid_replay.py \
  --cases data/part_b/dev_cases.jsonl \
  --answers artifacts/part_b/part_b_dev_A_baseline/answers.jsonl \
  --out-dir artifacts/part_b_live_replay/dev_30_hybrid_replay_v1 \
  --run-id dev_30_hybrid_replay_v1 \
  --llm-model ../models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf \
  --semantic-policy selective --skip-model-hash
```

Live full benchmark command (completed run; resumable; run from repo root
where `models/` and `artifacts/index/` live):

```bash
python scripts/part_b/run_live_benchmark.py \
  --cases data/part_b/dev_cases.jsonl data/part_b/heldout_cases.jsonl \
  --run-id hybrid_shared_v1 \
  --out-root artifacts/part_b_live \
  --index-dir artifacts/index \
  --embedding-model models/bge-m3 \
  --llm-model models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf \
  --generation-mode shared --semantic-mode hybrid \
  --semantic-policy selective --resume --skip-model-hash
```

## Live integration instructions and verified live results

When this overlay is copied into a full repository checkout containing
`models/` and `artifacts/index/`:

```python
from rag.config import ExperimentConfig
from live_pipeline import initialize_pipeline, run_pipeline

pipeline = initialize_pipeline(ExperimentConfig(), "artifacts/index")
result = run_pipeline(
    "What are the warranty periods of StrideMax Running Shoes and "
    "AquaPro Steel Water Bottle 1L?",
    language="English",
    arm="D",
)
print(result["repaired_answer"], result["verifier_action"])
```

For a standalone `role3-work/` check, pass existing project model paths via
`EmbeddingConfig(model_path=...)` / `LLMConfig(model_path=...)` and the external
FAISS index directory to `initialize_pipeline(cfg, index_dir)`.

Verified live run (existing project Python 3.11 environment, real `bge-m3`,
Qwen3-4B GGUF and 61-vector / 30-document FAISS index):

- Initialization loaded the FAISS index, embedding model (dim 1024) and
  `llama-cpp-python` CPU GGUF backend successfully (~25–26 s).
- English multi-document `ADV-0102`: arms A–D completed with correct citations
  (`DOC-S01`, `DOC-S03`); A returned the raw correct answer, B accepted with
  language check `not_checked`, C and D accepted with `language_check=matched`;
  D executed all stage callbacks and neither abstained nor needed repair.
- Tamil multi-document `ADV-0085`: arm D resolved/propagated `Tamil`, generated
  a correct Tamil answer, accepted with `language_check=matched` and no repair
  after the ordered multi-document claim fix.
- Tanglish `ADV-0093` arm D: raw English answer was supported but triggered
  `flag_language` (`mismatch`), then deterministic repair produced
  `StrideMax Running Shoes: 12 maasam; AquaPro Steel Water Bottle 1L: 24 maasam.`
  with `extractive_repair`.
- Full commands, outputs, tests and limitations are recorded in
  `docs/final_verification_report.md`.

## Known limitations

- Legacy repair is deterministic and extractive; hybrid mode adds optional
  evidence-constrained semantic edit proposals (validated exact edits only),
  with deterministic fallback. It never permits free-form rewrite.
- Language detection is heuristic (scripts first, then Tanglish/Hinglish
  markers) and can be overridden with a recognized language hint; unsupported
  hints fall back to question detection and leave the prompt unchanged.
- Context-aware language checks run only when parsed intent has at least one
  checkable attribute; prose-only questions are not flagged/rewritten.
- The canonical abstention phrase remains English for cross-arm evaluator
  consistency; repaired facts and polarity answers are localized.
- Prompt language directives apply only to recognized labels and change the
  prompt hash for newly generated runs; unrecognized labels keep the frozen
  prompt byte-for-byte.
- Full 120-case live benchmark completed (`hybrid_shared_v1`, 480/480 ok) and
  replay runs remain separately labeled replay-only; actual CPU inference is
  ~90–150 s per case on the powersave host. On live raw answers the hybrid
  verification/gate is slightly below the legacy deterministic comparison in
  B (−4 cases), C (−1) and D (−4) due to documented semantic-policy
  disagreements (see `docs/final_verification_report.md` §10.2). Model
  weights/index are not committed.
- No push to `role3/language-matched-repair` has been performed; integration
  requires explicit authorization/commit.

## Final completion report

See `docs/final_verification_report.md` for exact verification commands,
actual test/live/evaluation results, frozen-artifact hashes and the responsibility
checklist, hybrid benchmark/replay results and acceptance A–E classification.
See `docs/hybrid_semantic_verification.md`,
`docs/verifier_repair_contract.md` (sections 10–12) and
`docs/api_contract.md` (sections 12–13) for current interfaces.
>>>>>>> fbeaed0 (feat: complete 120-case live hybrid benchmark and report results)
