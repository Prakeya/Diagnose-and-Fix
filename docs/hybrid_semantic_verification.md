# Hybrid Semantic Verification and Evidence-Constrained Repair

This document describes the `part_b_v4_hybrid` upgrade of Role 3 while
preserving the published deterministic `part_b_v3` interface.

## 1. Design goals and constraints

The deterministic verifier remains the safety authority. The hybrid layer adds
an optional Qwen-backed semantic analysis path for cases that the deterministic
parser cannot decide confidently, without weakening any existing check:

- Preserve all `part_b_v3` call signatures and response keys; requesting a
  deterministic verifier with no semantic engine produces the same
  `VERIFIER_VERSION = "part_b_v3"` output shape and behavior.
- Offer hybrid profiles only when an engine exposing callable `analyze` is
  passed explicitly to `build_verifier(...)` or enabled through
  `LivePipeline(..., semantic_mode="hybrid")`.
- Never allow a model claim to override deterministic numerical
  contradictions, scope violations, language failures, or malformed output.
- Keep all semantic outputs auditable: raw model response, parsed output,
  validation reason, accepted claims, rejected claims, latency and cache state.
- Reuse the existing local Qwen3-4B GGUF server infrastructure; no extra model
  or dependency is required.

## 2. Implemented components

### `src/diagnose_fix/semantic.py`

- `SEMANTIC_VERSION = "part_b_v4_hybrid_semantic"`,
  `DEFAULT_SEMANTIC_POLICY = "selective"`.
- Atomic claim decomposition and complexity signals (`decompose_claims`,
  `has_negation`, `has_mixed_script`, `complexity_signals`).
- `QwenSemanticEngine`:
  - `analyze(...)` asks Qwen for a strict JSON claim list with exact answer
    substrings (`text`), entity, attribute, kind, polarity, numeric value/unit,
    temporal type, verdict, allowed evidence IDs and an exact verbatim evidence
    quote. The prompt asks for a one-sentence reason and JSON only.
  - `propose_repair(...)` asks for exact `from`→`to` replacement edits and a
    completed answer; no free-form rewrite is allowed.
  - Deterministic calls use `temperature=0.0` and the configured seed through
    the extended `LocalLLM.generate(..., max_tokens=..., temperature=...,
    seed=...)` interface.
  - Identical requests are cached in-process. B, C and D share one engine
    instance in `LivePipeline`, so a semantic analysis is computed once per
    unique request and later arm calls record `cache_hit: true` with
    `model_latency_ms` retained. Cache hits are not model calls.
- `validate_semantic_analysis(...)`:
  - Rejects malformed schemas, non-object claims, invalid verdicts/attributes,
    missing numeric values, missing/verbatim-invalid quotes, disallowed or
    missing documents and unknown/ambiguous entities.
  - Requires every claim `text` to be an exact normalized contiguous substring
    of the original answer (`claim_text_not_in_answer` otherwise), preventing
    a model from translating or rewriting an answer claim into a different
    fact.
  - Enforces entity-specific evidence scope (`entity_evidence_mismatch`).
  - Runs a deterministic numeric gate (`numeric_value_missing`,
    `numeric_unit_unresolved`, `numeric_attribute_unresolved`, `no_source_fact`,
    `unit_or_family_mismatch`, `value_mismatch`, `conflicting_source_facts`)
    against the verifier's source metadata before a semantic verdict can be
    used.
- `validate_repair_proposal(...)`:
  - Requires ordered exact edits that reconstruct the original answer plus
    edits, allowed and verbatim evidence quotes, negation grounding, matching
    output language and deterministic support/scope after reconstruction.
  - Rejects unsafe proposals with explicit reasons and lets the deterministic
    `ExtractiveRepair` path handle fallback.

### `src/diagnose_fix/verifier.py`

- `HYBRID_VERIFIER_VERSION = "part_b_v4_hybrid"`.
- `HybridSemanticMixin`, `HybridSupportOnlyVerifier` (`support_only_v1_hybrid`)
  and `HybridContextAwareVerifier` (`context_aware_hybrid`).
- `build_verifier(kind, documents=None, semantic_engine=None,
  semantic_policy="selective")` returns legacy classes when no usable engine is
  supplied and hybrid classes otherwise.
