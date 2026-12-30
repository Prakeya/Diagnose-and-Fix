# Hybrid Replay Report (frozen live baseline answers)


> **Replay notice:** This is an offline replay of arms A-D on frozen live baseline answers. No new RAG generation was performed. Semantic calls, when enabled, use the actual local Qwen engine. Do not report these rows as new live generations.

- Run: `heldout_90_hybrid_replay_v1`
- Status: `complete`
- Generation mode: `replay_frozen_live_answers`
- Attempted / expected: 360/360
- Completed OK: 360; failed: 0; unfinished: 0
- Semantic version: `part_b_v4_hybrid_semantic`; verifier version: `part_b_v3`
- Cases: `data/part_b/heldout_cases.jsonl` (90 cases, SHA-256 `97ce4229bb4c576b5f0a68e168563ae9141b8e6ac74062c4598cc5cc5212ff2c`)

## Live Arm Results

Metrics use completed-OK executions as denominators unless stated. Verification precision/recall use raw-answer unacceptability (incorrect fact or language mismatch) as ground truth; they are proxy labels, not gold verifier annotations.

| arm | ok/total | accuracy | correct+language | abstention | false abstain (answerable) | unsafe (abstain expected) | verification P/R | repair success | unsupported repair | latency mean/median s |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|
| A | 90/90 | 0.7889 | 0.6444 | 0.4333 | 0.0204 | 0.0732 | N/A/N/A | N/A | N/A | 28.37 / 24.64 |
| B | 90/90 | 0.8111 | 0.6667 | 0.5778 | 0.2449 | 0.0244 | 1.000/0.438 | N/A | N/A | 62.17 / 26.10 |
| C | 90/90 | 0.6778 | 0.6778 | 0.7778 | 0.5918 | 0.0000 | 1.000/1.000 | N/A | N/A | 28.38 / 24.65 |
| D | 90/90 | 1.0000 | 1.0000 | 0.4556 | 0.0000 | 0.0000 | 1.000/1.000 | 1.000 | 0.000 | 38.67 / 26.38 |

## Per Language Accuracy (live)

| arm | language | ok | accuracy | correct+language | abstention |
|---|---|---:|---:|---:|---:|
| A | English | 11 | 1.0000 | 1.0000 | 0.3636 |
| A | Hindi | 12 | 0.9167 | 0.9167 | 0.4167 |
| A | Hinglish | 15 | 0.7333 | 0.6667 | 0.4000 |
| A | Kannada | 14 | 1.0000 | 0.5714 | 0.5714 |
| A | Romanized Tamil (Tanglish) | 13 | 0.6154 | 0.3846 | 0.4615 |
| A | Tamil | 12 | 0.6667 | 0.5000 | 0.4167 |
| A | Telugu | 13 | 0.6154 | 0.5385 | 0.3846 |
| B | English | 11 | 1.0000 | 1.0000 | 0.3636 |
| B | Hindi | 12 | 1.0000 | 1.0000 | 0.5000 |
| B | Hinglish | 15 | 0.7333 | 0.6667 | 0.6667 |
| B | Kannada | 14 | 1.0000 | 0.5714 | 0.5714 |
| B | Romanized Tamil (Tanglish) | 13 | 0.6154 | 0.3846 | 0.4615 |
| B | Tamil | 12 | 0.6667 | 0.5000 | 0.6667 |
| B | Telugu | 13 | 0.6923 | 0.6154 | 0.7692 |
| C | English | 11 | 1.0000 | 1.0000 | 0.3636 |
| C | Hindi | 12 | 1.0000 | 1.0000 | 0.5000 |
| C | Hinglish | 15 | 0.6667 | 0.6667 | 0.7333 |
| C | Kannada | 14 | 0.5714 | 0.5714 | 1.0000 |
| C | Romanized Tamil (Tanglish) | 13 | 0.3846 | 0.3846 | 1.0000 |
| C | Tamil | 12 | 0.5833 | 0.5833 | 0.9167 |
| C | Telugu | 13 | 0.6154 | 0.6154 | 0.8462 |
| D | English | 11 | 1.0000 | 1.0000 | 0.3636 |
| D | Hindi | 12 | 1.0000 | 1.0000 | 0.5000 |
| D | Hinglish | 15 | 1.0000 | 1.0000 | 0.4000 |
| D | Kannada | 14 | 1.0000 | 1.0000 | 0.5714 |
| D | Romanized Tamil (Tanglish) | 13 | 1.0000 | 1.0000 | 0.3846 |
| D | Tamil | 12 | 1.0000 | 1.0000 | 0.5000 |
| D | Telugu | 13 | 1.0000 | 1.0000 | 0.4615 |

## Subsets (live)

| arm | multi-doc accuracy (n) | multi-entity accuracy (n) | evidence grounding (n answered) |
|---|---:|---:|---:|
| A | 1.0000 (13) | 1.0000 (13) | 0.6471 (51) |
| B | 1.0000 (13) | 1.0000 (13) | 0.8684 (38) |
| C | 0.6154 (13) | 0.6154 (13) | 1.0000 (20) |
| D | 1.0000 (13) | 1.0000 (13) | 1.0000 (49) |

## Old Deterministic Comparison (derived on identical live raw answers)

| arm | live accuracy | legacy accuracy | live verification P/R | legacy verification P/R | live repair success | legacy repair success | live latency mean | legacy latency mean |
|---|---:|---:|---|---|---:|---:|---:|---:|
| A | 0.7889 | 0.7889 | N/A/N/A | N/A/0.000 | N/A | N/A | 28.37 | 28.38 |
| B | 0.8111 | 0.8222 | 1.000/0.438 | 1.000/0.594 | N/A | N/A | 62.17 | 28.38 |
| C | 0.6778 | 0.6778 | 1.000/1.000 | 1.000/1.000 | N/A | N/A | 28.38 | 28.38 |
| D | 1.0000 | 1.0000 | 1.000/1.000 | 1.000/1.000 | 1.000 | 1.000 | 38.67 | 28.38 |

## Semantic Backend Usage

- A: escalated 0, usable 0, model calls 0, cache hits 0, verdicts {}; B: escalated 21, usable 8, model calls 20, cache hits 1, verdicts {'SUPPORTED': 8, 'INSUFFICIENT': 13}; C: escalated 21, usable 8, model calls 0, cache hits 21, verdicts {'SUPPORTED': 8, 'INSUFFICIENT': 13}; D: escalated 21, usable 8, model calls 0, cache hits 21, verdicts {'SUPPORTED': 8, 'INSUFFICIENT': 13}
- Semantic calls are selectively escalated when deterministic support is inconclusive/complex (or per configured policy); skipped calls are recorded as `not_escalated`.

## Failures and Unfinished

- Failed keys: `[]`
- Unfinished keys: `[]` (total 0)

## Reproducibility

- Model/config/index metadata and file hashes are in `run_manifest.json`.
- Per-execution raw outputs, retrieved documents, citations, extracted claims, claim verification, semantic analysis, repair decisions, final verification, latency and errors are in `results.jsonl`.
- Legacy comparison uses the deterministic verifier/repair implementation on the same captured live raw answers and is not presented as a separate live run.
