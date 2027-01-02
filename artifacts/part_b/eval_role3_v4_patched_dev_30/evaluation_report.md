# A/B/C/D adversarial evaluation

- Cases: `data/part_b/dev_cases.jsonl`
- Answers: `artifacts\part_b\part_b_dev_A_baseline\answers.jsonl`
- Cases SHA-256: `85d69b2dda6f8e51b4cf9f77e458e184f93b1b98806bb3a97790215c79706fbb`
- Answers SHA-256: `38d4be6be676417ec371fc7cd973a6a05126ba5ee34d165b17554fc3feca0ed8`

| arm | correct | accuracy | entity-scoped correct | correct + language | language mismatches (answerable) | false abstentions (answerable) | unsafe answers (abstain expected) |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 26/30 | 0.8667 | 26/30 | 19/30 | 7 | 0 | 1 |
| B | 27/30 | 0.9000 | 27/30 | 20/30 | 7 | 3 | 0 |
| C | 20/30 | 0.6667 | 20/30 | 20/30 | 0 | 10 | 0 |
| D | 30/30 | 1.0000 | 30/30 | 30/30 | 0 | 0 | 0 |

## Per category

| category | A | B | C | D |
|---|---:|---:|---:|---:|
| absent_attribute | 3/4 | 4/4 | 4/4 | 4/4 |
| absent_category | 3/3 | 3/3 | 3/3 | 3/3 |
| absent_entity_variant | 6/6 | 6/6 | 6/6 | 6/6 |
| multi_doc | 5/5 | 5/5 | 3/5 | 5/5 |
| polarity | 4/4 | 4/4 | 1/4 | 4/4 |
| unit_conversion | 5/8 | 5/8 | 3/8 | 8/8 |

## Verifier flags

- Support-only flagged: 4
- Context-aware flagged: 11
- Context-aware actions: {'accept': 19, 'flag_support': 4, 'flag_language': 7}
- Raw language mismatches on answerable: 7
- Arm D language mismatches on answerable: 0
- Context-aware language-only flags on legacy-gold-correct: 7
- Context-aware non-language false flags on legacy-gold-correct: 0

Legacy `correct` checks numeric values/polarity/abstention only. `entity_scoped_correct` additionally requires multi-entity claims to bind to the expected entity; `correct_with_language` requires legacy correctness plus language match/neutral for answerable cases. B and C replace flagged answers with abstention; D repairs flagged answers from retrieved metadata or abstains when the asked target/fact is absent. Language-only flags on legacy-gold-correct raw answers indicate a correct value in the wrong language, not a factual false flag.