- Selective escalation (`semantic_policy="selective"`) analyzes non-abstaining,
  on-scope answers when deterministic support is unsupported/insufficient/
  ambiguous/uncertain/not_checked, or on complexity signals (negation or mixed
  script), or on non-numeric supported claims. Conclusive deterministic
  supported, contradictory, conflicting and scope-rejected cases are skipped.
- `semantic_policy="always"` analyzes every non-abstaining, on-scope answer for
  evaluation; `"off"` disables the semantic layer while retaining the hybrid
  output schema.
- `_merge_semantic` permits a validated semantic `SUPPORTED` result to rescue
  an otherwise inconclusive deterministic result and a validated
  `CONTRADICTED` result to flag an inconclusive result. Every deterministic
  scope guard and numerical contradiction remains authoritative. Hybrid
  outputs add `verifier_version`, `verifier_mode`, `semantic_version`,
  `semantic_policy`, `atomic_claims`, `claim_complexity`, `semantic_analysis`
  and `semantic_effect`.

### `src/diagnose_fix/repair.py`

- `ExtractiveRepair(..., semantic_engine=None, semantic_policy="selective")`.
- `_try_semantic_repair` is attempted only for `flag_support` cases with a
  non-abstaining answer whose deterministic support is contradictory,
  unsupported or insufficient (never for scope conflicts, language flags or
  malformed output).
- An accepted semantic proposal is re-verified and returned with reason
  `semantic_evidence_repair`; any validation failure falls back to the existing
  deterministic extractive repair (`extractive_repair`) or safe abstention.
- `last_repair_details` records semantic attempts and rejection diagnostics.

### `src/live_pipeline.py`

- `LivePipeline` accepts `semantic_engine`, `semantic_mode` (`None`/`hybrid`),
  `semantic_policy`; `from_config(..., semantic_mode="hybrid",
  semantic_policy="selective")` and `initialize_pipeline(...)` expose the same
  options.
- Hybrid mode creates a `QwenSemanticEngine` around the existing RAG LLM when
  its interface supports `generate`, and builds both hybrid verifiers and the
  semantic-enabled repair engine.
- `run_pipeline(..., baseline_record=None)` can execute B–D on an existing live
  baseline record (shared-generation benchmark mode). Responses are extended
  additively with context document IDs, generation raw response/prompt/models/
  timings, retrieval details, repair details, extracted claims, claim results,
  semantic mode/policy/version, errors and end-to-end `pipeline_elapsed_s`.
  The legacy `latency_s` contract (baseline retrieval+generation timing) is
  preserved. In shared mode, `pipeline_elapsed_s` includes the shared baseline
  retrieval+generation time plus verification/repair time; `shared_baseline_s`
  records the added portion.
- `info()` reports semantic configuration and versions.

### `src/rag/llm.py` and `src/diagnose_fix/claims.py`

- `LocalLLM.generate` accepts optional `max_tokens`, `temperature` and `seed`
  keyword arguments while keeping previous calls compatible.
- Kannada year inflections (`ವರ್ಷಗಳ`, `ವರ್ಷದ`, `ವರ್ಷಗಳಲ್ಲಿ`) were added to
  the multilingual years vocabulary. This fixes a real live case
  (`ADV-0055`) where `12 ವರ್ಷಗಳ` (“12 years”) was previously treated as 12
  months (base value 144 months vs source 12 months).
- Telugu month synonyms (`మాసం`, `మాసాల`, `మాసాలకు`, `మాసాల్లో`) were added to
  the months vocabulary after heldout replay showed Qwen's accepted repair
  `24 మాసాల` ("24 months") being scored wrong against a vocabulary that only
  knew `నెల*` forms. `validate_repair_proposal` additionally rejects any
  reconstructed answer whose numeric claim has an unresolvable unit
  (`repair_numeric_unit_unresolved`).

## 3. Arms and benchmark methodology

Arms A–D retain their original contracts:

| Arm | Generation | Verification | Repair |
|---|---|---|---|
| A | Live RAG | None | None |
| B | Live RAG | Support-only hybrid verifier | None; flagged answers become `ABSTAIN_PHRASE` |
| C | Live RAG | Context-aware hybrid verifier | None; flagged answers become `ABSTAIN_PHRASE` |
| D | Live RAG | Context-aware hybrid verifier | Deterministic extractive repair with optional evidence-constrained semantic repair |

