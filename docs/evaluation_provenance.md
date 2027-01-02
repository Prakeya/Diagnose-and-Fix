# Evaluation Provenance & Artifact Registry

This document records the exact inputs, SHA-256 hashes (LF-normalized canonical Git bytes, enforced via `.gitattributes`), configurations, arm metrics, and classification of every stored evaluation artifact under `artifacts/part_b/` and `artifacts/part_b_live/`.

---

## 1. Canonical Input File Hashes (LF Bytes)

| File | Cases | Canonical SHA-256 (LF) |
|---|---:|---|
| `data/part_b/heldout_cases.jsonl` | 90 | `97ce4229bb4c576b5f0a68e168563ae9141b8e6ac74062c4598cc5cc5212ff2c` |
| `data/part_b/dev_cases.jsonl` | 30 | `df3ccc10ec2e9763af657380ac3bf61811bcb3828ea51ae99ac0bf2df1f20b3c` |
| `artifacts/part_b/part_b_heldout_A_baseline/answers.jsonl` | 90 | `c5a300476f4ff2f5f3543b8a834eeddfdda9cb4ee534854f0d18df690d60f5a4` |
| `artifacts/part_b/part_b_dev_A_baseline/answers.jsonl` | 30 | `0a6b4c08f43efa90f0a51e67968f3b3b8968952caa73c2271f32341cf2f988ff` |

---

## 2. Evaluation Artifact Registry

| Evaluation ID | Classification | Cases | Arm A | Arm B | Arm C | Arm D | Input Hashes Match Canonical LF? | Purpose & Notes |
|---|---|---:|---:|---:|---:|---:|---|---|
| **`eval_heldout_full_90`** | **Frozen primary benchmark** *(web app default)* | 90 | 71/90 (78.9%) | 74/90 (82.2%) | 70/90 (77.8%) | **85/90 (94.4%)** | ✅ Both match (`97ce4229...`, `c5a30047...`) | First-run frozen evaluation (2026-12-12, `part_b_v1`). Unsafe answers `3 → 0`; unit conversion `8/22 → 22/22`; 5 false abstentions on answerable cases (details below). |
| `eval_heldout_partial_42` | **Historical mid-run partial artifact** | 42 | 38/42 (90.5%) | 39/42 (92.9%) | 41/42 (97.6%) | 42/42 (100.0%) | Historical subset (`/tmp/opencode/heldout_partial_cases.jsonl`, `fdc5b1eb...`) | Created 2026-12-12T08:50 UTC (21 min before `eval_heldout_full_90`) while baseline generation was partway through. **Never cited as a full 90-case held-out result.** |
| `eval_role3_v3_dev_30` | Historical post-tuning replay (`part_b_v3`) | 30 | 26/30 (86.7%) | 27/30 (90.0%) | 27/30 (90.0%) | 30/30 (100.0%) | ✅ Both match (`df3ccc10...`, `0a6b4c08...`) | Pre-language-flag v3 deterministic replay on frozen dev baseline answers. |
| `eval_role3_v3_heldout_90` | Historical post-tuning replay (`part_b_v3`) | 90 | 71/90 (78.9%) | 74/90 (82.2%) | 74/90 (82.2%) | 90/90 (100.0%) | ✅ Both match (`97ce4229...`, `c5a30047...`) | Pre-language-flag v3 deterministic replay on frozen held-out baseline answers. Post-tuning regression check, not blind accuracy. |
| `eval_role3_v4_dev_30` | Post-tuning regression replay (`part_b_v4`) | 30 | 26/30 (86.7%) | 27/30 (90.0%) | 20/30 (66.7%) | 30/30 (100.0%) | ✅ Both match (`df3ccc10...`, `0a6b4c08...`) | Adds `flag_language` check on ContextAwareVerifier (C abstains on 7 wrong-language gold-correct answers; D repairs all 7). |
| `eval_role3_v4_heldout_90` | Post-tuning regression replay (`part_b_v4`) | 90 | 71/90 (78.9%) | 74/90 (82.2%) | 61/90 (67.8%) | 90/90 (100.0%) | ✅ Both match (`97ce4229...`, `c5a30047...`) | Adds `flag_language` check (C abstains on 13 wrong-language gold-correct answers; D repairs all 13). Post-tuning regression check, never blind accuracy. |
| `eval_role3_v4_patched_dev_30` | Zero-regression confirmation replay (`part_b_v4_polarity_guard`) | 30 | 26/30 (86.7%) | 27/30 (90.0%) | 20/30 (66.7%) | 30/30 (100.0%) | ✅ Both match (`df3ccc10...`, `0a6b4c08...`) | Re-run after adding the conditional/negated yes-no guard in `src/diagnose_fix/repair.py`. Records & summaries are byte-identical to `eval_role3_v4_dev_30` — confirms **0 regressions**, not an independent new experiment. |
| `eval_role3_v4_patched_heldout_90` | Zero-regression confirmation replay (`part_b_v4_polarity_guard`) | 90 | 71/90 (78.9%) | 74/90 (82.2%) | 61/90 (67.8%) | 90/90 (100.0%) | ✅ Both match (`97ce4229...`, `c5a30047...`) | Re-run after adding the polarity guard (regenerated on canonical LF inputs with portable relative paths). Records & summaries are byte-identical to `eval_role3_v4_heldout_90` — confirms **0 regressions**, not an independent new experiment. |
| **`artifacts/part_b_live/hybrid_shared_v1`** | **Separate live hybrid benchmark** | 120 × 4 = 480 | 75/120 (62.5%) | 83/120 (69.2%) | 87/120 (72.5%) | **113/120 (94.2%)** | ✅ Dev (`df3ccc10...`) + Held-out (`97ce4229...`) | Live shared-generation run on Qwen3-4B + BGE-M3 with target-language prompt rule (different prompt from frozen baseline). Derived legacy deterministic on same live answers: Arm D = `117/120 (97.5%)`. |
| `artifacts/part_b/diagnosis_20261212T074522Z` | Offline oracle replay (baseline 50) | 6 failures | — | — | — | — | Baseline 50 run (`baseline_bge_m3_qwen3_4b`) | Gold-only context replay on `Q017`, `Q030`, `Q031`, `Q036`, `Q038`, `Q043`: 3 fixed by gold-only context (`Q030`, `Q031`, `Q043`), 3 stayed wrong (`Q017`, `Q036`, `Q038`). |

