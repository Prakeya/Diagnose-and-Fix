# Role 3 (Verification & Repair Engine) Changelog

> **Consolidation note:** Historical entries below mention `role3-work/`, an earlier standalone staging folder. In commits `8251ea4` and `fea98f3`, all Role 3 code, tests, scripts, datasets, and artifacts were consolidated directly into the repository root (`src/`, `tests/`, `scripts/`, `data/`, `artifacts/`). Run all commands from the repository root.

## Unreleased — hybrid semantic verification & evidence-constrained repair (`part_b_v4_hybrid`)

Public version constants: legacy `VERIFIER_VERSION` stays `part_b_v3`;
hybrid adds `HYBRID_VERIFIER_VERSION = "part_b_v4_hybrid"` and
`SEMANTIC_VERSION = "part_b_v4_hybrid_semantic"`. Arms A–D, the 17-field live
contract, and frozen deterministic behavior are unchanged.

### Added
- `src/diagnose_fix/semantic.py`: `QwenSemanticEngine` reusing
  `rag.llm.LocalLLM` (no NLI model/dependency); atomic claim decomposition,
  strict JSON schema with exact answer-substring `text`, verbatim evidence
  quote, entity scope, numeric unit gate, conservative fallback; in-process
  request cache shared across B/C/D (`cache_hit` / `model_latency_ms`).
- Hybrid verifiers in `verifier.py` via `build_verifier(..., semantic_engine,
  semantic_policy)` with policies `selective` / `always` / `off`; deterministic
  verifier stays authoritative; semantic only on escalated/flagged paths.
- Semantic repair in `repair.py`: exact `from`→`to` edits only, otherwise
  `ExtractiveRepair` fallback; accepted reason `semantic_evidence_repair`.
- `src/live_pipeline.py`: hybrid wiring, shared baseline records,
  `baseline_record` reuse, `pipeline_elapsed_s` (includes shared baseline by
  design), semantic config passthrough, `last_repair_details`.
- `scripts/part_b/run_live_benchmark.py`: resumable A–D live runner with
  incremental `results.jsonl` appends, manifest progress, report-only mode,
  partial-arm reporting, `--resume`, `--retry-errors`, `--skip-model-hash`.
- `scripts/part_b/evaluate_hybrid_replay.py`: explicit frozen-answer replay
  harness (`replay_only: true`) with `--resume`.
- Tests: `tests/test_hybrid_semantic.py` (32) + `tests/test_live_benchmark_runner.py`
  (7); suite **95 passed**.

### Fixed
- Exact-substring claim grounding (`claim_text_not_in_answer`).
- Kannada year inflections (`ವರ್ಷಗಳ` etc.) and Telugu month synonyms
  (`మాసం/మాసాల/మాసాలకు/మాసాల్లో`) in `UNIT_TERMS` (shared by verifier and
  evaluator; benchmark data untouched). Found via heldout replay: Qwen's
  accepted repair `24 మాసాల` was scored wrong; after the fix D is 90/90 with
  repair 32/32 on heldout replay.
- `validate_repair_proposal` rejects unresolvable numeric units with
  `repair_numeric_unit_unresolved`.

### Benchmark status (honest)
- Dev 30 + heldout 90 completed as **explicit replay** (frozen live answers +
  actual Qwen): D 30/30 and 90/90; see `docs/hybrid_semantic_verification.md` §8.
- New **live** run `hybrid_shared_v1` **completed**: 480/480 records over 120
  cases (all ok, 0 failures; manifest `complete`); live accuracy A/B/C/D =
  0.6250 / 0.6917 / 0.7250 / 0.9417, D repair success 1.000 (53/53),
  53 fresh Qwen analyses + 82 cache hits; legacy-comparison deltas
  (B −4, C −1, D −4) documented honestly in final report §10.2.

## Unreleased — language-matched-repair hardening (`part_b_v3` public interface)

Public version constant remains `part_b_v3`; this pass hardens the existing
Role 3 contribution inside `role3-work/` and keeps the published call
signatures and response keys compatible.

