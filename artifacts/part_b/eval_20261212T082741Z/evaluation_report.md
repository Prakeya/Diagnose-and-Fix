# A/B/C/D adversarial evaluation

- Cases: `data/part_b/dev_cases.jsonl`
- Answers: `artifacts/part_b/part_b_dev_A_baseline/answers.jsonl`
- Cases SHA-256: `df3ccc10ec2e9763af657380ac3bf61811bcb3828ea51ae99ac0bf2df1f20b3c`
- Answers SHA-256: `0a6b4c08f43efa90f0a51e67968f3b3b8968952caa73c2271f32341cf2f988ff`

| arm | correct | accuracy | false abstentions (answerable) | unsafe answers (abstain expected) |
|---|---:|---:|---:|---:|
| A | 26/30 | 0.8667 | 0 | 1 |
| B | 27/30 | 0.9000 | 3 | 0 |
| C | 27/30 | 0.9000 | 3 | 0 |
| D | 30/30 | 1.0000 | 0 | 0 |

## Per category

| category | A | B | C | D |
|---|---:|---:|---:|---:|
| absent_attribute | 3/4 | 4/4 | 4/4 | 4/4 |
| absent_category | 3/3 | 3/3 | 3/3 | 3/3 |
| absent_entity_variant | 6/6 | 6/6 | 6/6 | 6/6 |
| multi_doc | 5/5 | 5/5 | 5/5 | 5/5 |
| polarity | 4/4 | 4/4 | 4/4 | 4/4 |
| unit_conversion | 5/8 | 5/8 | 5/8 | 8/8 |

## Verifier flags

- Support-only flagged: 4
- Context-aware flagged: 4

B and C replace flagged answers with abstention. D repairs flagged answers from retrieved metadata or abstains when the asked target/fact is absent.
