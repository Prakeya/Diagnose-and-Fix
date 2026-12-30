# Hybrid Replay Report (frozen live baseline answers)


> **Replay notice:** This is an offline replay of arms A-D on frozen live baseline answers. No new RAG generation was performed. Semantic calls, when enabled, use the actual local Qwen engine. Do not report these rows as new live generations.

- Run: `dev_30_hybrid_replay_v1`
- Status: `complete`
- Generation mode: `replay_frozen_live_answers`
- Attempted / expected: 120/120
- Completed OK: 120; failed: 0; unfinished: 0
- Semantic version: `part_b_v4_hybrid_semantic`; verifier version: `part_b_v3`
- Cases: `data/part_b/dev_cases.jsonl` (30 cases, SHA-256 `df3ccc10ec2e9763af657380ac3bf61811bcb3828ea51ae99ac0bf2df1f20b3c`)

## Live Arm Results

Metrics use completed-OK executions as denominators unless stated. Verification precision/recall use raw-answer unacceptability (incorrect fact or language mismatch) as ground truth; they are proxy labels, not gold verifier annotations.

| arm | ok/total | accuracy | correct+language | abstention | false abstain (answerable) | unsafe (abstain expected) | verification P/R | repair success | unsupported repair | latency mean/median s |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|
| A | 30/30 | 0.8667 | 0.6333 | 0.4000 | 0.0000 | 0.0769 | N/A/N/A | N/A | N/A | 45.58 / 38.32 |
| B | 30/30 | 0.8667 | 0.6333 | 0.5000 | 0.1765 | 0.0769 | 1.000/0.273 | N/A | N/A | 73.49 / 52.97 |
| C | 30/30 | 0.6667 | 0.6667 | 0.7667 | 0.5882 | 0.0000 | 1.000/1.000 | N/A | N/A | 45.59 / 38.33 |
| D | 30/30 | 1.0000 | 1.0000 | 0.4333 | 0.0000 | 0.0000 | 1.000/1.000 | 1.000 | 0.000 | 50.73 / 42.10 |

## Per Language Accuracy (live)

| arm | language | ok | accuracy | correct+language | abstention |
|---|---|---:|---:|---:|---:|
| A | English | 6 | 1.0000 | 1.0000 | 0.5000 |
| A | Hindi | 5 | 1.0000 | 1.0000 | 0.4000 |
| A | Hinglish | 2 | 0.5000 | 0.5000 | 0.5000 |
| A | Kannada | 3 | 1.0000 | 0.0000 | 0.0000 |
| A | Romanized Tamil (Tanglish) | 4 | 0.7500 | 0.2500 | 0.2500 |
| A | Tamil | 6 | 0.6667 | 0.5000 | 0.3333 |
| A | Telugu | 4 | 1.0000 | 0.7500 | 0.7500 |
| B | English | 6 | 1.0000 | 1.0000 | 0.5000 |
| B | Hindi | 5 | 1.0000 | 1.0000 | 0.4000 |
| B | Hinglish | 2 | 0.5000 | 0.5000 | 1.0000 |
| B | Kannada | 3 | 1.0000 | 0.0000 | 0.0000 |
| B | Romanized Tamil (Tanglish) | 4 | 0.7500 | 0.2500 | 0.2500 |
| B | Tamil | 6 | 0.6667 | 0.5000 | 0.6667 |
| B | Telugu | 4 | 1.0000 | 0.7500 | 0.7500 |
| C | English | 6 | 1.0000 | 1.0000 | 0.5000 |
| C | Hindi | 5 | 1.0000 | 1.0000 | 0.4000 |
| C | Hinglish | 2 | 0.5000 | 0.5000 | 1.0000 |
| C | Kannada | 3 | 0.0000 | 0.0000 | 1.0000 |
| C | Romanized Tamil (Tanglish) | 4 | 0.5000 | 0.5000 | 1.0000 |
| C | Tamil | 6 | 0.5000 | 0.5000 | 0.8333 |
| C | Telugu | 4 | 0.7500 | 0.7500 | 1.0000 |
| D | English | 6 | 1.0000 | 1.0000 | 0.5000 |
| D | Hindi | 5 | 1.0000 | 1.0000 | 0.4000 |
| D | Hinglish | 2 | 1.0000 | 1.0000 | 0.5000 |
| D | Kannada | 3 | 1.0000 | 1.0000 | 0.0000 |
| D | Romanized Tamil (Tanglish) | 4 | 1.0000 | 1.0000 | 0.5000 |
| D | Tamil | 6 | 1.0000 | 1.0000 | 0.3333 |
| D | Telugu | 4 | 1.0000 | 1.0000 | 0.7500 |

## Subsets (live)

| arm | multi-doc accuracy (n) | multi-entity accuracy (n) | evidence grounding (n answered) |
|---|---:|---:|---:|
| A | 1.0000 (5) | 1.0000 (5) | 0.7778 (18) |
| B | 1.0000 (5) | 1.0000 (5) | 0.9333 (15) |
| C | 0.6000 (5) | 0.6000 (5) | 1.0000 (7) |
| D | 1.0000 (5) | 1.0000 (5) | 1.0000 (17) |

## Old Deterministic Comparison (derived on identical live raw answers)

| arm | live accuracy | legacy accuracy | live verification P/R | legacy verification P/R | live repair success | legacy repair success | live latency mean | legacy latency mean |
|---|---:|---:|---|---|---:|---:|---:|---:|
| A | 0.8667 | 0.8667 | N/A/N/A | N/A/0.000 | N/A | N/A | 45.58 | 45.59 |
| B | 0.8667 | 0.9000 | 1.000/0.273 | 1.000/0.364 | N/A | N/A | 73.49 | 45.59 |
| C | 0.6667 | 0.6667 | 1.000/1.000 | 1.000/1.000 | N/A | N/A | 45.59 | 45.59 |
| D | 1.0000 | 1.0000 | 1.000/1.000 | 1.000/1.000 | 1.000 | 1.000 | 50.73 | 45.59 |

## Semantic Backend Usage

- A: escalated 0, usable 0, model calls 0, cache hits 0, verdicts {}; B: escalated 6, usable 3, model calls 6, cache hits 0, verdicts {'SUPPORTED': 3, 'INSUFFICIENT': 3}; C: escalated 6, usable 3, model calls 0, cache hits 6, verdicts {'SUPPORTED': 3, 'INSUFFICIENT': 3}; D: escalated 6, usable 3, model calls 0, cache hits 6, verdicts {'SUPPORTED': 3, 'INSUFFICIENT': 3}
- Semantic calls are selectively escalated when deterministic support is inconclusive/complex (or per configured policy); skipped calls are recorded as `not_escalated`.

## Failures and Unfinished

- Failed keys: `[]`
- Unfinished keys: `[]` (total 0)

## Reproducibility

- Model/config/index metadata and file hashes are in `run_manifest.json`.
- Per-execution raw outputs, retrieved documents, citations, extracted claims, claim verification, semantic analysis, repair decisions, final verification, latency and errors are in `results.jsonl`.
- Legacy comparison uses the deterministic verifier/repair implementation on the same captured live raw answers and is not presented as a separate live run.
