# Diagnose-and-Fix: Prototype Plan and Work Split

GHCI 27 Hackathon, PS3 (Break the Machine), Round 2. Prototype window: 17 Dec 2026 to 3 Jan 2027. Submission window: 1 to 3 Jan 2027.

This is a proposal for the team to discuss. Anything marked **Decision** needs the team to agree before building starts.

## 1. What we are building

A **web app** that tests a multilingual RAG system, shows exactly where it fails, applies a matching fix, and shows the before and after numbers.

One line: *upload or pick test questions, click Run, get a doctor’s report for the RAG, then switch on fixes and watch the numbers improve.*

Why a web app: Round 2 needs a 3 to 5 minute demo video of a working prototype. Judges must see the idea working, which scripts and tables alone cannot show.

### The four screens

1. **Test screen.** Pick a test suite (the 50-question baseline or the 90 adversarial cases) or type one live question (for example in Tamil). The app shows the answer, the retrieved document and the citation.
2. **Diagnose screen.** Results by failure type (unit conversion, wrong entity, negation, absent fact, multi-document) and by language, with Tamil and Tanglish highlighted. For each failure it shows why it happened, using the oracle replay: if the error disappears when only the correct documents are given, extra context confused the model; if it stays, the model itself made the mistake.
3. **Fix screen.** For each failure type the app suggests the matching fix (support verifier, unit repair, abstain when the fact is absent). The user switches fixes on and sees accuracy before and after.
4. **Report screen.** A plain-language summary for non-experts, downloadable.

### What already exists (do not rebuild)

- RAG pipeline: BAAI/bge-m3 embeddings, FAISS retrieval, Qwen3-4B-Instruct-2507 (Q4\_K\_M, llama.cpp) generation.
- 30-document knowledge base, 50-query baseline, 7 language varieties.
- Rule-based verifier (support-only and context-aware) and deterministic repair.
- 120 adversarial cases (30 dev, 90 held-out) with stored outputs for arms A, B, C and D.
- Oracle replay diagnosis of the six baseline failures.

So the main new work is the **product around the pipeline**, plus a few pipeline improvements listed in section 7. Note: in this repository checkout so far, only `src/live_pipeline.py` and `docs/` are present; the rest of `src/`, `scripts/`, `data/`, and `artifacts/` still need to be pushed or imported.

## 2. Running on CPU

The baseline ran CPU-only (16 CPU cores, `llm.n_threads: 14`, 14 GB RAM) at about 28 seconds per query (p95 37 seconds). A single recorded live arm D example took 107.88 seconds (`latency_s: 107.8808` in `docs/api_contract.md`). That is fine for a prototype if we design around it.

**What is slow and what is not**

- Generation by the 4B model: slow, about 28 seconds.
- Retrieval, verifier and repair: fast. The verifier and repair are rule-based, with no LLM call.
- Applying fixes to answers we already have: instant, because the A, B, C and D outputs are stored.

**Design rules**

1. **One live query in the demo, everything else precomputed.** Live: one or two questions to prove it is real. Precomputed: full suite results, loaded from the database. The video and the slides must say clearly which is which, so judges are not misled.
2. **Single worker.** The CPU runs one generation at a time. Use a simple job queue with one worker, and show a progress state in the UI (queued, retrieving, generating, checking, done).
3. **Cache by question.** The same question and settings should return the cached answer instantly.
4. **Do not change retrieval or generation settings** (documents in context, max tokens, temperature) just to go faster. That would invalidate comparison with the frozen baseline. If we change anything, we record it and re-run.
5. **The demo machine is the machine that ran the baseline** (the teammate’s Linux machine). A public hosted demo is unlikely to be possible on CPU, so judges get the repository, the video and the README with the rerun steps.

**Decision:** who records the video on which machine, and a fallback recording in case a live query is slow.

## 3. Proposed architecture and stack

**Decision:** the team may change any of these. The stack follows what the team already knows.

