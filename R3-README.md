# Role 3 — Verification & Repair Engine + Pipeline Owner (`part_b_v4_hybrid`)

GitHub-ready contribution overlay for the Diagnose-and-Fix multilingual RAG
stress-testing tool (GHCI 27 Hackathon), prepared for branch
`role3/language-matched-repair`.

All paths mirror the repository root. The folder is self-contained for imports,
unit/regression tests and offline evaluations; model weights, virtual
environments and the FAISS index are intentionally not bundled.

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
| `artifacts/part_b_live/` | Real live benchmark outputs; contains a resumable partial run (`hybrid_shared_v1`, 213/480 records across 54 cases at snapshot) and is not yet a completed 120-case benchmark. |
| `artifacts/part_b_live_replay/` | Explicitly labeled replay outputs using frozen live baseline answers with real Qwen verification/repair (not new RAG generation). |

### Directory layout (repository-relative)

```text
role3-work/
├── README.md
├── requirements.txt
├── pytest.ini
├── docs/
│   ├── api_contract.md
│   ├── final_verification_report.md
│   ├── hybrid_semantic_verification.md
│   ├── role3_changelog.md
│   ├── smoke_test_results.md
│   └── verifier_repair_contract.md
├── src/
│   ├── live_pipeline.py
│   ├── diagnose_fix/{__init__,claims,language,repair,semantic,verifier,verifier_v2}.py
│   └── rag/{__init__,chunking,config,embeddings,llm,pipeline,prompting,utils,vector_store}.py
├── scripts/part_b/{diagnose_failures,evaluate_arms,evaluate_hybrid_replay,generate_adversarial,run_cases,run_live_benchmark,verify_baseline}.py
├── tests/{test_hybrid_semantic,test_live_benchmark_runner,test_role3_verification_repair,test_verifier}.py
├── data/
└── artifacts/part_b/
```

## Installation and dependency setup

Requirements: Python 3.10+ (verified on Python 3.11).

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`requirements.txt` lists direct runtime/test dependencies with compatible
lower bounds:

- `numpy`, `faiss-cpu`, `sentence-transformers`, `llama-cpp-python`
- `pytest`

`sentence-transformers` brings compatible PyTorch/Transformers dependencies.
If a prebuilt `llama-cpp-python` wheel is unavailable for your platform, a
C++/CMake toolchain may be required by its build. No model weights are bundled;
tests and offline evaluation do not require model downloads.

For live generation in a full project checkout, the RAG configuration expects:

- `models/bge-m3/` — `BAAI/bge-m3` embedding model
- `models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf` — local GGUF generator
- `artifacts/index/` — `index.faiss`, `chunks.jsonl`, `manifest.json`

These resources are ignored and are not part of this contribution. In a full
checkout they can be downloaded/built with the repository’s existing model and
index scripts; do not commit weights or indexes.

## Tests

Run from the contribution directory after activating the environment:

```bash
python -m pytest -q
```

Expected result: **95 passed**. The tests cover unit, regression, fake-RAG
live-wrapper integration, arms A–D, multilingual and Tamil/Tanglish behavior,
multi-entity/multi-document claims, variant ownership, malformed-output safety,
hybrid semantic grounding/numeric/cache behavior and live/replay runner
integrity. They do not require model weights.

Useful targeted runs:

```bash
python -m pytest -q -k "variant or multi_entity or unowned or swapped or wrong_variant or multi_doc"
python -m pytest -q -k "language or localized or tanglish or romanized or prompt or repair_is"
```

Direct import verification (with `src` on `PYTHONPATH`):

```bash
PYTHONPATH=src python -c "import rag, rag.pipeline, live_pipeline; from diagnose_fix.verifier import VERIFIER_VERSION, build_verifier; from diagnose_fix.repair import ExtractiveRepair; from diagnose_fix.language import detect_language; print(VERIFIER_VERSION)"
```

## Evaluation

The offline evaluator reads frozen baseline answers (arms A–D responses are
derived from those baselines using the verifier/repair) and accepts a fresh
output directory. Regenerate into a temporary directory to avoid overwriting
the published v4 outputs:

