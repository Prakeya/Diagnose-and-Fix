# A/B/C/D adversarial evaluation

- Cases: `/tmp/opencode/heldout_partial_cases.jsonl`
- Answers: `artifacts/part_b/part_b_heldout_A_baseline/answers.jsonl`
- Cases SHA-256: `fdc5b1eba00db09c48f1024b37e6501eef1bb19bb53faa68bb033d12cadfc1d8`
- Answers SHA-256: `ac46e8ed606b4a4cb8e1531e2a4b59f7a6d2e6035a168537a3f7b08985de5e2c`

| arm | correct | accuracy | false abstentions (answerable) | unsafe answers (abstain expected) |
|---|---:|---:|---:|---:|
| A | 38/42 | 0.9048 | 0 | 3 |
| B | 41/42 | 0.9762 | 1 | 0 |
| C | 41/42 | 0.9762 | 1 | 0 |
| D | 42/42 | 1.0000 | 0 | 0 |

## Per category

| category | A | B | C | D |
|---|---:|---:|---:|---:|
| absent_attribute | 11/14 | 14/14 | 14/14 | 14/14 |
| absent_category | 9/9 | 9/9 | 9/9 | 9/9 |
| absent_entity_variant | 18/18 | 18/18 | 18/18 | 18/18 |
| unit_conversion | 0/1 | 0/1 | 0/1 | 1/1 |

## Verifier flags

- Support-only flagged: 5
- Context-aware flagged: 5

B and C replace flagged answers with abstention. D repairs flagged answers from retrieved metadata or abstains when the asked target/fact is absent.