- **Frontend:** React with TypeScript (Vite), charts with a simple chart library.
- **Backend:** FastAPI (Python), because the pipeline is already Python and can be imported directly as a library.
- **Database:** Postgres (planned), run locally through Docker Compose so judges can rerun it. A shared Supabase project may serve as the team’s development database, using the same SQL migration files and a normal Postgres connection string. Supabase Edge Functions are not used, because they cannot run the Python pipeline. Note: no database tables or migrations exist yet; `docs/api_contract.md` currently reads file-backed artifacts (`evaluation.json`, `run_config.json`, `run_summary.json`, `answers.jsonl`) directly.
- **Worker:** one background worker for generation jobs.
- **Models:** the existing ones only. No paid APIs.

Flow: browser, then FastAPI, then (job queue, run\_pipeline wrapper, verifier and repair), then Postgres, then back to the browser.

## 4. Shared contract (agree this in the first two days)

Four people can only work in parallel if the interfaces are fixed early. These interfaces are documented in `docs/api_contract.md` and `docs/verifier_repair_contract.md`; change them only by team agreement.

### The pipeline function (one wrapper for the whole flow)

One function runs the whole flow, and everything else calls it. It is implemented in `src/live_pipeline.py` (with full details in `docs/verifier_repair_contract.md`):

`run_pipeline(question, language=None, arm="A", fixes=None, on_stage=None)`

It returns these fields separately: `status`, `source`, `question`, `language`, `arm`, `answer` (raw answer before arm processing), `repaired_answer` (effective answer after arm processing), `abstained`, `verifier_action` (`"not_checked"`, `"pass"`, `"flag"`, or `"error"`), `verifier_reason`, `retrieved_doc_ids`, `retrieved_documents`, `citations`, `latency_s`, `repair_changed`, `repair_reason`, and `verifier_details` (raw verifier output including raw `action`).

Fixes are selected via `arm` (`"A"`, `"B"`, `"C"`, or `"D"`). The `fixes` parameter is reserved and currently rejects any non-empty value with `NotImplementedError("Custom fixes are not implemented. Use arm A, B, C or D.")`. Role 3 owns the verifier and repair internals that `run_pipeline` calls. Role 1 calls `run_pipeline` from FastAPI.

### `source` field on API responses

- `POST /api/query` returns `source: "live"` (generated just now by the model).
- `GET /api/compare` returns `source: "evaluation_artifact"` (loaded from a stored evaluation artifact; the frontend should display this as precomputed).
- `GET /api/runs` and `GET /api/fixes` do not include a `source` field in `docs/api_contract.md`.

### API endpoints (first version)

Defined in `docs/api_contract.md` (all HTTP handlers are proposed, not yet implemented):

- `POST /api/query` runs one live question: input `question` (required), optional `language`, optional `arm` (default `"A"`, case-insensitive), optional `fixes` (must be `null` or `[]`). Calls `run_pipeline` and returns its live response dict with `source: "live"`.
- `GET /api/runs` lists offline baseline run artifacts under `artifacts/part_b/<run_id>/`.
- `GET /api/compare` (optional query param `?evaluation_id=<id>`) returns all four arms (`A` to `D`) under `summaries` plus `verifier_flag_stats`, with `source: "evaluation_artifact"`.
- `GET /api/fixes` returns static metadata for implemented fix arms `B`, `C`, `D`, plus `baseline` (`A`), `valid_arms`, and `custom_fixes`.

Additional endpoints planned for the full prototype (not yet specified in `docs/api_contract.md`):

- `GET /api/suites` lists test suites (baseline\_50, adversarial\_dev\_30, adversarial\_heldout\_90).
- `POST /api/runs` starts a live run of a suite; `GET /api/runs/{id}` returns status and progress.
- `GET /api/runs/{id}/summary?arm=A|B|C|D` returns accuracy, counts and confidence interval by language and by failure type.
- `GET /api/cases/{case_id}` returns the case detail across arms.
- `GET /api/cases/{case_id}/diagnosis` returns original answer, oracle answer and the diagnosis.
- `GET /api/report/{run_id}` returns report content (JSON, and a downloadable version).

