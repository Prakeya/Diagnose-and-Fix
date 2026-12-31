# Live Pipeline Smoke-Test Results

Date: 2026-12-24

## Checklist

- [x] Stage 1 — Repository inspection and contract review
- [x] Stage 2 — Dependency, model, index, and initialization check
- [x] Stage 3 — Basic Arm A execution
- [x] Stage 4 — Live tests for arms A/B/C/D and all requested categories
- [x] Stage 5 — Response-contract validation
- [x] Stage 6 — Invalid-input tests
- [x] Stage 7 — Final report

No source, data, ground-truth, or evaluation-artifact files were modified during this smoke test. All live tests ran sequentially; no model inference processes were run in parallel.

## 1. Tests executed

### Files inspected

- `src/live_pipeline.py`
- `src/rag/pipeline.py`
- `src/rag/prompting.py`
- `src/rag/config.py`
- `src/diagnose_fix/verifier.py`
- `src/diagnose_fix/repair.py`
- `src/diagnose_fix/claims.py`
- `docs/api_contract.md`
- `docs/verifier_repair_contract.md`

### Initialization checks

- `BAAI/bge-m3` local model directory present.
- Qwen GGUF model present.
- FAISS index files and 30-document knowledge base present.
- Required Python packages (`faiss`, `sentence_transformers`, `llama_cpp`, `torch`, `pytest`) imported successfully.
- Valid `initialize_pipeline(ExperimentConfig(), artifacts/index)` completed in **20.004 s** and returned `LivePipeline`.

Operational note: the existing project Python 3.11 environment with `requirements.txt` dependencies was used; no downloads or rebuilds were performed.

### Live questions executed

Eight questions × four arms = **32 live `run_pipeline()` calls**:

| Case | Category | Language | Expected |
|---|---|---|---|
| `ADV-0059` | Supported / single document | English | Warranty 12 months |
| `ADV-0031` | Unsupported / absent attribute | English | Abstain |
| `ADV-0001` | Entity mismatch / absent variant | English | Abstain |
| `ADV-0102` | Multi-document | English | 12 and 24 months |
| `ADV-0109` | Tamil | Tamil | Polarity: no |
| `ADV-0103` | Tanglish | Romanized Tamil | Polarity: yes |
| `ADV-0063` | Targeted flagged / repair | Tamil | Warranty 12 months |
| `ADV-0088` | Targeted multi-document scope | English | 12 and 24 months |

All questions and expected results came from existing `data/part_b/*_cases.jsonl` cases; expected answers were not invented.

### Invalid-input tests

Seven tests were executed:

- Uninitialized `run_pipeline()` → `RuntimeError`
- Initialization with nonexistent index directory → `RuntimeError` from FAISS
- Calling `run_pipeline()` after failed initialization → `RuntimeError` (pipeline remained uninitialized)
- Empty question → `ValueError`
- Whitespace-only question → `ValueError`
- Invalid arm `"E"` → `ValueError`
- Non-empty `fixes=["B"]` → `NotImplementedError`

All seven raised exceptions; none crashed the test process.

## 2. Tests passed

- **32/32 live runs executed and returned `status: "ok"`**, `source: "live"`.
- **32/32 response-schema checks passed** with exactly the documented 17 response fields.
- **Arm behavior checks passed for all runs:**
  - Arm A: no verifier call, `verifier_details: null`, `verifier_action: "not_checked"`, raw answer unchanged.
  - Arm B: `support_only` verifier used on every run.
  - Arm C: `context_aware` verifier used on every run.
  - Arm D: `context_aware` verifier plus independent repair; recomputed repair output matched every saved response.
  - Flagged B/C answers abstained with `ABSTAIN_PHRASE`.
  - D did **not** automatically abstain on every flagged answer: `ADV-0063` was flagged, and D repaired it to `"12 months."` with `repair_changed: true`, `repair_reason: "extractive_repair"`.