### Fixed
- **Standalone dependency fix (Problem A).** The contribution folder now
  contains the real project dependencies it imports (`src/rag/*.py`,
  `data/*`, `scripts/part_b/*.py`, `tests/test_verifier.py`, and the frozen
  baseline answer directories) instead of relying on imports outside
  `role3-work/`. Importing `diagnose_fix.repair` or running pytest from inside
  `role3-work/` no longer fails with `ModuleNotFoundError: No module named 'rag'`.
  No dummy modules or import hacks were added.
- **Multi-entity variant leakage (Problem B).** `_DocumentIndex._owners_for_span`
  no longer falls back to a global nearest alias. A variant/model token is owned
  only by an overlapping alias or by the immediately preceding adjacent alias;
  an unowned token such as `X300` cannot be attributed to `NimbusBook 14 Laptop`.
  Unknown model tokens are tracked separately (`intent.unknown_model_tokens`),
  answer-side wrong variants are scope-flagged (`wrong_entity`), and
  `flag_scope` now also covers non-abstaining `absent_target` scope results.
  Stored scope parameter checks now map `ATTRIBUTE_FIELD` family names and
  `UNIT_FAMILY` unit conversions correctly (including `delivery` as
  `time_days` and `price` as `money_inr`).
- **Language preservation (Problem C).**
  - `language.py`: added romanized Hinglish/Tanglish markers (`saal`, `mahine`,
    `din`, etc.) and `classify_answer_language` / `answer_matches_language`
    with matched/mismatch/neutral/not_checked statuses; numeric/unit-only
    answers such as `5000 mAh` or `₹18,999` are language-neutral.
  - `verifier.py`: `ContextAwareVerifier` checks the recovered answer against
    the requested language when a deterministic attribute target exists and
    emits additive `language` and `language_check` fields plus action
    `flag_language`. `SupportOnlyVerifier` keeps its support-only contract
    (language checking disabled). Malformed/abstaining/unavailable answers are
    never language-flagged.
  - `repair.py`: hardened against malformed `verifier_out` values (non-dict
    output, unknown actions, inconsistent `flagged`/`action`, non-dict
    intent/support/scope, malformed entities/IDs) and safe-abstains with
    `malformed_verifier_output` instead of raising. Polarity repair now uses
    the shared `_expected_polarity` check, honoring a specific value in the
    question (for example a 15-day return question against a 12-day policy
    repairs to `No.`). Flagged language mismatches are repaired by the same
    deterministic localized extraction/polarity paths.
  - `rag/prompting.py` and `rag/pipeline.py`: `build_messages` accepts an
    optional `language_label`; recognized labels append an explicit
    target-language rule (`Tamil in Tamil script`, `Tanglish ...`, etc.), while
    omitted/unknown labels return the frozen prompt pair byte-for-byte.
    `RAGPipeline.answer` propagates `language_label` into prompt construction
    and still records/echoes it. `SYSTEM_PROMPT` itself is unchanged.
  - `live_pipeline.py`: resolves `detect_language(question, language)` once and
    passes that canonical label to `RAGPipeline.answer(language_label=...)` and
    `verifier.verify(..., language=...)`; response `language` still echoes the
    request value, the 17-field response shape and arms A–D/error/stage
    contracts are unchanged. The resolved target is not emitted as a new
    response field.
- **Ordered multi-document claims.** When a single-attribute answer names
  multiple entities first and then gives one numeric claim per entity in order
  (for example `"... X and Y ... 12 ... and 24 ..."`), claims are associated to
  entities in answer mention order. Swapped order is still contradictory and
  explicitly labeled per-entity answers keep existing behavior. This was found
  during live Tamil verification of `ADV-0085`.
- **Evaluator audit.** `scripts/part_b/evaluate_arms.py` now records additive
  language diagnostics (`language` status/matches per arm), entity-scoped
  numeric correctness (catches swapped multi-entity values while allowing
  shared identical values), `correct_with_language`, language-mismatch counts,
  context-aware action counts, and separates language-only flags from factual
  false flags. Legacy `correct`, `false_abstentions_on_answerable`, and
  `unsafe_answers_on_abstain_expected` remain for comparability.