### Database tables (first version)

- `suites(id, name, description)` (Role 2)
- `cases(id, suite_id, qid, language, category, question, expected_behavior, relevant_doc_ids)` (Role 2)
- `runs(id, suite_id, status, started_at, finished_at, config_hash)` (Role 1)
- `answers(id, run_id, case_id, raw_answer, verifier_action, verifier_reason, repaired_answer, citations, retrieved_doc_ids, latency_s, source)`: live results only (Role 1)
- `arm_results(id, run_id, case_id, arm, answer, abstained, citations, retrieved_doc_ids, correct, source)`: the stored results for arms A to D (Role 2)
- `checks(id, arm_result_id, verifier, action, reason)` (Role 2)
- `diagnoses(id, case_id, original_answer, oracle_answer, diagnosis_label, explanation)` (Role 2)
- `fix_map(failure_type, fix_name, description)` (Role 2)

Ground truth fields (gold answers, relevant documents) live only in `cases` and are never sent to the model or the verifier, as in the baseline.

### One owner per table and per import script

Role 1 owns `runs` and `answers` (live results only). Role 2 owns `suites`, `cases`, `diagnoses`, `arm_results`, `checks` and `fix_map`, and every import script. Role 3 owns no tables: its verifier and repair code produces the results that Role 2 imports. Role 4 owns Docker Compose and the seeding step that runs Role 2’s import scripts, and does not write tables of its own.

### What each arm means, and how the Fix screen uses it

An arm is a fixed combination of fixes, measured on the frozen evaluation:

- **A:** raw pipeline answer, no fix.
- **B:** support-only verifier; flagged answers become abstentions.
- **C:** context-aware verifier (support plus question and evidence scope); flagged answers become abstentions.
- **D:** context-aware verifier plus deterministic extractive repair; an absent target or fact becomes an abstention. Note: when the raw verifier action is `"review"`, arms B and C abstain (`ABSTAIN_PHRASE`), whereas arm D leaves the answer unchanged (`repair_reason: "review_not_repaired"`).

The Fix screen therefore offers a **selector for these four measured arms**, not free toggles, so every number on screen matches the frozen tables. If we also compute other combinations (for example repair without the verifier), the screen labels them “new, not part of the reported results” and they are never used in the slides or the video.

## 5. How the work is split

The split is by **vertical slice**: Roles 1, 2 and 4 each own screens **and** the API, database and AI work behind them. Role 3 is the exception: it owns the verifier and repair logic behind `run_pipeline` and has no screen of its own. Role 4 has the largest share of frontend work, and Role 2 owns the data layer (every table except `runs` and `answers`, and every import script). Every table and every import script has exactly one owner (see section 4).

### Pipeline owner (not a role)

One person owns `run_pipeline` (see section 4). Writing and pushing it is that person’s first task, because Role 1 cannot start until it exists. Agree who this is, and the push date, in the group chat on day 1. Docker Compose and the repo skeleton also land on day 1, so everyone works in the same setup.

### Role 1: Live Test and Pipeline Service

**Owns the Test screen and the service that runs the pipeline.**

- Frontend: Test screen (suite picker, live question box, answer card with citation and retrieved document, progress states).
- Backend: FastAPI app skeleton; `POST /api/query` and `POST /api/runs` call `run_pipeline`; run status, the single-worker job queue and answer caching.
- Database: `runs` and `answers` tables (live results only), writing results as jobs finish.
- AI: call `run_pipeline` (see section 10) and pass its fields through; handle Tamil, Tanglish and mixed-script input safely; keep prompts and settings identical to the baseline.
- Done when: a live Tamil question returns an answer with citation through the UI, and a suite run shows live progress.