- **Response-field invariants passed for all runs:**
  - `retrieved_documents` IDs were consistent with `retrieved_doc_ids`.
  - All citations were within retrieved context document IDs.
  - `verifier_details.qid` was `null`; `used_ground_truth` was `false`.
  - `verifier_reason` matched the documented `_verifier_reason()` formatting.
  - `latency_s` matched recorded timing and did not exceed wall elapsed time beyond small overhead.
  - Raw answers were identical across arms for the same question.
- **Primary six-question set:** all 24 arm outcomes matched expected results and frozen-evaluator correctness.
- **Targeted flagged test `ADV-0063`:** demonstrated A raw wrong answer, B/C flagged→abstain, and D extractive repair; expected arm definitions passed.
- **`ADV-0088` Arm A/B:** raw answer and support-only verification passed.

## 3. Tests failed

### Genuine defect failure

- **`ADV-0088` arms C and D falsely abstained.**
  - Raw answer was correct: warranty periods of 12 and 24 months.
  - Arm B accepted it.
  - Arm C flagged it as `wrong_entity` / `absent_variant`.
  - Arm D applied `scope_guard:wrong_entity` and abstained.
  - Cause: the `NimbusBook 14 Laptop` entity was assigned `requested_tokens: ["x200"]`, although `X200` belongs only to `VoltEdge X200 Smartphone` in the same multi-entity question. The token extraction is global to the question instead of scoped to each entity mention.

### Expected benchmark-correctness failures, not arm-mechanic failures

- **`ADV-0063` arms A, B, and C were benchmark-incorrect:** A generated `"12 ஆண்டுகள்"` (wrong unit), B/C abstained because flagged, and D produced the correct `"12 months."`. This is consistent with the frozen arm definitions.
- Overall frozen-evaluator correctness across extended tests: **27/32**; the two unexpected failures are `ADV-0088` C and D.

### Quality/behavioral failure

- **`ADV-0109` Tamil question produced an English raw answer** (`"No, Sanjeevani Cough Syrup 100ml cannot be returned..."`) across all arms, despite `SYSTEM_PROMPT` Rule 3 requiring the answer to use the same language as the question.
- **`ADV-0063` Tamil question:** Arm D repaired to English `"12 months."` because repair unit labels are hard-coded in English. This is documented as current repair implementation behavior, but it does not preserve the question language.

## 4. Tests not executed

- Actual HTTP endpoint tests for `/api/query`, `/api/runs`, `/api/compare`, `/api/fixes`: these endpoints are proposed only; no HTTP implementation exists.
- Live-model `review` action path; no selected live case produced raw `review` action.
- Runtime exception inside an actual model/verifier call; only pre-validation and initialization failures were tested live.
- Other supported language labels such as Hindi, Telugu, Kannada, and Hinglish.
- An explicit `absent_category` case; the selected mismatch case covered `absent_entity_variant`.
- Empty `fixes` success path and lowercase-arm success path were not included in this smoke run; validation code inspection and earlier focused checks covered the former.

## 5. Runtime and latency observations

Per-arm live latency (`latency_s`, seconds; includes 8 questions per arm):

| Arm | Min | Max | Mean | Total |
|---|---:|---:|---:|---:|
| A | 82.063 | 142.342 | 110.309 | 882.472 |
| B | 15.314 | 41.652 | 29.043 | 232.342 |
| C | 14.125 | 38.122 | 26.576 | 212.604 |
| D | 16.997 | 47.047 | 27.537 | 220.293 |

- Total recorded model latency across 32 runs: approximately **1,547.7 s**.
- Total wall time for query loops: approximately **1,548.1 s**.
- Pipeline initialization added about **20 s** per process load.
- The first arm for each new question was much slower (82–142 s); subsequent arms on the same question were 14–47 s. This is consistent with warm prompt-prefix/cache reuse, but this was not investigated further.
- No test ran multiple model inferences concurrently.

