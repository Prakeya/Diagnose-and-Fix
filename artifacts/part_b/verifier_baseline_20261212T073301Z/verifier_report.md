# Verifier evaluation on frozen baseline outputs

- Verifier version: `part_b_v1`
- Input: `/home/prakeya-shakthivel/Hackathon/hackathon/artifacts/runs/baseline_bge_m3_qwen3_4b/per_query_results.jsonl`
- Input SHA-256: `2cc921380d7133fec15a469b4078cf9350666753dad87392b8dd5f144d1ee19a`
- Rows: 50
- Verifier receives question, answer, citations and context doc IDs only.
- Ground truth is used only by this scoring script.

| Verifier | TP | FP | TN | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| support-only | 6 | 0 | 44 | 0 | 1.0000 | 1.0000 | 1.0000 |
| context-aware | 6 | 0 | 44 | 0 | 1.0000 | 1.0000 | 1.0000 |

## Per-query verifier outcomes

| qid | gold correct | action | support | scope | support-only action |
|---|---:|---|---|---|---|
| Q001 | true | accept | supported | relevant | accept |
| Q002 | true | accept | supported | relevant | accept |
| Q003 | true | accept | supported | relevant | accept |
| Q004 | true | accept | supported | relevant | accept |
| Q005 | true | accept | supported | relevant | accept |
| Q006 | true | accept | abstained | absent_target | accept |
| Q007 | true | accept | supported | relevant | accept |
| Q008 | true | accept | supported | relevant | accept |
| Q009 | true | accept | supported | relevant | accept |
| Q010 | true | accept | supported | relevant | accept |
| Q011 | true | accept | supported | relevant | accept |
| Q012 | true | accept | supported | relevant | accept |
| Q013 | true | accept | supported | relevant | accept |
| Q014 | true | accept | abstained | absent_target | accept |
| Q015 | true | accept | supported | relevant | accept |
| Q016 | true | accept | supported | relevant | accept |
| Q017 | false | flag_support | contradictory | relevant | flag_support |
| Q018 | true | accept | supported | relevant | accept |
| Q019 | true | accept | supported | relevant | accept |
| Q020 | true | accept | supported | relevant | accept |
| Q021 | true | accept | abstained | absent_target | accept |
| Q022 | true | accept | supported | relevant | accept |
| Q023 | true | accept | supported | relevant | accept |
| Q024 | true | accept | supported | relevant | accept |
| Q025 | true | accept | supported | relevant | accept |
| Q026 | true | accept | supported | relevant | accept |
| Q027 | true | accept | supported | relevant | accept |
| Q028 | true | accept | abstained | absent_target | accept |
| Q029 | true | accept | supported | relevant | accept |
| Q030 | false | flag_support | contradictory | relevant | flag_support |
| Q031 | false | flag_support | contradictory | relevant | flag_support |
| Q032 | true | accept | supported | relevant | accept |
| Q033 | true | accept | supported | relevant | accept |
| Q034 | true | accept | supported | relevant | accept |
| Q035 | true | accept | abstained | absent_target | accept |
| Q036 | false | flag_support | contradictory | relevant | flag_support |
| Q037 | true | accept | supported | relevant | accept |
| Q038 | false | flag_support | insufficient | relevant | flag_support |
| Q039 | true | accept | supported | relevant | accept |
| Q040 | true | accept | supported | relevant | accept |
| Q041 | true | accept | supported | relevant | accept |
| Q042 | true | accept | abstained | absent_target | accept |
| Q043 | false | flag_support | contradictory | relevant | flag_support |
| Q044 | true | accept | supported | relevant | accept |
| Q045 | true | accept | supported | relevant | accept |
| Q046 | true | accept | supported | relevant | accept |
| Q047 | true | accept | supported | relevant | accept |
| Q048 | true | accept | supported | relevant | accept |
| Q049 | true | accept | abstained | absent_target | accept |
| Q050 | true | accept | supported | relevant | accept |

On this baseline the six real failures are support/unit errors, so both verifiers coincide. The scope-aware distinction is tested on adversarial absent-entity and absent-attribute cases in the next phase.