### Role 2: Diagnose, Compare and Data (plus Tamil lead)

**Owns the Diagnose screen, the evaluation logic, the compare and fixes endpoints, and the data layer.**

- Frontend: Diagnose screen (failure type by language grid, Tamil and Tanglish highlight, case detail panel with original vs oracle answers).
- Backend: summary endpoint (accuracy with Wilson intervals), `GET /api/cases/{id}/diagnosis`, `GET /api/fixes`, `GET /api/compare` (response shape defined in `docs/api_contract.md`), oracle replay runner.
- Database: `suites`, `cases`, `diagnoses`, `arm_results`, `checks` and `fix_map` tables; every import script (suites, cases, diagnoses, and the stored A to D results and checks).
- AI and evaluation: productise the oracle replay; own the Tamil and Tanglish test set (add cases, check wording, arrange native-speaker review of Tamil, Telugu and Kannada templates).
- Done when: the Diagnose screen shows the six baseline failures with a correct explanation each, Tamil is clearly visible, and `/api/compare` returns numbers that match the frozen tables.

### Role 3: Fix Engine

**Owns the verifier and repair logic behind `run_pipeline`. No screen and no tables of its own.**

- Verifier and repair: keep the rule-based support-only and context-aware verifiers and the deterministic repair as importable functions that `run_pipeline` calls, selected via `arm` (`A`, `B`, `C`, or `D`). Custom `fixes` lists are not currently supported (`NotImplementedError`).
- Backend: the code path inside `run_pipeline` that applies the chosen fixes to an answer and returns the verifier action and reason separately. No endpoints of its own.
- Database: none. Role 2 imports the stored A to D results and checks.
- AI: work on the improvements in section 7 (language-matched repair, per-entity checking for multi-document answers); nobody builds a second wrapper.
- Done when: `run_pipeline` with the fixes for arms A to D reproduces the frozen A to D results exactly, and the section 7 improvements are evaluated as a new version, not over the frozen one.

### Role 4: App Shell, Fix Screen, Report and Delivery (frontend-heavy)

**Owns the look and feel of the whole app and the final deliverables.**

- Frontend: app shell, navigation, design system, loading and error states, the Fix screen (arm selector A to D and before and after chart, built on the `/api/compare` response shape in `docs/api_contract.md`), a “live” or “precomputed” badge driven by the `source` field (`"live"` vs `"evaluation_artifact"`), Report screen.
- Backend: report endpoint and downloadable report (PDF or HTML), health checks.
- Database: Docker Compose setup first (day 1, so the whole team shares one environment) and the seeding step that runs the other owners’ import scripts.
- AI: plain-language wording of results for non-experts (templates over stored results; no new model needed).
- Delivery: README skeleton with rerun steps (each person adds their own part) and demo video editing. The written submission and slides come after the prototype, from whoever has time (see section 6).
- Done when: a new person can clone the repo, follow the README and see all four screens.

## 6. Round 2 submission checklist

| Item | Owner | Notes |
| --- | --- | --- |
| Written submission (overview, stack, models, data, responsible AI, scalability) | Whoever has time after the prototype; all review | Use the six headings the portal asks for |
| Presentation (PPT) | Whoever has time after the prototype | Overview, features, architecture, approach |
| Demo video (MP4, 3 to 5 min, under 100 MB, clear audio) | Role 4 edits, all take part | Say clearly what is live and what is precomputed |
| Code repository (public, accessible link) | Role 4 sets up the README skeleton; each person adds their own rerun steps | README with exact rerun steps, model IDs, hashes |
| Upload | Team lead only | Upload early, not on the last day |
| Native-speaker review of Tamil, Telugu, Kannada templates | Role 2 | Mention honestly if only partly done |

## 7. Pipeline improvements worth doing (in priority order)