```bash
python scripts/part_b/evaluate_arms.py \
  --cases data/part_b/dev_cases.jsonl \
  --run-dir artifacts/part_b/part_b_dev_A_baseline \
  --out-dir /tmp/role3_eval_dev_30

python scripts/part_b/evaluate_arms.py \
  --cases data/part_b/heldout_cases.jsonl \
  --run-dir artifacts/part_b/part_b_heldout_A_baseline \
  --out-dir /tmp/role3_eval_heldout_90
```

Published outputs: `artifacts/part_b/eval_role3_v4_dev_30` and
`artifacts/part_b/eval_role3_v4_heldout_90`. Regeneration reproduces identical
summaries, records and Markdown reports (ignoring timestamp/path metadata).

| Split | Metric | A | B | C | D |
|---|---|---:|---:|---:|---:|
| dev 30 | legacy correct | 26/30 | 27/30 | 20/30 | **30/30** |
| dev 30 | entity-scoped correct | 26/30 | 27/30 | 20/30 | **30/30** |
| dev 30 | correct + language | 19/30 | 20/30 | 20/30 | **30/30** |
| heldout 90 | legacy correct | 71/90 | 74/90 | 61/90 | **90/90** |
| heldout 90 | entity-scoped correct | 71/90 | 74/90 | 61/90 | **90/90** |
| heldout 90 | correct + language | 58/90 | 61/90 | 61/90 | **90/90** |

Heldout context-aware flags: 58 `accept`, 19 `flag_support`, 13
`flag_language`; all 13 context-aware flags on legacy-gold-correct cases are
language-only (0 non-language false flags). C gates language mismatches to
abstention, so its legacy accuracy drops from historical v3 (27/30 dev, 74/90
heldout) to 20/30 and 61/90; D repairs them with zero residual answerable
language mismatches. Frozen baseline and historical v3 artifacts remain
unchanged.

## Hybrid semantic verification (`part_b_v4_hybrid`)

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
- **New live run status (snapshot, incomplete)**: `hybrid_shared_v1` resumed
  cleanly from its checkpoint and reached **213/480 executions over 54 cases**
  (53 full A–D cases + 1 arm-A-only), all `status=ok`, 0 failures, before being
  paused for this commit. Snapshot metrics (partial, not final): correct
  A/B/C/D = 35/38/43/50 of 54/53/53/53; D repairs 23 changed; 21 fresh Qwen
  analysis calls + 24 cache hits. Outputs are in
  `artifacts/part_b_live/hybrid_shared_v1/` with `--resume` support; **resume
  with the command below to finish the remaining 66 cases — do not report this
  snapshot as a completed 120-case benchmark.**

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

Live full benchmark command (resumable, requires parent `models/` and
`artifacts/index/`):

```bash
python scripts/part_b/run_live_benchmark.py \
  --cases data/part_b/dev_cases.jsonl data/part_b/heldout_cases.jsonl \
  --run-id hybrid_shared_v1 \
  --out-root artifacts/part_b_live \
  --index-dir ../artifacts/index \
  --embedding-model ../models/bge-m3 \
  --llm-model ../models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf \
  --generation-mode shared --semantic-mode hybrid \
  --semantic-policy selective --resume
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
- The full 120-case new live benchmark was not completed (only a partial live
  run plus real live smokes and replay runs); actual CPU inference is ~90–150 s
  per case on the powersave host. Replay outputs use frozen baseline answers
  and are labeled replay-only. Model weights/index are not committed.
- No push to `role3/language-matched-repair` has been performed; integration
  requires explicit authorization/commit.

## Final completion report

See `docs/final_verification_report.md` for exact verification commands,
actual test/live/evaluation results, frozen-artifact hashes and the responsibility
checklist, hybrid benchmark/replay results and acceptance A–E classification.
See `docs/hybrid_semantic_verification.md`,
`docs/verifier_repair_contract.md` (sections 10–12) and
`docs/api_contract.md` (sections 12–13) for current interfaces.