`scripts/part_b/run_live_benchmark.py` runs dev_30 and heldout_90 through arms
A–D with resumable JSONL records, atomic manifests, per-execution metrics and
Markdown/JSON reports. Key distinctions:

- **Live outputs** are generated by the actual existing `bge-m3` embedding
  model, FAISS index and Qwen3-4B GGUF model. No mocked or cached generations
  are presented as live.
- **Shared generation mode** (default): one real live RAG generation is run per
  case; arms B, C and D execute their actual verification/repair on that live
  baseline record (`baseline_record`). It is reported as paired live arm
  execution, not 480 separate generations. `--generation-mode independent`
  repeats live RAG generation for every arm.
- **Legacy comparison**: `legacy_comparison` applies the deterministic
  `part_b_v3` verifier/repair logic to the same captured live raw answers. It is
  labeled as derived offline comparison, not a separate live run.
- **Metrics**: completed-OK executions are denominators unless stated.
  Verification precision/recall use raw-answer unacceptability (incorrect value
  or language mismatch) as proxy ground truth, not gold verifier annotations.
  Repair success is correct final answers / repair attempts; unsupported repair
  is changed non-abstention answers lacking supported final evidence.

## 4. Live smoke evidence for the hybrid layer

These are real model/index smoke runs, not the full benchmark:

| Run | Setup | Observed result |
|---|---|---|
| `smoke_v4_hybrid` | `ADV-0001`, shared, hybrid/selective | 4/4 arms ok; raw abstention accepted; semantic `not_escalated` for all arms; shared mode end-to-end latency now includes baseline time. |
| `smoke_semantic_always` | `ADV-0055`, shared, hybrid/`always` | Raw Kannada answer `12 ವರ್ಷಗಳ ವಾರಂಟಿ`; every arm accepted it before the Kannada unit fix; semantic call exposed the year unit error. |
| `smoke_semantic_v2` | `ADV-0055`, arm B, hybrid/`always`, after fixes | Raw answer identical; deterministic support `contradictory` (`144` months vs `12`); semantic claim text exactly quoted `12 ವರ್ಷಗಳ ವಾರಂಟಿ`, unit `years`, verdict `CONTRADICTED`, `value_mismatch`; semantic call latency ~154.9 s after ~120 s generation. |

The first forced-semantic smoke also showed why claim-text grounding is
required: with a weaker prompt the model translated the Kannada answer into
“12 months warranty” and could have called a wrong answer supported. The
implemented validator now rejects any non-verbatim claim text, and the stricter
prompt produced the exact answer substring on rerun. This is recorded as an
observed limitation of Qwen semantic extraction, not hidden.

## 5. Qwen 3 4B versus a lightweight NLI model

Decision: keep the existing Qwen3-4B GGUF engine and do not add a separate NLI
model or dependency.

Rationale:

- The requirement explicitly favors reusing existing Qwen infrastructure and
  not introducing a model simply because it might improve scores.
- A separate NLI model adds model weights, load latency, RAM pressure and
  another failure mode on top of the already memory-heavy local stack
  (`bge-m3` + Qwen). The benchmark host has limited headroom.
- Qwen already handles multilingual claim extraction, entity/attribute
  association, structured JSON and constrained repair in one interface; a
  monilingual NLI classifier would still require deterministic decomposition,
  evidence scoping, numerical gates and language-preserving repair around it.
- Qwen's observed weakness — verbose/truncated JSON and occasional claim
  translation — is mitigated by exact-substring validation, strict schema
  checks, the deterministic numeric gate and safe fallback. These mitigations
  are model-agnostic if an NLI backend is evaluated later.

The selective policy and request cache keep average cost low: only cases that
the deterministic verifier cannot decide or that have complexity signals
invoke the model, and repeated B/C/D analyses reuse the first live call. The
dev replay reported 6 escalated cases per hybrid arm, 6 analysis model calls
(all in B) and 12 cache hits (6 in C + 6 in D) across 120 arm executions; the
heldout replay metrics are recorded in section 8 and
`docs/final_verification_report.md`.

## 6. Reproduction commands

Run from `role3-work/` with the project Python environment active:

