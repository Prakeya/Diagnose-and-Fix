# Diagnose-and-Fix: Stress-Testing Multilingual RAG for Tamil and Indian Languages

**A diagnostic, verification, and evidence-constrained repair workbench for multilingual RAG: stress-test an AI assistant across Indian languages, diagnose why answers fail, apply verified fixes, and measure every trade-off honestly.**

`GHCI 27 Hackathon` · `Theme: Human-Centered AI: Solving for Scale, Solving for All` · `Track 3: Break the Machine (AI Safety, Trust & Red-Teaming)` · `Round 2 Prototype`

---

## 1. Track Fit & Method

> *"We stress-test a generative RAG assistant in Indian languages. Rules check what can be checked exactly, such as units and entities. The local LLM handles unclear claims, and rules validate what it proposes."*

A multilingual RAG assistant can retrieve the exact right document (100% Recall@5 on our 43 answerable baseline queries) and still produce a wrong answer — for example, turning **"24 months"** into **"24 years"** (`24 ஆண்டுகள்`) in Tamil. English-only evaluation misses these errors.

We evaluate one controlled product-support RAG pipeline (`BAAI/bge-m3` embeddings + FAISS + `Qwen3-4B-Instruct-2507-Q4_K_M` via `llama.cpp`, CPU-only, no paid APIs) across **7 language varieties**: English, Hindi, Tamil, Telugu, Kannada, Hinglish, and Romanized Tamil (Tanglish).

```mermaid
flowchart LR
    Q[Question] --> R[Retrieve<br/>BGE-M3 + FAISS]
    R --> G[Generate<br/>Qwen3-4B]
    G --> V{Verify<br/>Rules + Selective LLM}
    V -->|Supported| A[Answer + Citation]
    V -->|Wrong / Mismatched| F[Extractive / Constrained Repair]
    V -->|Out of Scope / Conditional| N[Safe Abstain]
    F --> A
```

- **Live path (Web UI `/test` & `POST /api/query`):** question → language detection → BGE-M3 + FAISS (top 10 chunks, 4 parent docs) → Qwen3-4B → verifier (Arms B/C/D) → abstain (B/C) or repair/abstain (D) → logged to PostgreSQL (`runs`/`answers`).
- **Offline path (Benchmarks, `/diagnose`, `/fix`, `/report`):** template-based benchmark suites → batch runs & offline oracle replay (6 baseline failures) → stored JSON evaluation artifacts → Compare, Diagnose, and Report screens.
- **Role of GenAI vs Rules:** Qwen3-4B generates every candidate answer and (in `hybrid` mode) evaluates unclear claims / proposes exact `from → to` edits. Deterministic rules remain the safety authority for units, entities, scope, language checks, and validating LLM proposals. Test cases and reports are rule/template-driven, not LLM-generated.

---

## 2. Verified Results (Reported Separately by Run)

### 2.1 Primary Frozen First-Run Evaluation (`eval_heldout_full_90` — Default in Web App)

Evaluated on the frozen first-run held-out baseline answers (`answers_sha256: c5a30047...`, original prompt without target-language directive). This is the default artifact loaded by `/fix`, `/diagnose`, and `/report`.

| Arm | Strategy | Accuracy (90 cases) | Unsafe Answers (on abstain-expected) | False Abstentions (on answerable) |
|---|---|---:|---:|---:|
| **A** | Raw baseline RAG (no check) | **78.9%** (71/90) | 3 | 1 |
| **B** | Support-only verifier → abstain | 82.2% (74/90) | 0 | 16 |
| **C** | Context-aware verifier → abstain | 77.8% (70/90) | 0 | 20 |
| **D** | Context-aware verifier + extractive repair | **94.4%** (85/90) | **0** | 5 *(4 multi-doc with correct raw answers + 1 Tanglish polarity with wrong raw answer)* |