## 6. Bugs discovered

1. **High priority — Multi-entity variant-token leakage in the context-aware verifier.**
   - Location: `src/diagnose_fix/verifier.py:123-169`
   - `_requested_variant_tokens(question, entity)` scans the entire question for model-number tokens and applies them to every matched entity. `match_entities()` then marks unrelated entities `variant_conflict: true`.
   - Reproduced live with `ADV-0088`: `NimbusBook 14 Laptop` received `requested_tokens: ["x200"]`, causing C to flag a correct answer and D to abstain.
   - This affects valid multi-document questions containing another entity's model token.

2. **Medium/high priority — Language preservation gaps.**
   - Location: `src/rag/prompting.py:19`, `src/rag/prompting.py:70-73`, `src/rag/pipeline.py:89-95`
   - `SYSTEM_PROMPT` requests answering in the question's language, but `language_label` is not passed into prompt construction and is only recorded/echoed.
   - Location: `src/diagnose_fix/repair.py:16-22`, `src/diagnose_fix/repair.py:96-101`
   - Extractive repair formats units using fixed English labels (`days`, `months`, `GB`, etc.), so Tamil inputs can be repaired into English answers.

3. **Low priority — Unclear initialization failure diagnostics.**
   - Missing index directory raises a raw FAISS `RuntimeError` with C++ implementation details instead of a clear pipeline/index initialization error.
   - Related code: `src/rag/vector_store.py` (`FaissVectorStore.load`) and `src/live_pipeline.py` (`initialize_pipeline`).

## 7. Contract mismatches

- **API response contract:** no mismatches found across all 32 live responses. All required fields, types, action mappings, repair fields, IDs, citations, language echo, and status values matched `docs/api_contract.md` and `docs/verifier_repair_contract.md`.
- **Proposed HTTP behavior:** not implemented, exactly as documented in `docs/api_contract.md`; therefore untestable live.
- **Verifier behavior versus documented entity-scope intent:** the false `absent_variant` result on `ADV-0088` contradicts the intended entity-specific scope behavior described for the context-aware verifier.
- **Generation behavior versus prompt rule:** `SYSTEM_PROMPT` says answers must match the question language, while one Tamil live question returned English. The API contract only says `language` is echoed and does not promise language enforcement, so this is an implementation/prompt-contract gap rather than an API-schema mismatch.

## 8. Recommended fixes ranked by priority

1. **P0 — Make variant-token extraction entity-scoped in the context-aware verifier.**
   - Restrict variant/model-number tokens to the text span associated with each matched entity, or otherwise prevent tokens belonging to one entity from being applied to another.
   - Add regression coverage for valid multi-entity questions such as `ADV-0088`, plus true `absent_variant` cases.
   - Reassess the impact on frozen heldout results before changing any published evaluation artifacts; do not overwrite existing artifacts.

2. **P1 — Decide and implement language preservation for generation and deterministic repair.**
   - Pass the language label into prompt construction or enforce an explicit language instruction.
   - Make extractive repair preserve or localize units according to the question language.
   - Because this changes prompt/repair behavior and may affect frozen experiment definitions/prompt hashes, obtain approval before implementation.

3. **P2 — Wrap index-loading failures with a clear initialization exception.**
   - Surface a concise message naming the missing index directory/file and suggested startup check.

4. **P3 — Add an automated live-smoke test harness** using the saved case selections and contract assertions, with model-heavy tests separately marked so they are not run unintentionally in CI.

## 9. Exact files requiring modification for discovered issues

- Multi-entity verifier bug:
  - `src/diagnose_fix/verifier.py`
  - Add regression tests in `tests/test_verifier.py` (or a new verifier test file)
- Language preservation:
  - `src/rag/prompting.py`
  - `src/rag/pipeline.py`
  - `src/diagnose_fix/repair.py`
  - Add regression tests in `tests/`
  - Update `docs/verifier_repair_contract.md` if repair-language behavior changes
  - Update `docs/api_contract.md` only if the API begins guaranteeing output-language behavior