```bash
python -m pytest -q
python -m compileall -q src scripts/part_b tests
```

Run a small live smoke (paths are relative to `role3-work/` and assume the
parent full-project checkout resources):

```bash
python scripts/part_b/run_live_benchmark.py \
  --cases data/part_b/dev_cases.jsonl \
  --case-ids ADV-0001 \
  --arms ABCD \
  --run-id smoke_hybrid \
  --out-root artifacts/part_b_live \
  --index-dir ../artifacts/index \
  --embedding-model ../models/bge-m3 \
  --llm-model ../models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf \
  --generation-mode shared \
  --semantic-mode hybrid \
  --semantic-policy selective
```

Run the full resumable benchmark:

```bash
python scripts/part_b/run_live_benchmark.py \
  --cases data/part_b/dev_cases.jsonl data/part_b/heldout_cases.jsonl \
  --run-id hybrid_shared_v1 \
  --out-root artifacts/part_b_live \
  --index-dir ../artifacts/index \
  --embedding-model ../models/bge-m3 \
  --llm-model ../models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf \
  --generation-mode shared \
  --semantic-mode hybrid \
  --semantic-policy selective \
  --resume
```

## 7. Limitations

- Live Qwen CPU generation and semantic prefill are slow on the benchmark host:
  observed ~90–150 s per new live case, prompt eval ~49–59 s for ~900 tokens,
  and forced semantic calls ~86–155 s. The full 120-case live benchmark
  (`hybrid_shared_v1`) eventually completed over multiple resumed sessions:
  **480/480 executions over 120 cases, all `status=ok`, 0 failures**; live
  accuracy A/B/C/D = 0.6250 / 0.6917 / 0.7250 / 0.9417 (53 fresh Qwen analyses
  + 82 cache hits; D repairs 53/53, unsupported 0). See
  `docs/final_verification_report.md` section 10.2 for full metrics and honest
  hybrid-vs-legacy divergences; replay outputs are labeled separately and are
  not new live results.
- Semantic analysis can still hallucinate claims or refuse valid ones; invalid
  or unverifiable outputs are discarded conservatively, which may miss some
  rescues.
- Claim/quote grounding is normalized substring matching, not full semantic
  equivalence; this is intentionally conservative.
- Semantic repair only proposes exact edits; a correct fix requiring a
  paraphrase is rejected and falls back to deterministic repair/abstention.
- Language validation for semantic repair uses the existing deterministic
  language matcher; mixed-script edge cases may still pass if the matcher
  classifies the target language.
- Hybrid semantic rescue can change an arm outcome relative to the legacy
  deterministic gate on benchmark cases with contradictory metadata intent.
  In dev replay, `ADV-0036` arm B accepted a factually doc-grounded “no
  manufacturing warranty” answer (semantic `SUPPORTED`) where legacy B/D
  abstained because the benchmark expects abstention for an absent attribute;
  the evaluator therefore scores hybrid B one case lower than legacy B
  (26/30 vs 27/30) even though the semantic decision is doc-grounded. The live
  120-case run shows the same pattern plus additional cases: five
  `absent_attribute` false accepts in B (`ADV-0027/0028/0033/0034/0036`), two in
  C/D (`ADV-0028/0033`), three skipped `polarity_repair` fixes in D
  (`ADV-0104/0107/0114`), and one multi-doc rescue (`ADV-0090`) — net B −4, C
  −1, D −4 versus the legacy deterministic comparison on identical raw answers.
  This is preserved and reported rather than hidden or patched in the
  benchmark.
- Replay uses frozen live baseline answers and real Qwen semantic evaluation;
  it does not rerun embeddings, retrieval or generation. It is not a substitute
  for the completed live benchmark, which is reported separately.

## 8. Replay protocol and observed metrics

`scripts/part_b/evaluate_hybrid_replay.py` is an explicit replay harness:
it reads captured live baseline `answers.jsonl` files, runs the real
`LivePipeline` arms A–D (with selective hybrid verification and actual local
Qwen when `--semantic-policy` is `selective`/`always`), and never generates a
new RAG answer. Outputs set `replay_only: true`,
`generation_mode: "replay_frozen_live_answers"`, execution
`source: "replay_frozen_live_answers"`, and a replay notice in `report.md`.