- **Exact 5 false abstentions on answerable cases (verified in `eval_heldout_full_90/evaluation.json`):** 4 `multi_doc` cases with correct raw answers (`ADV-0088` English, `ADV-0090` Telugu, `ADV-0097` Telugu, `ADV-0099` Tamil — `scope_guard:wrong_entity`) plus 1 Tanglish `polarity` case whose raw answer was already incorrect (`ADV-0117` — `review_not_repaired`).
- **Arm C note (`70/90` frozen vs `61/90` in v4):** Current `part_b_v4` code adds `flag_language` checks on wrong-language answers (13 gold-correct cases), causing conservative Arm C (which abstains on any flag) to drop to `61/90 (67.8%)` in v4 replays while Arm D repairs all 13 into the requested language.
- **Duplicate & unseen-split caveat (important):** 10 held-out unit-conversion questions repeat dev questions word-for-word (104 unique questions across 120 dev+held-out cases; 84/90 reuse dev templates). On the **74 unique held-out questions not seen in dev**, the first-run gain is **64/74 (86.5%) → 69/74 (93.2%) (+6.7 pp)**; unit conversion improves from **1/6 → 6/6** on unique unseen questions.
- **Baseline 50-query suite (`baseline_bge_m3_qwen3_4b`):** 100% Recall@5 on the 43 answerable queries; accuracy **37/43 (86.0%)** on answerable queries (**44/50 = 88.0%** overall); **6 failures** with the right document in context (`Q017` Telugu; `Q030`, `Q031`, `Q036`, `Q038`, `Q043` Tamil/Tanglish), diagnosed via offline oracle replay.

### 2.2 Live Hybrid Benchmark (`hybrid_shared_v1` — Separate Prompt)

120 cases (30 dev + 90 held-out) × 4 arms = **480 completed live runs** (`0` failures) in shared-generation hybrid mode.

> **Prompt difference note:** Unlike the frozen first-run baseline (`0/90` prompts had a language rule), `run_pipeline` passes a detected language label to `build_messages`, appending an explicit target-language rule on all `120/120` live prompts. On the original prompt, Arm A over 120 cases was **97/120 (80.8%)**; on the language-directive prompt, live Arm A was **75/120 (62.5%)** (`55/90` on held-out, with 7 hitting max tokens). **The two runs are not apples-to-apples and are therefore reported separately.**

| Arm | Live Hybrid Accuracy (120 cases) | Legacy Deterministic on Identical Live Answers | Live Unsafe Rate | Live False Abstain Rate |
|---|---:|---:|---:|---:|
| A | 62.5% (75/120) | 62.5% (75/120) | 33.3% | 0.0% |
| B | 69.2% (83/120) | 72.5% (87/120) | 18.5% | 33.3% |
| C | 72.5% (87/120) | 73.3% (88/120) | 3.7% | 39.4% |
| **D** | **94.2% (113/120)** | **97.5% (117/120)** | **3.7%** | **0.0%** |

- **Honest hybrid vs deterministic finding:** The selective LLM layer does **not** raise aggregate accuracy over deterministic repair on these structured benchmark answers (`113/120` vs `117/120`) because semantic `SUPPORTED` rescues overrode 5 rule flags (`ADV-0028`, `ADV-0033`, `ADV-0104`, `ADV-0107`, `ADV-0114`) while rescuing 1 real multi-doc Telugu case (`ADV-0090`).

### 2.3 Post-Tuning Regression Replays & Historical Artifacts (Not Blind Held-Out Accuracy)

- `eval_role3_v4_heldout_90` (90/90 Arm D, 61/90 Arm C) and `eval_role3_v4_patched_*` (byte-identical records regenerated on canonical LF inputs after patching the conditional yes/no repair bug — confirming **0 regressions**, not an independent new experiment) reflect rules refined after inspecting held-out replays. They are **regression checks**, never blind held-out accuracy.
- `eval_heldout_partial_42` is a historical mid-run partial artifact (42 cases, created 21 minutes before `eval_heldout_full_90`) retained for provenance only and never cited as a full held-out evaluation.
- Full artifact hashes, provenance, and reproduction commands: [docs/evaluation_provenance.md](docs/evaluation_provenance.md). Team ownership reconciliation: [docs/team_ownership.md](docs/team_ownership.md).

---

## 3. Known Bugs Fixed & Honest Limitations