- Optional clearer initialization errors:
  - `src/rag/vector_store.py` or `src/live_pipeline.py`

## Saved raw evidence

- `/tmp/opencode/live_smoke_runs.jsonl`
- `/tmp/opencode/live_smoke_extra_runs.jsonl`
- `/tmp/opencode/invalid_input_results.json`

No fixes had been implemented at the time this report was saved; fixes were awaiting approval.

---

## 10. Resolution after Role 3 implementation (`part_b_v3`)

The issues above were observed against the original `part_b_v1` implementation
and preserved as historical evidence. They are addressed as follows:

- **Multi-entity variant leakage (`ADV-0088`)**: fixed in `src/diagnose_fix/verifier.py` (`part_b_v3`) by entity-scoped alias/variant matching and entity-scoped source-fact lookup. Valid multi-entity answers now pass; absent variants on an entity still produce `wrong_entity` / `absent_target` only for that entity.
- **Repair language preservation**: fixed in `src/diagnose_fix/language.py` and `src/diagnose_fix/repair.py`. Extractive numeric and polarity repairs are localized for English, Hindi, Telugu, Kannada, Tamil, Tanglish and Hinglish (for example `ADV-0063` Tamil warranty repairs to Tamil months), using the same unit vocabulary consumed by the evaluator.
- **Conflicting evidence, unnecessary abstention, extra claims and malformed output**: support checks now detect opposite source facts (`conflicting`) and force `ABSTAIN_PHRASE` in repair; unnecessary abstention (`ADV-0117`) is repaired; missing/unparseable outputs are reviewed safely rather than passed through.
- **Regression/exit checks**: `tests/test_verifier.py` (12) and `tests/test_role3_verification_repair.py` (26 at that checkpoint) pass. New offline evaluations in `artifacts/part_b/eval_role3_v3_dev_30` and `eval_role3_v3_heldout_90` report D accuracy 30/30 and 90/90 respectively; frozen artifacts were left untouched.
- **Superseded by section 11:** prompt/language-label plumbing in `src/rag/prompting.py` / `pipeline.py` was intentionally left unchanged at the v3 checkpoint; the final hardening pass now adds additive recognized-label prompt plumbing and context-aware language matching while keeping `SYSTEM_PROMPT` and unrecognized-label prompts unchanged.

---

## 11. Final language-matched-repair hardening (`part_b_v3`, current)

No live model inference was rerun after the v3 checkpoint; the historical live
smoke evidence above remains historical. The issues identified there and in the
later audit are resolved in source and verified deterministically:

- **Standalone imports/dependencies (Problem A):** copied the real `src/rag/`,
  `data/`, `tests/test_verifier.py`, `scripts/part_b/` and frozen baseline
  answer directories into `role3-work/`; no dummy modules added. Running pytest
  and importing `diagnose_fix.repair` from inside `role3-work/` works.
- **Multi-entity variant leakage (Problem B):** variant/model tokens are owned
  only by overlapping or immediately preceding adjacent alias spans; there is
  no global nearest-alias fallback. Unknown model tokens are tracked
  (`intent.unknown_model_tokens`) and can trigger `wrong_entity`; scope uses
  canonical `ATTRIBUTE_FIELD`/`UNIT_FAMILY` mappings; non-abstaining
  `absent_target` yields `flag_scope`.
- **Language preservation (Problem C):** `language.py` adds Romanized
  Hinglish/Tanglish markers and answer-language classification/neutrality;
  `ContextAwareVerifier` emits additive `language`/`language_check` fields and
  `flag_language` for otherwise supported answers; `SupportOnlyVerifier` does
  not language-check. `ExtractiveRepair` repairs language mismatches through
  localized extraction/polarity and safely handles malformed verifier output.
  `live_pipeline.py` resolves the language once and propagates it to
  `RAGPipeline.answer` and `verifier.verify`; the response `language` echo and
  17-field contract are unchanged.