1. **Language-matched repair.** Repair answers are currently in English even for Tamil, Telugu and other non-English questions. For a Tamil-focused product this is the biggest visible weakness. (Role 3)
2. **Per-entity checking for multi-document answers.** The scope check wrongly withheld 4 correct multi-document answers on the held-out set. Checking each entity’s answer against its own evidence is the planned fix. (Role 3) If this is changed, report it as a new version, evaluated on a new split. Do not overwrite the frozen held-out result.
3. **More Tamil and Tanglish cases.** The baseline had only 6 to 7 answerable questions per language, so the Tamil numbers are noisy. (Role 2)

## 8. Honest limits to state in the submission

- The benchmark is small and controlled (30 documents, 50 baseline queries, 90 held-out adversarial cases built from templates), so results are directional, not proof of real-world performance.
- Oracle replay needs to know the correct documents. For the benchmark suites it works; for an arbitrary user question with no labels it cannot run, so the app should say so instead of guessing.
- The 94.4% held-out figure comes from template-based cases and a repair step tuned on this kind of data. Do not describe it as general accuracy.
- Generation is slow on CPU. A live demo shows one or two queries, not full suites.
- Translated test templates were not yet reviewed by native speakers.

## 9. Working rules

- One repo with short-lived feature branches named by role and feature (for example `role2/diagnose-screen`). Each branch is merged into `main` within 1 to 2 days and then deleted. No long-lived personal branches.
- `main` must always run. Protect it so every change goes through a pull request with one quick review.
- Pull `main` into your branch at the start of each work session and before opening a pull request. There is no need to pull on every push.
- Shared files (`docs/api_contract.md`, `docs/verifier_repair_contract.md`, the app shell, database migrations) change only through small pull requests announced in the group chat. Number migrations so two people never create the same one.
- Never edit the preserved baseline or the frozen held-out artifacts. Add new versions beside them.
- Ground truth never goes into the model prompt or the verifier.
- Every number shown in the UI, slides or video must trace to a stored run. No typed-in numbers.
- If a feature is not working by the time we record the video, cut it. A smaller prototype that works beats a bigger one that crashes in the video.

## 10. Sharing the pipeline through git

The pipeline owner pushes the pipeline code to the team repository (a private GitHub repo until submission, made public before the upload) and adds everyone as collaborators. Model weights are never committed.

**Goes into git**

- Pipeline source (`src/`), scripts, tests, `requirements.txt`, the Makefile.
- Datasets and ground truth (`data/`), which the pitch already says will be public.
- Small result artifacts: `answers.jsonl`, `metrics.json`, `per_query_results.csv`, evaluation reports and the dataset hashes.

**Stays out of git (`.gitignore`)**

- Model files: the bge-m3 and Qwen3-4B GGUF downloads (about 4.8 GB). They are fetched by `scripts/download_models.py`.
- `.venv`, caches, `.env` files and any secrets.
- The FAISS index, which can be rebuilt with `scripts/build_index.py`.

**Licences.** Per the baseline README, bge-m3 is MIT and Qwen3-4B-Instruct-2507 is Apache-2.0. We only publish the download script, not the weights.

**Every teammate’s first run**

1. Clone the repo and create a Python 3.11 virtual environment.
2. `pip install -r requirements.txt`, then `python scripts/download_models.py`.
3. `python scripts/build_index.py`, then run two or three queries with `scripts/demo.py`.

Needs about 10 GB of free disk, 8 GB or more of RAM, and no GPU. Expect about 28 seconds per query.

**What the pipeline owner provides before Role 1 starts**

- The pipeline owner provides `run_pipeline(question, language=None, arm="A", fixes=None, on_stage=None)` in `src/live_pipeline.py` (section 4 lists what it returns) on `main`. Role 1 then calls it from FastAPI and owns the job queue and caching. The verifier and repair code behind it belongs to Role 3, so there is only one wrapper.
- A one-page “how to run” note, plus a short walkthrough call for the team in the first two days.