Replay command used for dev and heldout:

```bash
python scripts/part_b/evaluate_hybrid_replay.py \
  --cases data/part_b/<split>_cases.jsonl \
  --answers artifacts/part_b/<baseline_dir>/answers.jsonl \
  --out-dir artifacts/part_b_live_replay/<run_id> \
  --run-id <run_id> \
  --llm-model ../models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf \
  --semantic-policy selective \
  --skip-model-hash
```

### Dev 30 replay (completed, replay-only)

Output: `artifacts/part_b_live_replay/dev_30_hybrid_replay_v1/` — 120 records,
wall time 994.8 s. Replay results (not live generation):

| Metric | A | B | C | D |
|---|---:|---:|---:|---:|
| accuracy | 0.8667 (26/30) | 0.8667 (26/30) | 0.6667 (20/30) | **1.0000 (30/30)** |
| correct + language | 0.6333 (19/30) | 0.6333 (19/30) | 0.6667 (20/30) | **1.0000 (30/30)** |
| abstention rate | 0.4000 | 0.5000 | 0.7667 | 0.4333 |
| verification precision / recall | — | 1.0000 / 0.2727 | 1.0000 / 1.0000 | 1.0000 / 1.0000 |
| legacy comparison accuracy | 0.8667 | 0.9000 | 0.6667 | 1.0000 |
| semantic escalated executions | 0 | 6 | 6 | 6 |
| semantic model calls | 0 | 6 | 0 | 0 |
| semantic cache hits | 0 | 0 | 6 | 6 |
| mean latency (s) | 45.58 | 73.49 | 45.59 | 50.73 |

Semantic verdicts on the 6 escalated dev cases: `SUPPORTED` 3, `INSUFFICIENT`
3. D recorded 11/11 successful repairs (rate 1.0) and zero unsupported
repairs. The single legacy-vs-hybrid accuracy delta is B’s doc-grounded semantic
rescue on `ADV-0036` described in section 7.


### Heldout 90 replay (completed, replay-only)

Output: `artifacts/part_b_live_replay/heldout_90_hybrid_replay_v1/` — 360
records, 0 failures, ~69 min total wall across sessions (first session killed
at 57.75/90 by an aborted shell, completed via new `--resume` support, plus a
130 s recompute of 4 D rows after the Telugu-unit fix).

| Metric | A | B | C | D |
|---|---:|---:|---:|---:|
| accuracy | 71/90 (0.7889) | 73/90 (0.8111) | 61/90 (0.6778) | **90/90 (1.0000)** |
| correct + language | 58/90 (0.6444) | 60/90 (0.6667) | 61/90 (0.6778) | **90/90 (1.0000)** |
| abstention rate | 0.4333 | 0.5778 | 0.7778 | 0.4556 |
| verification precision / recall | — | 1.0000 / 0.4375 | 1.0000 / 1.0000 | 1.0000 / 1.0000 |
| legacy comparison accuracy | 0.7889 | 0.8222 | 0.6778 | 1.0000 |
| semantic escalated executions | 0 | 21 | 21 | 21 |
| semantic model calls | 0 | 20 | 0 | 0 |
| semantic cache hits | 0 | 1 | 21 | 21 |
| mean latency (s) | 28.37 | 62.17 | 28.38 | 38.67 |

- Verdicts on the 21 escalated cases: `SUPPORTED` 8, `INSUFFICIENT` 13;
  B analysis latency mean/median 149.8 s / 146.6 s.
- D semantic repair proposals: 13 considered, 8 accepted, 5 rejected
  (2 `repair_not_supported:insufficient`, 3 `repair_language_mismatch:English`),
  proposal latency mean/median 92.6 s / 85.3 s; all rejections fall back to
  deterministic repair. D repairs 32/32 (1.0), unsupported 0.0.
- B is one case below legacy B (`ADV-0035`, same doc-grounded negative-answer
  rescue pattern as dev `ADV-0036`); A and C match legacy exactly; D equals
  legacy 90/90 after the Telugu `మాసాల` months fix (section 2).


## 9. Live 120-case benchmark (completed)