- **Prompt propagation:** `build_messages(..., language_label=...)` appends a
  target-language rule only for recognized labels; omitted/unknown labels return
  the frozen prompt pair byte-for-byte; `SYSTEM_PROMPT` is unchanged.
- **Verification:** `pytest -q` now passes **56 tests** (12 baseline + 44 Role 3).
  New offline outputs `artifacts/part_b/eval_role3_v4_dev_30` and
  `eval_role3_v4_heldout_90` report D legacy/entity-scoped accuracy 30/30 and
  90/90 with zero residual answerable language mismatches; A/B raw, C-gated and
  D language/flag diagnostics are recorded in those artifacts. Frozen baseline
  answers and `eval_role3_v3_*` remain untouched.
- **Live model/index smoke (finalization):** representative real-model runs
  were executed against the existing project `bge-m3` embedding model, Qwen3
  GGUF generator and 61-vector FAISS index: English multi-document arms A–D,
  Tamil arm A and arm D, and Tanglish arm D. Initialization, generation,
  language propagation, verification, localized repair and stage callbacks all
  succeeded. Exact outputs and timings are in `docs/final_verification_report.md`.
  Model weights and the index remain outside `role3-work/` (not committed).

---

## 12. Hybrid semantic smoke evidence (`part_b_v4_hybrid`)

These are later, separate live runs; earlier sections remain historical v3 records.

- **Hybrid shared smoke (`smoke_v4_hybrid`, `/tmp/opencode/live/smoke_v4_hybrid`)**:
  `ADV-0001` with shared generation and selective hybrid verification. All four
  arms returned `ok`; raw abstention was accepted; semantic status was
  `not_escalated`; shared-mode `pipeline_elapsed_s` included the baseline time.
- **Forced semantic smoke before fix (`smoke_semantic_always`, advanced only in
  `/tmp`, not published)**: `ADV-0055` exposed both a Kannada unit bug
  (`12 ವರ್ಷಗಳ` treated as months) and Qwen translating `12 ವರ್ಷಗಳ` into
  “12 months” in its analysis. This motivated the exact-substring claim-text
  validator and prompt hardening.
- **Forced semantic smoke after fixes (`smoke_semantic_v2`)**:
  `ADV-0055`, arm B, hybrid/`always`. Generation ~120.07 s; semantic call
  ~154.9 s; semantic claim text was exactly `12 ವರ್ಷಗಳ ವಾರಂಟಿ`, unit `years`,
  verdict `CONTRADICTED` with `value_mismatch` against deterministic `144`
  months vs source `12`; deterministic support was already `contradictory`.
  This is a real smoke on a failure case, not a full live benchmark.
- **Frozen-answer dev replay (`artifacts/part_b_live_replay/dev_30_hybrid_replay_v1`)**:
  120 records, explicitly `replay_only: true`; full metrics are in
  `docs/hybrid_semantic_verification.md` section 8.
- **Frozen-answer heldout replay (`artifacts/part_b_live_replay/heldout_90_hybrid_replay_v1`)**:
  360 records, 0 failures, `replay_only: true`; A/B/C/D accuracy 71/73/61/90 of
  90, D repairs 32/32 after the Telugu `మాసాల` months-vocabulary fix; metrics
  in `docs/hybrid_semantic_verification.md` section 8.
- **Completed new live run**: `artifacts/part_b_live/hybrid_shared_v1`
  contains the completed 120-case benchmark — **480/480 records, all ok, 0
  failures** (manifest `complete`; live accuracy A/B/C/D =
  0.6250/0.6917/0.7250/0.9417, D repair success 1.000; see final report
  section 10.2 for full metrics and documented hybrid-vs-legacy deltas).
