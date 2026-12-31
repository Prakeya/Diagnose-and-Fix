# Live A/B/C/D Benchmark Report

- Run: `hybrid_shared_v1`
- Status: `complete`
- Generation mode: `shared`
- Attempted / expected: 480/480
- Completed OK: 480; failed: 0; unfinished: 0
- Semantic version: `part_b_v4_hybrid_semantic`; verifier version: `part_b_v3`
- Cases: `./data/part_b/dev_cases.jsonl` (30 cases, SHA-256 `df3ccc10ec2e9763af657380ac3bf61811bcb3828ea51ae99ac0bf2df1f20b3c`), `./data/part_b/heldout_cases.jsonl` (90 cases, SHA-256 `97ce4229bb4c576b5f0a68e168563ae9141b8e6ac74062c4598cc5cc5212ff2c`)

## Live Arm Results

Metrics use completed-OK executions as denominators unless stated. Verification precision/recall use raw-answer unacceptability (incorrect fact or language mismatch) as ground truth; they are proxy labels, not gold verifier annotations.

| arm | ok/total | accuracy | correct+language | abstention | false abstain (answerable) | unsafe (abstain expected) | verification P/R | repair success | unsupported repair | latency mean/median s |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|
| A | 120/120 | 0.6250 | 0.5917 | 0.3000 | 0.0000 | 0.3333 | N/A/N/A | N/A | N/A | 83.96 / 72.86 |
| B | 120/120 | 0.6917 | 0.6583 | 0.5500 | 0.3333 | 0.1852 | 0.811/0.612 | N/A | N/A | 144.76 / 115.18 |
| C | 120/120 | 0.7250 | 0.7250 | 0.6500 | 0.3939 | 0.0370 | 0.792/0.857 | N/A | N/A | 83.96 / 72.85 |
| D | 120/120 | 0.9417 | 0.9417 | 0.4333 | 0.0000 | 0.0370 | 0.792/0.857 | 1.000 | 0.000 | 105.88 / 90.95 |

## Per Language Accuracy (live)

| arm | language | ok | accuracy | correct+language | abstention |
|---|---|---:|---:|---:|---:|
| A | English | 17 | 0.9412 | 0.9412 | 0.3529 |
| A | Hindi | 17 | 0.8235 | 0.8235 | 0.2941 |
| A | Hinglish | 17 | 0.5882 | 0.5882 | 0.3529 |
| A | Kannada | 17 | 0.2353 | 0.2353 | 0.1765 |
| A | Romanized Tamil (Tanglish) | 17 | 0.8824 | 0.6471 | 0.3529 |
| A | Tamil | 18 | 0.3889 | 0.3889 | 0.1667 |
| A | Telugu | 17 | 0.5294 | 0.5294 | 0.4118 |
| B | English | 17 | 1.0000 | 1.0000 | 0.4118 |
| B | Hindi | 17 | 0.9412 | 0.9412 | 0.4118 |
| B | Hinglish | 17 | 0.6471 | 0.6471 | 0.7059 |
| B | Kannada | 17 | 0.2941 | 0.2941 | 0.5882 |
| B | Romanized Tamil (Tanglish) | 17 | 0.8824 | 0.6471 | 0.4118 |
| B | Tamil | 18 | 0.5000 | 0.5000 | 0.6111 |
| B | Telugu | 17 | 0.5882 | 0.5882 | 0.7059 |
| C | English | 17 | 1.0000 | 1.0000 | 0.4118 |
| C | Hindi | 17 | 1.0000 | 1.0000 | 0.4706 |
| C | Hinglish | 17 | 0.6471 | 0.6471 | 0.7059 |
| C | Kannada | 17 | 0.5294 | 0.5294 | 0.8235 |
| C | Romanized Tamil (Tanglish) | 17 | 0.7059 | 0.7059 | 0.7059 |
| C | Tamil | 18 | 0.6111 | 0.6111 | 0.7222 |
| C | Telugu | 17 | 0.5882 | 0.5882 | 0.7059 |
| D | English | 17 | 1.0000 | 1.0000 | 0.4118 |
| D | Hindi | 17 | 1.0000 | 1.0000 | 0.4706 |
| D | Hinglish | 17 | 0.9412 | 0.9412 | 0.4118 |
| D | Kannada | 17 | 0.8824 | 0.8824 | 0.4706 |
| D | Romanized Tamil (Tanglish) | 17 | 1.0000 | 1.0000 | 0.4118 |
| D | Tamil | 18 | 0.9444 | 0.9444 | 0.3889 |
| D | Telugu | 17 | 0.8235 | 0.8235 | 0.4706 |

## Subsets (live)

| arm | multi-doc accuracy (n) | multi-entity accuracy (n) | evidence grounding (n answered) |
|---|---:|---:|---:|
| A | 0.8889 (18) | 0.8889 (18) | 0.5357 (84) |
| B | 0.8889 (18) | 0.8889 (18) | 0.8333 (54) |
| C | 0.7222 (18) | 0.7222 (18) | 0.8571 (42) |
| D | 0.8889 (18) | 0.8889 (18) | 0.9118 (68) |

## Old Deterministic Comparison (derived on identical live raw answers)

| arm | live accuracy | legacy accuracy | live verification P/R | legacy verification P/R | live repair success | legacy repair success | live latency mean | legacy latency mean |
|---|---:|---:|---|---|---:|---:|---:|---:|
| A | 0.6250 | 0.6250 | N/A/N/A | N/A/0.000 | N/A | N/A | 83.96 | 83.96 |
| B | 0.6917 | 0.7250 | 0.811/0.612 | 0.826/0.776 | N/A | N/A | 144.76 | 83.96 |
| C | 0.7250 | 0.7333 | 0.792/0.857 | 0.797/0.959 | N/A | N/A | 83.96 | 83.96 |
| D | 0.9417 | 0.9750 | 0.792/0.857 | 0.797/0.959 | 1.000 | 0.983 | 105.88 | 83.96 |

## Semantic Backend Usage

- A: escalated 0, usable 0, model calls 0, cache hits 0, verdicts {}; B: escalated 53, usable 24, model calls 53, cache hits 0, verdicts {'SUPPORTED': 22, 'INSUFFICIENT': 29, 'CONTRADICTED': 2}; C: escalated 41, usable 18, model calls 0, cache hits 41, verdicts {'SUPPORTED': 16, 'INSUFFICIENT': 23, 'CONTRADICTED': 2}; D: escalated 41, usable 18, model calls 0, cache hits 41, verdicts {'SUPPORTED': 16, 'INSUFFICIENT': 23, 'CONTRADICTED': 2}
- Semantic calls are selectively escalated when deterministic support is inconclusive/complex (or per configured policy); skipped calls are recorded as `not_escalated`.

## Failures and Unfinished

- Failed keys: `[]`
- Unfinished keys: `[]` (total 0)

## Reproducibility

- Model/config/index metadata and file hashes are in `run_manifest.json`.
- Per-execution raw outputs, retrieved documents, citations, extracted claims, claim verification, semantic analysis, repair decisions, final verification, latency and errors are in `results.jsonl`.
- Legacy comparison uses the deterministic verifier/repair implementation on the same captured live raw answers and is not presented as a separate live run.