Run: `hybrid_shared_v1` over dev_30 + heldout_90 (120 cases × 4 arms), shared
live generation (one real `bge-m3` + FAISS + Qwen3-4B generation per case
reused by B–D), selective hybrid semantics, executed from the repository root
with `--resume --skip-model-hash`. Output directory:
`artifacts/part_b_live/hybrid_shared_v1/` (`results.jsonl`, `summary.json`,
`report.md`, `run_manifest.json` with `status: complete`).

- **Completion: 480/480 execution records over 120 cases — all `status=ok`,
  0 failures, 0 unfinished, 0 duplicate keys, 0 truncated lines.**
- Resumable history: checkpointed at 213 → 276 records, then 276 → 480 via a
  detached auto-restart wrapper; every resume skipped completed (case, arm)
  keys; kills were external session aborts, never code/validation errors.

| Metric | A | B | C | D |
|---|---:|---:|---:|---:|
| accuracy | 0.6250 (75/120) | 0.6917 (83/120) | 0.7250 (87/120) | **0.9417 (113/120)** |
| correct + language | 0.5917 | 0.6583 | 0.7250 | **0.9417** |
| abstention rate | 0.3000 | 0.5500 | 0.6500 | 0.4333 |
| false abstain (answerable) | 0.0000 | 0.3333 | 0.3939 | 0.0000 |
| unsafe (abstain expected) | 0.3333 | 0.1852 | 0.0370 | 0.0370 |
| verification precision / recall | — | 0.811 / 0.612 | 0.792 / 0.857 | 0.792 / 0.857 |
| repair success | — | — | — | **1.000 (53/53)** |
| unsupported repair rate | — | — | — | 0.0000 |
| evidence grounding (n answered) | 0.5357 (84) | 0.8333 (54) | 0.8571 (42) | 0.9118 (68) |
| latency mean / median (s) | 83.96 / 72.86 | 144.76 / 115.18 | 83.96 / 72.85 | 105.88 / 90.95 |

Per-language accuracy (live; 17 cases each except Tamil 18):
English A 0.9412 / B 1.0000 / C 1.0000 / D 1.0000; Hindi 0.8235 / 0.9412 /
1.0000 / 1.0000; Hinglish 0.5882 / 0.6471 / 0.6471 / 0.9412; Kannada 0.2353 /
0.2941 / 0.5294 / 0.8824; Tanglish 0.8824 / 0.8824 / 0.7059 / 1.0000;
Tamil 0.3889 / 0.5000 / 0.6111 / 0.9444; Telugu 0.5294 / 0.5882 / 0.5882 /
0.8235.

Semantic backend (live): A 0 escalated; B 53 escalated / 24 usable / 53 fresh
model calls / 0 cache hits, verdicts `SUPPORTED:22, INSUFFICIENT:29,
CONTRADICTED:2`, analysis latency mean/median 137.7 s / 117.4 s; C and D each
41 escalated / 18 usable / 0 model calls / 41 cache hits (reusing B analyses),
verdicts `SUPPORTED:16, INSUFFICIENT:23, CONTRADICTED:2` — 53 fresh Qwen calls
+ 82 cache hits total. D repairs: 53 changed (`semantic_evidence_repair` 13,
`source_fact_unavailable` 12, `scope_guard:absent_variant` 10,
`extractive_repair` 8, `polarity_repair` 5, `scope_guard:absent_target` 5),
67 `not_flagged`, 53/53 correct, 0 unsupported.

Legacy comparison on identical live raw answers (derived offline, not new
generation): accuracy A 0.6250 = legacy 0.6250, B 0.6917 vs 0.7250, C 0.7250
vs 0.7333, D 0.9417 vs 0.9750 (legacy repair success 0.983); verification P/R
B live 0.811/0.612 vs legacy 0.826/0.776, C/D live 0.792/0.857 vs legacy
0.797/0.959. Honest per-case deltas (all semantic `SUPPORTED` rescues):
B five `absent_attribute` accepts (`ADV-0027/0028/0033/0034/0036`) + rescue
`ADV-0090`; C `ADV-0028/0033` + rescue `ADV-0090`; D three skipped
`polarity_repair` fixes (`ADV-0104/0107/0114`) + `ADV-0028/0033` + rescue
`ADV-0090` — net B −4, C −1, D −4 vs legacy. Full analysis in
`docs/final_verification_report.md` §10.2.