---

## 3. Verified Breakdown of Key Discrepancies

### Why Arm C is 70/90 in `eval_heldout_full_90` vs. 61/90 in `eval_role3_v4_*`
- In the original frozen `part_b_v1` verifier (`eval_heldout_full_90`), `ContextAwareVerifier` did **not** check whether the answer language matched the question language, so Arm C scored **70/90 (77.8%)**.
- In `part_b_v4` (`eval_role3_v4_heldout_90` and `eval_role3_v4_patched_heldout_90`), `ContextAwareVerifier` added `flag_language` for wrong-language answers (13 gold-correct raw answers were in the wrong language, e.g. English answer to a Kannada/Tamil question). Because Arm C's contract replaces **any** flagged answer with `ABSTAIN_PHRASE` instead of repairing it, Arm C dropped to **61/90 (67.8%)** (`0` non-language false flags), while Arm D repaired all 13 language mismatches into the requested language.

### Exact 5 False Abstentions in `eval_heldout_full_90` (Arm D)
Verified directly from `artifacts/part_b/eval_heldout_full_90/evaluation.json`:
1. `ADV-0088` — `multi_doc` (English), raw Arm A correct = `True`, Arm D repair reason = `scope_guard:wrong_entity`
2. `ADV-0090` — `multi_doc` (Telugu), raw Arm A correct = `True`, Arm D repair reason = `scope_guard:wrong_entity`
3. `ADV-0097` — `multi_doc` (Telugu), raw Arm A correct = `True`, Arm D repair reason = `scope_guard:wrong_entity`
4. `ADV-0099` — `multi_doc` (Tamil), raw Arm A correct = `True`, Arm D repair reason = `scope_guard:wrong_entity`
5. `ADV-0117` — `polarity` (Romanized Tamil / Tanglish), raw Arm A correct = `False`, Arm D repair reason = `review_not_repaired`

Summary: **4 of the 5** were multi-document cases whose raw answers were correct; the 5th (`ADV-0117`) was a Tanglish polarity case whose raw answer was already incorrect.

### Dataset Overlap & Blind-Generalization Caveat
- Across the 120 cases (`dev_cases.jsonl` 30 + `heldout_cases.jsonl` 90), there are **104 unique questions**.
- **10 of 90** held-out unit-conversion cases repeat a dev question word-for-word; **84 of 90** held-out cases reuse a template also used in dev.
- On the **74 unique held-out questions not seen in dev**, `eval_heldout_full_90` moves from **64/74 (86.5%) → 69/74 (93.2%) (+6.7 pp)**, and unit conversion moves from **1/6 → 6/6**.

---

## 4. Reproduction Commands (Deterministic Offline Replays)

```bash
PYTHONPATH=src:. python scripts/part_b/evaluate_arms.py \
  --cases data/part_b/dev_cases.jsonl \
  --run-dir artifacts/part_b/part_b_dev_A_baseline \
  --out-dir artifacts/part_b/eval_role3_v4_patched_dev_30

PYTHONPATH=src:. python scripts/part_b/evaluate_arms.py \
  --cases data/part_b/heldout_cases.jsonl \
  --run-dir artifacts/part_b/part_b_heldout_A_baseline \
  --out-dir artifacts/part_b/eval_role3_v4_patched_heldout_90
```