### Added tests
- `tests/test_role3_verification_repair.py` now contains 44 deterministic
  tests (56 total with the 12 copied baseline verifier tests), covering
  romanized markers, answer-language classification/neutrality, prompt
  language directive, RAG prompt propagation, language flagging by
  context-aware only, live pipeline language resolution/repair, multi-entity
  variant ownership/isolation, wrong-variant answers, swapped multi-entity
  facts, specific-value scope/polarity, and malformed verifier-output safety.

### Verification (fresh, separate v4 evaluations)
Commands were run from `role3-work/` using the project Python 3.11 environment with `requirements.txt` installed:
- `pytest -q`: **56 passed**.
- Offline frozen baseline answers evaluated into new directories
  `artifacts/part_b/eval_role3_v4_dev_30` and
  `artifacts/part_b/eval_role3_v4_heldout_90` (v3 artifacts and baseline
  answer directories untouched):
  - Dev 30: legacy correct A 26/30, B 27/30, C 20/30, D 30/30; entity-scoped
    correct A 26/30, B 27/30, C 20/30, D 30/30; correct+language A 19/30,
    B 20/30, C 20/30, D 30/30.
  - Heldout 90: legacy correct A 71/90, B 74/90, C 61/90, D 90/90; entity-scoped
    correct A 71/90, B 74/90, C 61/90, D 90/90; correct+language A 58/90,
    B 61/90, C 61/90, D 90/90.
  - Heldout language mismatches on answerable cases: raw A 17, B 13, C 0,
    D 0; context-aware actions: 58 accept, 19 flag_support, 13 flag_language;
  - C legacy accuracy drops from the v3 27/30 (dev) and 74/90 (heldout) to
    20/30 and 61/90 because C now abstains on correct-value/wrong-language raw
    answers as required by the context-aware flag→abstention arm contract.
    Those 7 dev and 13 heldout context-aware false flags on legacy-gold-correct
    are all language-only flags (0 non-language false flags). D repairs all
    language mismatches, so D has 0 language mismatches and 100% legacy and
    entity-scoped accuracy on both splits.

### Finalization (packaging, live integration, documentation)
- Added `requirements.txt` with compatible lower-bound runtime/test dependencies
  (`numpy`, `faiss-cpu`, `sentence-transformers`, `llama-cpp-python`, `pytest`);
  installed-environment verification reports all requirements satisfied and
  `pip check` clean.
- Removed machine-specific absolute interpreter/workspace paths from
  documentation and added portable environment setup, test, evaluation and
  integration instructions.
- Ran actual live-model/index verification against the existing repository
  resources (`bge-m3`, Qwen3-4B GGUF, FAISS index with 61 vectors / 30 docs):
  initialization, all four arms on an English multi-document question, Tamil
  generation/verification/repair, and Tanglish language-mismatch repair.
- Re-verified all offline v4 evaluation JSON/report outputs by regenerating into
  a temporary directory and diffing (identical); confirmed frozen baseline and
  v3 artifact hashes match their preserved repository copies.
- Full current verification details are recorded in
  `docs/final_verification_report.md`.

### Historical v3 evaluation (preserved artifacts)
- Dev 30: A 26/30, B 27/30, C 27/30, D 30/30.
- Heldout 90: A 71/90, B 74/90, C 74/90, D 90/90.
- `artifacts/part_b/eval_role3_v3_*` are unchanged historical outputs; v4
  directories supersede them for language-aware evaluation.

### Known limitations
- Language matching is deterministic and only runs in the context-aware
  profile when parsed intent has at least one checkable attribute; general
  prose-only questions are not language-flagged or rewritten.
- Prompt enforcement applies to recognized language labels; unknown free-form
  labels leave the frozen prompt unchanged.
- No live model/index inference was rerun in this pass; prompt propagation is
  verified with fake RAG/LLM components and deterministic offline evaluation.
