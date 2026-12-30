# A/B/C/D adversarial evaluation

- Cases: `data/part_b/heldout_cases.jsonl`
- Answers: `artifacts/part_b/part_b_heldout_A_baseline/answers.jsonl`
- Cases SHA-256: `97ce4229bb4c576b5f0a68e168563ae9141b8e6ac74062c4598cc5cc5212ff2c`
- Answers SHA-256: `c5a300476f4ff2f5f3543b8a834eeddfdda9cb4ee534854f0d18df690d60f5a4`

| arm | correct | accuracy | entity-scoped correct | correct + language | language mismatches (answerable) | false abstentions (answerable) | unsafe answers (abstain expected) |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 71/90 | 0.7889 | 71/90 | 58/90 | 17 | 1 | 3 |
| B | 74/90 | 0.8222 | 74/90 | 61/90 | 13 | 16 | 0 |
| C | 61/90 | 0.6778 | 61/90 | 61/90 | 0 | 29 | 0 |
| D | 90/90 | 1.0000 | 90/90 | 90/90 | 0 | 0 | 0 |

## Per category

| category | A | B | C | D |
|---|---:|---:|---:|---:|
| absent_attribute | 11/14 | 14/14 | 14/14 | 14/14 |
| absent_category | 9/9 | 9/9 | 9/9 | 9/9 |
| absent_entity_variant | 18/18 | 18/18 | 18/18 | 18/18 |
| multi_doc | 13/13 | 13/13 | 8/13 | 13/13 |
| polarity | 12/14 | 12/14 | 7/14 | 14/14 |
| unit_conversion | 8/22 | 8/22 | 5/22 | 22/22 |

## Verifier flags

- Support-only flagged: 19
- Context-aware flagged: 32
- Context-aware actions: {'accept': 58, 'flag_support': 19, 'flag_language': 13}
- Raw language mismatches on answerable: 17
- Arm D language mismatches on answerable: 0
- Context-aware language-only flags on legacy-gold-correct: 13
- Context-aware non-language false flags on legacy-gold-correct: 0

Legacy `correct` checks numeric values/polarity/abstention only. `entity_scoped_correct` additionally requires multi-entity claims to bind to the expected entity; `correct_with_language` requires legacy correctness plus language match/neutral for answerable cases. B and C replace flagged answers with abstention; D repairs flagged answers from retrieved metadata or abstains when the asked target/fact is absent. Language-only flags on legacy-gold-correct raw answers indicate a correct value in the wrong language, not a factual false flag.
