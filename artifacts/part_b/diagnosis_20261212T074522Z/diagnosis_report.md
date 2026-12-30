# Baseline failure diagnosis (frozen model, context interventions)

- Created: 2026-12-12T07:56:15.041+00:00
- Verifier: `part_b_v1`
- Model: `unsloth/Qwen3-4B-Instruct-2507-GGUF` / `/home/prakeya-shakthivel/Hackathon/hackathon/models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf`
- Two interventions per failure: original retrieved context and gold-only context.
- Same prompt, decoding settings, model and verifier in both conditions.
- Ground truth was used only to choose oracle documents and to score known failures.

| qid | original | oracle | stage | original support | oracle support |
|---|---|---|---|---|---|
| Q017 | '24 సంవత్సరాల' | '24 సంవత్సరాల' | answer_support | contradictory | contradictory |
| Q030 | '9 నెలల்' | '9 days' | context_use_or_distractor_sensitivity | contradictory | supported |
| Q031 | '24 ஆண்டுகள்' | '24 மாதம்' | context_use_or_distractor_sensitivity | contradictory | supported |
| Q036 | 'MistCool Air Cooler இன் வாரண்டி 12 ஆண்டுகள், மற்றும் PixelView 32 மானிட்டரின் வாரண்டி 36 ஆண்டுகள்.' | 'MistCool Air Cooler இன் வாரண்டி தலா 12 ஆண்டுகள், PixelView 32 மானிட்டரின் வாரண்டி தலா 36 ஆண்டுகள்.' | answer_support | contradictory | contradictory |
| Q038 | 'Yes' | 'NimbusBook 14 laptop kku evlo varusham warranty irukku' | answer_support | insufficient | insufficient |
| Q043 | 'Yes, both the SleepWell Ortho Mattress and OakNest Study Desk have a warranty of 12 months.' | 'SleepWell mattress warranty is 120 months, which is 10 years. OakNest study desk warranty is 12 months, which is 1 year.' | context_use_or_distractor_sensitivity | contradictory | supported |

## Interpretation

- **Q017** — Even with gold-only context the answer was not supported (support=contradictory); this is consistent with an answer/unit/content error rather than retrieval.
- **Q030** — With only gold documents the answer became verifier-accepted; the original context contained material that changed the answer.
- **Q031** — With only gold documents the answer became verifier-accepted; the original context contained material that changed the answer.
- **Q036** — Even with gold-only context the answer was not supported (support=contradictory); this is consistent with an answer/unit/content error rather than retrieval.
- **Q038** — Even with gold-only context the answer was not supported (support=insufficient); this is consistent with an answer/unit/content error rather than retrieval.
- **Q043** — With only gold documents the answer became verifier-accepted; the original context contained material that changed the answer.

These are intervention-consistent diagnoses, not causal claims beyond the observed context conditions. The baseline records are preserved separately.