- **Patched conditional yes/no bug (`src/diagnose_fix/repair.py`):** An audit probe showed that `polarity_repair` previously checked only `return_days > 0`, flipping *"No, the box must be intact"* on *"Can VoltEdge X200 be returned without the box?"* into *"Yes."* It now restricts `polarity_repair` to plain returnability questions and safely abstains (`polarity_condition_abstain`) whenever the question contains conditions, negations, exclusions, or non-entity numbers (English, Tamil, Tanglish, Hindi/Hinglish, Telugu, Kannada). Cache keys in `LiveService` now include `REPAIR_VERSION` and `VERIFIER_VERSION` so stale answers are never served after code patches.
- **Controlled test bed, not open-world accuracy:** 30 structured retail product-support documents, 50 baseline queries, and template-based adversarial cases. Verifiers check mapped metadata attributes (`return`, `warranty`, `delivery`, `price`, `shelf_life`, `expiry`, `battery`), not arbitrary prose hallucinations (e.g., an added false claim like *"water damage is also covered"* is not caught unless mapped).
- **Test leakage disclosure:** `_ABSENT_PRODUCT_TERMS` in `src/diagnose_fix/verifier.py` lists the 12 generated absent product names (removing it did not change dev, held-out, or live replay scores; scheduled for removal post-submission).
- **Offline diagnosis scope:** Oracle replay currently covers the **6 baseline failures** (`diagnosis_20261212T074522Z/diagnosis.json`, run with `part_b_v1`); live queries and adversarial cases show `oracle_not_run` honestly rather than guessing.
- **Database table usage:** Role 1's `runs` and `answers` tables (`002_role1_runs_and_answers.sql`) actively persist live queries and cache entries. Role 2's migrations (`001`, `003`) are defined for schema parity, while Diagnose/Compare/Report endpoints read directly from the file-backed JSON artifacts.
- **CPU latency & partial native review:** CPU-only Qwen3-4B generation takes ~28–100+ s/query (~6.7 GB RAM), so the live UI uses a single-worker priority queue and cache. Non-English templates (especially Telugu and Kannada) still need broader native-speaker validation; demo Tamil/Tanglish strings were reviewed by our Tamil lead.

---

## 4. Team & Contributions

| Member | Role | Key Contributions |
|---|---|---|
| **Nithin Sai K** *(Team Lead)* | Role 2 — Diagnose, Compare & Data + Tamil Lead | Diagnose screen (`/diagnose`), Wilson 95% CI stats, `/api/compare`, `/api/fixes`, `/api/suites`, `/api/runs/{id}/summary`, `/api/cases`, `/api/diagnoses/baseline`, `/api/live-benchmarks/latest`, Role 2 SQL migrations, audit hardening & Tamil review |
| **Navikesh S** | Role 1 — Live Test & Pipeline Service | Live Test screen (`/test`), `POST /api/query`, query jobs & `GET/POST /api/runs`, single-worker CPU priority queue, memory + Postgres cache (`live_service.py`), `002` migration, Role 1 backend tests |
| **Prakeya S** | Pipeline Owner & Role 3 — Verify & Repair | Multilingual RAG pipeline (`src/rag/`), `src/live_pipeline.py`, deterministic & hybrid semantic verifiers (`part_b_v3` / `part_b_v4_hybrid`), extractive & constrained repair, 120-case live & replay benchmarks, Role 3 tests |
| **Hariharasudhan D** | Role 4 — App Shell, Fix, Report & Infra | Docker Compose setup, FastAPI skeleton, `/api/health` & `/api/report/{run_id}` (JSON + printable HTML), React app shell & redesign, Fix & Report screens, artifact picker, ErrorBoundary, Vitest suite |

---

## 5. Run It Locally

### Web App (Docker Compose — defaults to `eval_heldout_full_90` and `LIVE_SEMANTIC_MODE=hybrid`)

```bash
cp .env.example .env
docker compose up --build
```

- Web UI: <http://localhost:5173> (`/test`, `/diagnose`, `/fix`, `/report`)
- API docs: <http://localhost:8000/docs>
- For real live LLM inference inside Docker, download weights first (`python scripts/download_models.py`) and set `INSTALL_PIPELINE_DEPS=1` in `.env`. To force rule-only verification without extra LLM calls, set `LIVE_SEMANTIC_MODE=deterministic`.

### Automated Tests (All Python + Frontend Suites)

```bash
# Python (runs both tests/ and backend/tests/ via pytest.ini)
pip install -r requirements.txt -r backend/requirements.txt
PYTHONPATH=src:. pytest

# Frontend (Vitest + TypeScript + Vite build)
cd frontend && npm ci && npm test && npm run typecheck && npm run build
```

---

## 6. Future Work

- Evaluate on a brand-new, zero-overlap multilingual benchmark reviewed by native speakers across all 7 languages.
- Remove `_ABSENT_PRODUCT_TERMS` from `verifier.py`, expand non-English refusal markers in `detect_abstention`, and convert repaired units to the unit requested in the question (`24 months` → `2 years`).
- Connect live failures directly into an on-demand oracle replay workflow and scale beyond 30 structured documents to unstructured edtech / institutional knowledge bases.

---

## License

Code is released under the [MIT License](LICENSE). Model weights are downloaded separately via `scripts/download_models.py` (`BAAI/bge-m3`: MIT; `unsloth/Qwen3-4B-Instruct-2507-GGUF`: Apache-2.0).
