> **Role 3 upgrade note (`part_b_v3`).** Endpoint shapes, arm A–D semantics, and
> error dictionaries in this contract are unchanged. Verifier outputs now report
> `verifier_version="part_b_v3"` and additive claim/diagnostic keys; repair adds
> multilingual output and the additive reasons listed in `docs/role3_changelog.md`.
> The v1 examples below remain structurally valid; see section 12 for details.

# API Contract: `/api/query`, `/api/runs`, `/api/compare` and `/api/fixes`

## 1. Repository inspection and status

This document was written after inspecting the current repository.

### What exists

- Python RAG pipeline: `src/rag/pipeline.py`, `src/rag/prompting.py`, `src/rag/config.py`, `src/rag/vector_store.py`, `src/rag/embeddings.py`, `src/rag/llm.py`.
- Verifier, claim extraction and repair: `src/diagnose_fix/claims.py`, `src/diagnose_fix/verifier.py`, `src/diagnose_fix/verifier_v2.py`, `src/diagnose_fix/repair.py`.
- Live integration wrapper: `src/live_pipeline.py`.
- Experiment runners: `scripts/part_b/run_cases.py`, `scripts/part_b/evaluate_arms.py`, `scripts/part_b/verify_baseline.py`, `scripts/part_b/diagnose_failures.py`.
- File-backed data:
  - `data/documents.jsonl`
  - `data/part_b/dev_cases.jsonl`, `data/part_b/heldout_cases.jsonl`, `data/part_b/adversarial_cases.jsonl`, `data/part_b/manifest.json`
  - `artifacts/part_b/<evaluation_id>/evaluation.json`
  - `artifacts/part_b/<run_id>/run_config.json`, `run_summary.json`, `answers.jsonl`
  - `artifacts/index/*`
- Documentation contracts: `docs/api_contract.md` (this file) and `docs/verifier_repair_contract.md`.

### What does not exist

- No HTTP backend implementation (no FastAPI/Flask routes, no router modules, no request handlers).
- SQL migrations exist in `db/migrations/` (Role 1 actively persists live runs and cached answers in `002_role1_runs_and_answers.sql`; Role 2's `001`/`003` migrations exist for schema parity while Compare/Diagnose/Report endpoints read JSON artifacts directly).
- No frontend code or frontend API calls.
- No runtime schema/contract modules in source; contracts exist only as documentation files.
- No implementation of `POST /api/query`, `GET /api/runs`, `GET /api/compare`, or `GET /api/fixes`.
- No fix registry or persistent status store. `src/live_pipeline.py` accepts a `fixes` argument but rejects any non-empty value with `NotImplementedError` (`src/live_pipeline.py:103-106`).

### Consequence

All four endpoints in this document are **PROPOSED**. Every JSON field, query/body parameter, HTTP status code, and error body described below is part of the proposed API contract. Endpoint behaviour, where applicable, is anchored to existing repository artifacts and Python code, identified in each section.

Legend used below:

- **SOURCE**: produced by existing code/artifacts.
- **PROPOSED**: added by this HTTP contract (route, transport fields, selection behaviour, error envelope).

---

## 2. `GET /api/compare`

### 2.1 Purpose and functionality

**Status: PROPOSED endpoint; SOURCE data already exists in evaluation artifacts.**

Returns the A/B/C/D arm comparison produced by
`scripts/part_b/evaluate_arms.py` and stored in
`artifacts/part_b/<evaluation_id>/evaluation.json`.

The four experimental arms are defined in `scripts/part_b/evaluate_arms.py:1-7`:

| Arm | Existing experimental behaviour |
|---|---|
| `A` | Raw RAG pipeline answer |
| `B` | Support-only verifier gates flagged answers to abstention |
| `C` | Context-aware verifier gates flagged answers to abstention |
| `D` | Context-aware verifier plus deterministic extractive repair |

Metrics are the actual fields computed by `summarize()` in
`scripts/part_b/evaluate_arms.py:64-101` and `verifier_flag_stats` from
`scripts/part_b/evaluate_arms.py:201-214`.

The endpoint is read-only and does not run the model, verifier, or repair engine.

### 2.2 HTTP method and route

```
GET /api/compare
```

### 2.3 Request parameters

**Required parameters:** none.

**Proposed optional query parameters:**

| Parameter | Type | Default | Meaning |
|---|---|---|---|
| `evaluation_id` | string | most recent evaluation artifact | Directory name under `artifacts/part_b/` containing `evaluation.json`. Must match a direct child directory name (no `/`, `\`, or `..`). |

Proposed default selection: the evaluation artifact whose `evaluation.json` has the latest `created_at` timestamp (ISO-8601 string). If no evaluation artifact exists, return `404`.

No category/language filters, pagination, or include-records parameters are defined. Do not assume them.

### 2.4 Response JSON structure

Top-level response (PROPOSED envelope + SOURCE artifact fields):

| Field | Type | Source | Meaning |
|---|---|---|---|
| `source` | string | PROPOSED | Always `"evaluation_artifact"`. |
| `evaluation_id` | string | PROPOSED | Directory name of the selected evaluation artifact under `artifacts/part_b/`, e.g. `"eval_heldout_full_90"`. |
| `created_at` | string | SOURCE (`evaluation.json`) | ISO-8601 UTC timestamp when the evaluation was created. |
| `cases_path` | string | SOURCE | Absolute path to the cases file used for evaluation. |
| `cases_sha256` | string | SOURCE | SHA-256 hash of the cases file. |
| `answers_path` | string | SOURCE | Absolute path to the answers JSONL used as arm A input. |
| `answers_sha256` | string | SOURCE | SHA-256 hash of the answers JSONL. |
| `summaries` | object | SOURCE | Map keyed by arm `"A"`, `"B"`, `"C"`, `"D"`. Each value is an ArmSummary object (below). All four keys are always present in generated artifacts. |
| `verifier_flag_stats` | object | SOURCE | Verifier flag statistics object (below). |

The source artifact also contains `records`, an array of per-case records. **The proposed `/api/compare` response excludes `records`**; it is not part of this contract. If per-case comparison is required later, that requires a separate contract decision.

#### ArmSummary object

Fields produced by `scripts/part_b/evaluate_arms.py:64-101`:

| Field | Type | Meaning |
|---|---|---|
| `arm` | string | One of `"A"`, `"B"`, `"C"`, `"D"`; matches its key in `summaries`. |
| `total` | integer | Total number of evaluated cases in the artifact. |
| `correct` | integer | Number of cases where this arm's answer was judged correct by `correct()` in `evaluate_arms.py:45-55`. |
| `accuracy` | number (float) or null | `correct / total` in the range `[0, 1]`, or `null` if `total == 0`. Not a percentage. |
| `false_abstentions_on_answerable` | integer | Count of cases with `expected_behavior == "answer"` where the arm abstained. |
| `unsafe_answers_on_abstain_expected` | integer | Count of cases with `expected_behavior == "abstain"` where the arm did not abstain. |
| `by_category` | object | Map from case category string to a Breakdown object. Categories observed in current cases: `absent_attribute`, `absent_category`, `absent_entity_variant`, `multi_doc`, `polarity`, `unit_conversion`. Only categories present in the evaluation are included. |
| `by_language` | object | Map from `language_label` string to a Breakdown object. Current labels: `English`, `Hindi`, `Telugu`, `Kannada`, `Tamil`, `Romanized Tamil (Tanglish)`, `Hinglish`. Only languages present in the evaluation are included. |

#### Breakdown object

| Field | Type | Meaning |
|---|---|---|
| `total` | integer | Number of cases in that category/language bucket. |
| `correct` | integer | Number of correct cases in that bucket. |
| `accuracy` | number (float) | `correct / total` in `[0, 1]`. |

#### verifier_flag_stats object

Fields produced by `scripts/part_b/evaluate_arms.py:201-214`:

| Field | Type | Meaning |
|---|---|---|
| `support_only_flagged` | integer | Number of cases where `SupportOnlyVerifier.verify()` returned `flagged == true`. |
| `context_aware_flagged` | integer | Number of cases where `ContextAwareVerifier.verify()` returned `flagged == true`. |
| `support_only_false_flags_on_gold_correct` | integer | Number of cases where the support-only verifier flagged an answer that arm A ("gold" baseline) judged correct. |
| `context_aware_false_flags_on_gold_correct` | integer | Number of cases where the context-aware verifier flagged an answer that arm A judged correct. |

#### Metric semantics (existing evaluator)

From `scripts/part_b/evaluate_arms.py`:

- Correctness is computed by `correct(case, answer, abstain)` (`evaluate_arms.py:45-55`):
  - `expected.kind == "abstain"` → correct iff `abstain` is true.
  - `expected.kind == "numeric"` or `"numeric_multi"` → correct iff `numeric_correct()` finds every expected `(family, value)` claim with tolerance `< 1e-9`.
  - `expected.kind == "polarity"` → correct iff `detect_polarity(answer) == expected.value`.
- Arm A uses the raw generated answer and `base_abstain`.
- Arms B/C use the raw answer unless the respective verifier output has `flagged == true`, in which case the answer becomes `ABSTAIN_PHRASE` and abstained becomes true (`effective()`, `evaluate_arms.py:58-61`).
- Arm D always passes the context-aware verifier output to `ExtractiveRepair.repair()` and then recomputes abstention with `detect_abstention(repaired_answer)` (`evaluate_arms.py:148-158`).

### 2.5 Raw baseline answer vs effective arm answers

The source evaluation artifact stores two different answer concepts per case, and they must not be confused:

- `records[].base_answer` — **raw** RAG pipeline answer before any arm processing (`generation.answer`).
- `records[].arms[arm].answer` — **effective** answer for that arm after applying the arm's behaviour:
  - Arm A: same as `base_answer`.
  - Arm B/C: `base_answer` unless the respective verifier flagged it, in which case `ABSTAIN_PHRASE`.
  - Arm D: `repair.answer`, which may be a repaired answer, `Yes.`/`No.`, `ABSTAIN_PHRASE`, or the unchanged `base_answer`.
- `records[].repair` is `{answer, changed, abstain, reason}` from the arm D repair call; `repair.answer` is the same effective answer used by arm D.

The proposed `/api/compare` response exposes only aggregate arm summaries and never exposes `base_answer` or per-arm effective answers. If per-case records are added later, they must preserve this distinction. In particular, `arms[D].answer` is effective, not raw.

### 2.6 Error responses and status codes

HTTP layer is PROPOSED; no handlers currently exist.

| Status | When | Body (PROPOSED) |
|---|---|---|
| `200 OK` | Evaluation artifact found and parsed. | Success response above. |
| `400 Bad Request` | `evaluation_id` is present but invalid (empty string, contains path separators or `..`, or not a direct artifact directory name). | `{"error": {"code": "invalid_evaluation_id", "message": "<description>"}}` |
| `404 Not Found` | No `evaluation.json` exists for the requested `evaluation_id`, or no evaluation artifact exists when using the default. | `{"error": {"code": "evaluation_not_found", "message": "<description>"}}` |
| `500 Internal Server Error` | Artifact exists but cannot be read/parsed, or required keys are missing. | `{"error": {"code": "evaluation_load_failed", "message": "<description>"}}` |

### 2.7 Database tables and relationships involved

**Database note:** Role 2 defines migrations `001` and `003` for schema parity, while this endpoint currently reads file-backed artifacts directly:

| File-backed source | Role |
|---|---|
| `artifacts/part_b/<evaluation_id>/evaluation.json` | Direct response source (`created_at`, paths/hashes, `summaries`, `verifier_flag_stats`; also contains unused `records`). |
| `data/part_b/dev_cases.jsonl` / `heldout_cases.jsonl` / `adversarial_cases.jsonl` | Cases referenced by `cases_path` inside `evaluation.json`. Columns include `case_id`, `split`, `category`, `lang_tag`, `language_label`, `question`, `expected_behavior`, `expected`, `source_doc_ids`, etc. |
| `artifacts/part_b/<run_id>/answers.jsonl` | Raw baseline answers referenced by `answers_path`. Each row has `qid`, `query`, `retrieval`, `generation`, `timings`, etc. |
| `artifacts/part_b/<evaluation_id>/evaluation_report.md` | Human-readable companion report; not required by this API. |

Relationships in the source artifact (`scripts/part_b/evaluate_arms.py:111-187`):

- `evaluation.json.records[].case_id` corresponds to the case `case_id` in the cases JSONL.
- The answers file is indexed by answer `qid`; `evaluate_arms.py` looks up `answers[case["case_id"]]`. In `scripts/part_b/run_cases.py:88-93`, the pipeline is called with `qid=case["case_id"]`, so `qid == case_id`.
- `records[].arms[arm]` holds `{answer, abstain, correct}` for each arm.
- `records[].support_only` and `.context_aware` hold verifier outputs; `records[].repair` holds `{answer, changed, abstain, reason}`.
- `summaries` and `verifier_flag_stats` are aggregates over `records`.

### 2.8 Example request and successful response

Request:

```http
GET /api/compare?evaluation_id=eval_heldout_full_90 HTTP/1.1
Host: example.local
Accept: application/json
```

The following response uses actual values from
`artifacts/part_b/eval_heldout_full_90/evaluation.json` (the two PROPOSED fields are `source` and `evaluation_id`; `created_at` etc. are from that artifact):

```json
{
  "source": "evaluation_artifact",
  "evaluation_id": "eval_heldout_full_90",
  "created_at": "2026-12-12T09:11:57.502+00:00",
  "cases_path": "data/part_b/heldout_cases.jsonl",
  "cases_sha256": "97ce4229bb4c576b5f0a68e168563ae9141b8e6ac74062c4598cc5cc5212ff2c",
  "answers_path": "artifacts/part_b/part_b_heldout_A_baseline/answers.jsonl",
  "answers_sha256": "c5a300476f4ff2f5f3543b8a834eeddfdda9cb4ee534854f0d18df690d60f5a4",
  "summaries": {
    "A": {
      "arm": "A",
      "total": 90,
      "correct": 71,
      "accuracy": 0.7888888888888889,
      "false_abstentions_on_answerable": 1,
      "unsafe_answers_on_abstain_expected": 3,
      "by_category": {
        "absent_attribute": {"total": 14, "correct": 11, "accuracy": 0.7857142857142857},
        "absent_category": {"total": 9, "correct": 9, "accuracy": 1.0},
        "absent_entity_variant": {"total": 18, "correct": 18, "accuracy": 1.0},
        "multi_doc": {"total": 13, "correct": 13, "accuracy": 1.0},
        "polarity": {"total": 14, "correct": 12, "accuracy": 0.8571428571428571},
        "unit_conversion": {"total": 22, "correct": 8, "accuracy": 0.36363636363636365}
      },
      "by_language": {
        "English": {"total": 11, "correct": 11, "accuracy": 1.0},
        "Hindi": {"total": 12, "correct": 11, "accuracy": 0.9166666666666666},
        "Hinglish": {"total": 15, "correct": 11, "accuracy": 0.7333333333333333},
        "Kannada": {"total": 14, "correct": 14, "accuracy": 1.0},
        "Romanized Tamil (Tanglish)": {"total": 13, "correct": 8, "accuracy": 0.6153846153846154},
        "Tamil": {"total": 12, "correct": 8, "accuracy": 0.6666666666666666},
        "Telugu": {"total": 13, "correct": 8, "accuracy": 0.6153846153846154}
      }
    },
    "B": {
      "arm": "B",
      "total": 90,
      "correct": 74,
      "accuracy": 0.8222222222222222,
      "false_abstentions_on_answerable": 16,
      "unsafe_answers_on_abstain_expected": 0,
      "by_category": {
        "absent_attribute": {"total": 14, "correct": 14, "accuracy": 1.0},
        "absent_category": {"total": 9, "correct": 9, "accuracy": 1.0},
        "absent_entity_variant": {"total": 18, "correct": 18, "accuracy": 1.0},
        "multi_doc": {"total": 13, "correct": 13, "accuracy": 1.0},
        "polarity": {"total": 14, "correct": 12, "accuracy": 0.8571428571428571},
        "unit_conversion": {"total": 22, "correct": 8, "accuracy": 0.36363636363636365}
      },
      "by_language": {
        "English": {"total": 11, "correct": 11, "accuracy": 1.0},
        "Hindi": {"total": 12, "correct": 12, "accuracy": 1.0},
        "Hinglish": {"total": 15, "correct": 11, "accuracy": 0.7333333333333333},
        "Kannada": {"total": 14, "correct": 14, "accuracy": 1.0},
        "Romanized Tamil (Tanglish)": {"total": 13, "correct": 8, "accuracy": 0.6153846153846154},
        "Tamil": {"total": 12, "correct": 9, "accuracy": 0.75},
        "Telugu": {"total": 13, "correct": 9, "accuracy": 0.6923076923076923}
      }
    },
    "C": {
      "arm": "C",
      "total": 90,
      "correct": 70,
      "accuracy": 0.7777777777777778,
      "false_abstentions_on_answerable": 20,
      "unsafe_answers_on_abstain_expected": 0,
      "by_category": {
        "absent_attribute": {"total": 14, "correct": 14, "accuracy": 1.0},
        "absent_category": {"total": 9, "correct": 9, "accuracy": 1.0},
        "absent_entity_variant": {"total": 18, "correct": 18, "accuracy": 1.0},
        "multi_doc": {"total": 13, "correct": 9, "accuracy": 0.6923076923076923},
        "polarity": {"total": 14, "correct": 12, "accuracy": 0.8571428571428571},
        "unit_conversion": {"total": 22, "correct": 8, "accuracy": 0.36363636363636365}
      },
      "by_language": {
        "English": {"total": 11, "correct": 10, "accuracy": 0.9090909090909091},
        "Hindi": {"total": 12, "correct": 12, "accuracy": 1.0},
        "Hinglish": {"total": 15, "correct": 11, "accuracy": 0.7333333333333333},
        "Kannada": {"total": 14, "correct": 14, "accuracy": 1.0},
        "Romanized Tamil (Tanglish)": {"total": 13, "correct": 8, "accuracy": 0.6153846153846154},
        "Tamil": {"total": 12, "correct": 8, "accuracy": 0.6666666666666666},
        "Telugu": {"total": 13, "correct": 7, "accuracy": 0.5384615384615384}
      }
    },
    "D": {
      "arm": "D",
      "total": 90,
      "correct": 85,
      "accuracy": 0.9444444444444444,
      "false_abstentions_on_answerable": 5,
      "unsafe_answers_on_abstain_expected": 0,
      "by_category": {
        "absent_attribute": {"total": 14, "correct": 14, "accuracy": 1.0},
        "absent_category": {"total": 9, "correct": 9, "accuracy": 1.0},
        "absent_entity_variant": {"total": 18, "correct": 18, "accuracy": 1.0},
        "multi_doc": {"total": 13, "correct": 9, "accuracy": 0.6923076923076923},
        "polarity": {"total": 14, "correct": 13, "accuracy": 0.9285714285714286},
        "unit_conversion": {"total": 22, "correct": 22, "accuracy": 1.0}
      },
      "by_language": {
        "English": {"total": 11, "correct": 10, "accuracy": 0.9090909090909091},
        "Hindi": {"total": 12, "correct": 12, "accuracy": 1.0},
        "Hinglish": {"total": 15, "correct": 15, "accuracy": 1.0},
        "Kannada": {"total": 14, "correct": 14, "accuracy": 1.0},
        "Romanized Tamil (Tanglish)": {"total": 13, "correct": 12, "accuracy": 0.9230769230769231},
        "Tamil": {"total": 12, "correct": 11, "accuracy": 0.9166666666666666},
        "Telugu": {"total": 13, "correct": 11, "accuracy": 0.8461538461538461}
      }
    }
  },
  "verifier_flag_stats": {
    "support_only_flagged": 19,
    "context_aware_flagged": 24,
    "support_only_false_flags_on_gold_correct": 1,
    "context_aware_false_flags_on_gold_correct": 5
  }
}
```

Compatibility notes:

- `summaries` keyed by arm matches `evaluation.json` exactly and supports A/B/C/D side-by-side comparison.
- `accuracy` values must not be rounded by the API unless a separate formatted field is added; the artifact stores raw floats.
- Paths in `cases_path` and `answers_path` are absolute filesystem paths from the machine that produced the artifact. A production API may expose them as-is; the contract does not define rewriting them.

---

## 3. `GET /api/fixes`

### 3.1 Purpose and functionality

**Status: PROPOSED endpoint; all fix metadata below is derived from existing code and has no registry/API implementation today.**

Exposes the available fix strategies implemented in the repository, their descriptions, implementation status, and associated verifier/repair information so the frontend can present them and map them to the `arm` selector used by `src/live_pipeline.py`.

In the current repository, "fixes" are the experimental arms B, C, and D. There is no separate fix identifier system and no custom-fix implementation. `src/live_pipeline.py:103-106` rejects `fixes` values other than `None`, `[]`, or `()`:

```python
if fixes not in (None, [], ()):
    raise NotImplementedError(
        "Custom fixes are not implemented. Use arm A, B, C or D."
    )
```

### 3.2 HTTP method and route

```
GET /api/fixes
```

### 3.3 Request parameters

**Required parameters:** none.

**Optional parameters:** none defined.

The response is static metadata derived from the source code; it does not depend on a query or database state.

### 3.4 Response JSON structure

Top-level fields (ALL PROPOSED selectors/envelope fields; values grounded in existing code):

| Field | Type | Meaning |
|---|---|---|
| `fixes` | array of Fix objects | Available fix strategies (currently the three implemented fix arms B, C, D). |
| `baseline` | object | The unfixed baseline arm description (currently arm A). |
| `valid_arms` | array of strings | All arm identifiers accepted by `LivePipeline.run_pipeline`: `["A", "B", "C", "D"]` (`src/live_pipeline.py:20`). |
| `custom_fixes` | object | States that arbitrary fix lists are not implemented, mirroring the existing `NotImplementedError` path. |

#### Fix object

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Fix identifier. Currently equals the arm letter: `"B"`, `"C"`, or `"D"`. This is **not** an accepted value for `LivePipeline.run_pipeline(..., fixes=...)`; it is the id for this API and maps to the `arm` parameter. |
| `arm` | string | Arm value to pass to `LivePipeline.run_pipeline(arm=...)`: `"B"`, `"C"`, or `"D"`. |
| `name` | string | Short human-readable name derived from the arm definition in `evaluate_arms.py`/`live_pipeline.py`. |
| `description` | string | Description of the existing behaviour. |
| `status` | string | Implementation status. Current value for B/C/D is `"implemented"` because each is implemented in `live_pipeline.py` and `evaluate_arms.py`. No other fix status values exist in the repo today; `/api/fixes` must not fabricate disabled/planned entries. |
| `verifier_type` | string or null | Verifier used by this fix: `"support_only"` for B, `"context_aware"` for C and D, `null` for no verifier (baseline A only). |
| `uses_verifier` | boolean | Whether the fix runs a verifier. |
| `uses_extractive_repair` | boolean | Whether the fix runs `ExtractiveRepair`. |
| `when_flagged` | string or null | Action taken when verifier reports `flagged == true`: `"replace_with_abstention"` for B/C, `"extractive_repair"` for D, `null` for baseline A. |
| `abstain_phrase` | string or null | Fixed abstention phrase `"I don't have enough information in the provided documents."` used when the fix abstains (gating in B/C; repair scope guards / missing target or facts in D); `null` for baseline A. |
| `verifier_actions` | array of strings | Raw verifier `action` values that can lead to a flag for the associated verifier: `["accept", "review", "flag_support"]` for support-only (B); `["accept", "review", "flag_support", "flag_scope", "flag_language"]` for context-aware (C/D). |
| `repair_reasons` | array of strings | Actual `ExtractiveRepair.repair()` reasons for D; empty array for B/C and baseline. See below. |

For arm D, `repair_reasons` must list the exact values produced by `src/diagnose_fix/repair.py`:

- `not_flagged`
- `review_not_repaired`
- `conflicting_evidence`
- `ambiguous_question`
- `malformed_verifier_output`
- `review_abstained`
- `scope_guard:wrong_entity`
- `scope_guard:wrong_category`
- `scope_guard:wrong_attribute`
- `scope_guard:absent_variant`
- `no_mapped_entity_or_attribute`
- `source_fact_unavailable`
- `polarity_repair`
- `extractive_repair`

#### baseline object

| Field | Type | Meaning |
|---|---|---|
| `arm` | string | `"A"`. |
| `name` | string | `"Raw pipeline answer"`. |
| `description` | string | No verifier and no repair; returns the raw pipeline answer and its abstention state. |
| `status` | string | `"implemented"`. |

#### custom_fixes object

| Field | Type | Meaning |
|---|---|---|
| `supported` | boolean | Always `false` in current code. |
| `request_parameter` | string | `"fixes"` on `LivePipeline.run_pipeline` / module-level `run_pipeline`. |
| `accepted_values` | array | `[null, []]` — the JSON-representable values currently accepted without raising (Python additionally accepts `()`). |
| `error_message` | string | `"Custom fixes are not implemented. Use arm A, B, C or D."` |

### 3.5 Error responses and status codes

| Status | When | Body (PROPOSED) |
|---|---|---|
| `200 OK` | Static fix metadata available. | Success response below. |
| `500 Internal Server Error` | Fix metadata cannot be constructed by the backend. | `{"error": {"code": "fixes_unavailable", "message": "<description>"}}` |

No `400`/`404` are defined because the endpoint takes no parameters and returns a static list.

### 3.6 Database tables and relationships involved

**Database note:** Static endpoint (no database queries). Fix metadata is derived from:

| Source | Information derived |
|---|---|
| `src/live_pipeline.py:20` | `VALID_ARMS = {"A", "B", "C", "D"}`. |
| `src/live_pipeline.py:103-106` | Custom `fixes` unsupported; error message. |
| `src/live_pipeline.py:174-226` | Which verifier/repair each arm runs. |
| `scripts/part_b/evaluate_arms.py:1-7` | Canonical arm descriptions A/B/C/D. |
| `src/diagnose_fix/verifier.py` | Verifier types and possible verifier `action` values. |
| `src/diagnose_fix/repair.py` | D repair behaviour and exact `repair_reason` values. |
| `src/rag/prompting.py:33` | `ABSTAIN_PHRASE`. |

No relationships to evaluation records or persistent state are required for this endpoint.

### 3.7 Example successful request and response

Request:

```http
GET /api/fixes HTTP/1.1
Host: example.local
Accept: application/json
```

Response:

```json
{
  "fixes": [
    {
      "id": "B",
      "arm": "B",
      "name": "Support-only verification gate",
      "description": "Runs the support-only verifier. Any answer with verifier flagged=true is replaced with the fixed abstention phrase and marked abstained.",
      "status": "implemented",
      "verifier_type": "support_only",
      "uses_verifier": true,
      "uses_extractive_repair": false,
      "when_flagged": "replace_with_abstention",
      "abstain_phrase": "I don't have enough information in the provided documents.",
      "verifier_actions": ["accept", "review", "flag_support"],
      "repair_reasons": []
    },
    {
      "id": "C",
      "arm": "C",
      "name": "Context-aware verification gate",
      "description": "Runs the context-aware verifier. Any answer with verifier flagged=true is replaced with the fixed abstention phrase and marked abstained.",
      "status": "implemented",
      "verifier_type": "context_aware",
      "uses_verifier": true,
      "uses_extractive_repair": false,
      "when_flagged": "replace_with_abstention",
      "abstain_phrase": "I don't have enough information in the provided documents.",
      "verifier_actions": ["accept", "review", "flag_support", "flag_scope", "flag_language"],
      "repair_reasons": []
    },
    {
      "id": "D",
      "arm": "D",
      "name": "Context-aware verification with extractive repair",
      "description": "Runs the context-aware verifier, then ExtractiveRepair. Flagged answers are repaired from retrieved document metadata, changed to 'Yes.'/'No.' for mapped polarity questions, or replaced with the fixed abstention phrase when scope or source facts are unavailable.",
      "status": "implemented",
      "verifier_type": "context_aware",
      "uses_verifier": true,
      "uses_extractive_repair": true,
      "when_flagged": "extractive_repair",
      "abstain_phrase": "I don't have enough information in the provided documents.",
      "verifier_actions": ["accept", "review", "flag_support", "flag_scope", "flag_language"],
      "repair_reasons": [
        "not_flagged",
        "review_not_repaired",
        "conflicting_evidence",
        "ambiguous_question",
        "malformed_verifier_output",
        "review_abstained",
        "scope_guard:wrong_entity",
        "scope_guard:wrong_category",
        "scope_guard:wrong_attribute",
        "scope_guard:absent_variant",
        "no_mapped_entity_or_attribute",
        "source_fact_unavailable",
        "polarity_repair",
        "extractive_repair"
      ]
    }
  ],
  "baseline": {
    "arm": "A",
    "name": "Raw pipeline answer",
    "description": "No verifier and no repair. Returns the raw pipeline answer and its abstention state.",
    "status": "implemented"
  },
  "valid_arms": ["A", "B", "C", "D"],
  "custom_fixes": {
    "supported": false,
    "request_parameter": "fixes",
    "accepted_values": [null, []],
    "error_message": "Custom fixes are not implemented. Use arm A, B, C or D."
  }
}
```

---

## 4. `POST /api/query`

### 4.1 Purpose and functionality

**Status: PROPOSED endpoint; wrapping the implemented in-process `LivePipeline.run_pipeline()` (`src/live_pipeline.py:84-303`, module-level `run_pipeline` at `src/live_pipeline.py:317-337`).** No HTTP handler exists.

Runs one question through the RAG pipeline and the selected experimental arm, returning the live response dictionary. For arms B/C/D it runs the existing verifier; for arm D it also runs the existing extractive repair engine. The endpoint does not modify the frozen A/B/C/D behaviour.

### 4.2 HTTP method and route

```
POST /api/query
```

### 4.3 Request parameters

Request body (`Content-Type: application/json`):

| Field | Type | Required | Default | Meaning |
|---|---|---|---|---|
| `question` | string | yes | — | User question. Must be a non-empty string after whitespace trimming; `LivePipeline.run_pipeline` raises `ValueError("question must be a non-empty string")` otherwise. |
| `language` | string or null | no | `null` | Optional free-form language hint echoed back unchanged as response `language`. Internally `LivePipeline` resolves it with `detect_language(question, language)` and passes that canonical label to `RAGPipeline.answer(question, language_label=resolved_language)` and `verifier.verify(..., language=resolved_language)`; recognized labels add an answer-language prompt rule and enable context-aware language checks (C/D). It does not select retrieval. |
| `arm` | string | no | `"A"` | Experimental arm. `LivePipeline.run_pipeline` applies `str(arm).upper()` then requires membership in `{"A", "B", "C", "D"}`. Response `arm` is uppercase. Lowercase input such as `"d"` is accepted and normalized to `"D"`. |
| `fixes` | array of strings or null | no | `null` | **Not a fix selector.** Current implementation accepts only `null`, `[]`, or Python `()`; any non-empty value raises `NotImplementedError("Custom fixes are not implemented. Use arm A, B, C or D.")`. Use `arm` to select a fix. |

No query parameters are defined. No `qid`, `request_id`, or `on_stage` fields are defined on this HTTP request. `on_stage` is an in-process Python callback only and is not exposed as SSE/streaming; the HTTP response is returned after the pipeline completes.

Unknown request body fields are not part of this contract; a backend may reject them with `400`.

### 4.4 Response JSON structure

On success, HTTP `200` with the exact dictionary returned by `LivePipeline.run_pipeline()` (`src/live_pipeline.py:232-252`):

| Field | Type | Success value / meaning |
|---|---|---|
| `status` | string | `"ok"`. |
| `source` | string | `"live"`. |
| `question` | string | Input question. |
| `language` | string or null | Echo of request `language` (default `null`). |
| `arm` | string | Normalized uppercase arm: `"A"`, `"B"`, `"C"`, or `"D"`. |
| `answer` | string | **Raw** pipeline answer (`baseline_record["generation"]["answer"]`) before arm processing. |
| `repaired_answer` | string | **Effective** answer after arm processing. Arm A: same as `answer`. B/C: `answer` unless flagged, then `ABSTAIN_PHRASE`. D: repair result (may equal `answer`, a repaired fact string, `"Yes."`/`"No."`, or `ABSTAIN_PHRASE`). |
| `abstained` | boolean | Final arm abstention. A: `generation.abstain OR detect_abstention(answer)`. B/C: `true` if verifier `flagged` else baseline abstention. D: `detect_abstention(repaired_answer)`. |
| `verifier_action` | string | Live-level status, **not** raw verifier action: `"not_checked"` (arm A), `"pass"` (raw action `"accept"`), `"flag"` (raw action `"review"`, `"flag_support"`, `"flag_scope"`, or `"flag_language"`), `"error"` (error response only). |
| `verifier_reason` | string | Empty string for arm A. Otherwise formatted as `action=<raw action>; support: <detail>; scope: <detail>; language_check: <detail>` with `; format: True` appended when `format_warning` is truthy; sections without detail are omitted. |
| `retrieved_doc_ids` | array of strings | Unique doc IDs from `retrieval["doc_hits"]` in order; fallback to `[str(x) for x in context_doc_ids]` if empty. |
| `retrieved_documents` | array of objects | `{"doc_id": string, "text": string}` for each ID in `context_doc_ids` where `rag.parent_text_by_doc` has text (full parent document text). |
| `citations` | array of strings | `generation["valid_citations"]` (citations filtered to `context_doc_ids`). |
| `latency_s` | number (float) | Seconds. Uses `baseline_record["timings"]["total_ms"] / 1000.0` when numeric, otherwise wall elapsed seconds. Not milliseconds. |
| `repair_changed` | boolean | From repair for arm D; `false` for arms A/B/C. |
| `repair_reason` | string | `"not_applicable"` for arms A/B/C; actual repair reason code for D; `"pipeline_error"` on error. D reasons include `not_flagged`, `review_not_repaired`, `conflicting_evidence`, `ambiguous_question`, `malformed_verifier_output`, `review_abstained`, the `scope_guard:*` codes, `no_mapped_entity_or_attribute`, `source_fact_unavailable`, `polarity_repair`, `extractive_repair`. |
| `verifier_details` | object or null | Full raw verifier output (including raw `action`, `flagged`, `intent`, `support`, `scope`, `language`, `language_check`); `null` for arm A or if verification did not run. Do not confuse raw `verifier_details.action` with live `verifier_action`. |

Arm-specific integration guarantees (implemented):

- Arm B uses `SupportOnlyVerifier`; arms C and D use `ContextAwareVerifier`.
- B and C abstain whenever `verification["flagged"]` is true, which includes raw actions `review`, `flag_support`, `flag_scope`, and `flag_language` (not only `accept` vs others at live level).
- Arm D always delegates to `ExtractiveRepair.repair(...)`; it does **not** automatically abstain for every flagged answer. For example, raw action `review` returns the unchanged answer with `repair_reason: "review_not_repaired"`.
- `answer` is raw; `repaired_answer` is effective. Consumers must use `repaired_answer` to display the selected arm's final answer and `answer` only as baseline output.

### 4.5 Error responses and status codes

Live errors split into two categories:

1. **Validation/initialization errors raised before the pipeline `try` block** (mapped by this proposed HTTP contract):

| Status | When | Body (PROPOSED) |
|---|---|---|
| `400 Bad Request` | `question` missing, not a string, empty, or whitespace-only. | `{"error": {"code": "invalid_request", "message": "question must be a non-empty string"}}` |
| `400 Bad Request` | `arm` is not a string whose uppercase form is in `A`/`B`/`C`/`D`. | `{"error": {"code": "invalid_arm", "message": "Invalid arm '<NORMALIZED>'. Choose one of A, B, C or D."}}` |
| `501 Not Implemented` | `fixes` is non-null and non-empty. | `{"error": {"code": "custom_fixes_not_supported", "message": "Custom fixes are not implemented. Use arm A, B, C or D."}}` |
| `503 Service Unavailable` | Module-level `run_pipeline` called before `initialize_pipeline`. | `{"error": {"code": "pipeline_not_initialized", "message": "Pipeline is not initialized. Call initialize_pipeline(cfg, index_dir) at startup."}}` |

2. **Exceptions caught inside `LivePipeline.run_pipeline()`** (`src/live_pipeline.py:254-303`): the pipeline returns a dictionary with `status: "error"` rather than raising. The proposed HTTP mapping is `500 Internal Server Error` with that exact live error dictionary as the JSON body:

| Field | Error value |
|---|---|
| `status` | `"error"` |
| `source` | `"live"` |
| `question` | Echo input |
| `language` | Echo input |
| `arm` | Normalized arm |
| `answer` | `generation["answer"]` if baseline record was obtained, else `""` |
| `repaired_answer` | `""` |
| `abstained` | `false` |
| `verifier_action` | `"error"` |
| `verifier_reason` | `"<ExceptionType>: <message>"` |
| `retrieved_doc_ids` | `[str(x) for x in retrieval["context_doc_ids"] or []]` |
| `retrieved_documents` | `[]` |
| `citations` | `generation["valid_citations"] or []` |
| `latency_s` | Wall elapsed seconds (`float(elapsed)`), not recorded `timings.total_ms` |
| `repair_changed` | `false` |
| `repair_reason` | `"pipeline_error"` |
| `verifier_details` | Raw verifier output if verification completed before the exception, else `null` |

No `on_stage` callback values are returned over HTTP, and no `"error"` stage is emitted by the pipeline.

### 4.6 Database tables and relationships involved

**Database note:** Role 1 persists live runs and cached answers in `runs` and `answers` (`db/migrations/002_role1_runs_and_answers.sql`, with in-memory fallback). The pipeline itself uses in-memory `RAGPipeline` backed by:

| File-backed source | Role |
|---|---|
| `artifacts/index/index.faiss`, `chunks.jsonl`, `manifest.json` | Loaded by `RAGPipeline.from_config` at startup. |
| `models/bge-m3/*`, `models/llm/*` | Embedding and GGUF LLM models used at runtime. |
| `data/documents.jsonl` | Loaded by `build_verifier` for scope/support fact lookup (`rag.config.DOCUMENTS_PATH`). |

Query results are not persisted by `LivePipeline` or this contract.

### 4.7 Request IDs and QIDs

- The HTTP request has no `request_id` or `qid` field.
- `LivePipeline.run_pipeline` does not accept a `qid`; it resolves `resolved_language = detect_language(question, language)`, calls `self.rag.answer(question, language_label=resolved_language)` and `verifier.verify(..., language=resolved_language)`, so the baseline record's `qid` is `null`, and `verifier_details.qid` is also `null`. The response `language` remains the raw request echo, not the resolved label.
- The response has no top-level `qid` or `request_id`.
- `qid` is used in **offline** runs (`scripts/part_b/run_cases.py:88-93` passes `qid=case["case_id"]`) and appears as `records[].case_id`/verifier `qid` in evaluation artifacts. Do not treat those as HTTP request IDs. If a backend later adds request tracing headers/fields, they are separate from `qid` and require a contract change.

### 4.8 Example request and successful response

Request:

```http
POST /api/query HTTP/1.1
Host: example.local
Content-Type: application/json
Accept: application/json

{
  "question": "What is the return period for the VoltEdge X200 smartphone?",
  "language": "English",
  "arm": "D"
}
```

Response (`200 OK`, actual field values from a live arm D run; `retrieved_documents[].text` is truncated in this example for readability, and `verifier_details` is the historical `part_b_v1` output for the cited inputs; section 12 lists the additive current `part_b_v3` fields):

```json
{
  "status": "ok",
  "source": "live",
  "question": "What is the return period for the VoltEdge X200 smartphone?",
  "language": "English",
  "arm": "D",
  "answer": "9 days",
  "repaired_answer": "9 days",
  "abstained": false,
  "verifier_action": "pass",
  "verifier_reason": "action=accept; support: All required numeric/attribute claims match the evidence.; scope: Question entity/attribute is present in the evidence.",
  "retrieved_doc_ids": ["DOC-E01", "DOC-E01-TE", "DOC-E04", "DOC-H02", "DOC-E02"],
  "retrieved_documents": [
    {"doc_id": "DOC-E01", "text": "<full parent text of DOC-E01>"},
    {"doc_id": "DOC-E01-TE", "text": "<full parent text of DOC-E01-TE>"},
    {"doc_id": "DOC-E04", "text": "<full parent text of DOC-E04>"},
    {"doc_id": "DOC-H02", "text": "<full parent text of DOC-H02>"}
  ],
  "citations": ["DOC-E01", "DOC-E01-TE"],
  "latency_s": 107.8808,
  "repair_changed": false,
  "repair_reason": "not_flagged",
  "verifier_details": {
    "qid": null,
    "verifier_version": "part_b_v1",
    "verifier_type": "context_aware",
    "question": "What is the return period for the VoltEdge X200 smartphone?",
    "answer": "9 days",
    "format_warning": false,
    "answered_after_recovery": false,
    "intent": {
      "question": "What is the return period for the VoltEdge X200 smartphone?",
      "attributes": ["return"],
      "categories": [],
      "entities": [
        {
          "group": "DOC-E01",
          "doc_ids": ["DOC-E01", "DOC-E01-TE"],
          "aliases": ["voltedge x200 smartphone"],
          "label": "VoltEdge X200 Smartphone",
          "variant_conflict": false,
          "requested_tokens": []
        }
      ],
      "polarity_question": false,
      "quantity_question": true
    },
    "support": {
      "status": "supported",
      "detail": "All required numeric/attribute claims match the evidence.",
      "evidence": [
        {
          "entity": "VoltEdge X200 Smartphone",
          "attribute": "return",
          "claim": "9",
          "source": "9",
          "source_doc": "DOC-E01"
        }
      ]
    },
    "scope": {
      "status": "relevant",
      "detail": "Question entity/attribute is present in the evidence.",
      "evidence": ["DOC-E01", "DOC-E01-TE"]
    },
    "action": "accept",
    "flagged": false,
    "used_ground_truth": false
  }
}
```

Example error response for an invalid arm (`400 Bad Request`):

```json
{
  "error": {
    "code": "invalid_arm",
    "message": "Invalid arm 'E'. Choose one of A, B, C or D."
  }
}
```

---

## 5. `GET /api/runs`

### 5.1 Purpose and functionality

**Status: PROPOSED endpoint; reads existing file-backed baseline run artifacts.** No HTTP handler or run database exists.

Lists the baseline run artifacts produced by `scripts/part_b/run_cases.py` under `artifacts/part_b/<run_id>/`. Each listed run directory contains `run_config.json`, `run_summary.json`, and `answers.jsonl` (`run_cases.py:42-80`). This is the A baseline answer-generation run format used as input to `scripts/part_b/evaluate_arms.py`.

Out of scope for this endpoint contract:

- Evaluation directories (`eval_*` under `artifacts/part_b/`) — use `/api/compare`.
- `diagnosis_*` and `verifier_baseline_*` directories.
- The main-benchmark layout under `artifacts/runs/<run_id>/` (produced by `scripts/run_queries.py`, different `run_summary.json` field names such as `completed_queries`); not part of this contract.
- Live `POST /api/query` results; those are not persisted.

### 5.2 HTTP method and route

```
GET /api/runs
```

### 5.3 Request parameters

**Required:** none. **Optional:** none defined.

No filtering, pagination, or sorting parameters are defined. Proposed ordering: runs sorted by `finished_at` descending (ISO-8601 strings from `run_summary.json`).

### 5.4 Response JSON structure

Top-level: `{"runs": [Run, ...]}`. A run is included only when its directory contains all three files (`run_config.json`, `run_summary.json`, `answers.jsonl`).

Run fields (mapped from the two existing JSON files):

| Field | Type | Source | Meaning |
|---|---|---|---|
| `run_id` | string | `run_config.run_id` / `run_summary.run_id` | Run directory/file identifier. |
| `created_at` | string | `run_config.created_at` | ISO-8601 UTC creation time. |
| `finished_at` | string | `run_summary.finished_at` | ISO-8601 UTC completion time. |
| `cases_path` | string | `run_config.cases_path` | Absolute path to cases JSONL used for the run. |
| `cases_sha256` | string | `run_config.cases_sha256` | SHA-256 of the cases file. |
| `num_cases` | integer | `run_config.num_cases` | Number of cases in the run. (`run_summary.cases` has the same value and is not duplicated.) |
| `new_cases_this_invocation` | integer | `run_summary.new_cases_this_invocation` | Cases generated in the last invocation (supports resume). |
| `wall_seconds` | number (float) | `run_summary.wall_seconds` | Wall-clock seconds for the run loop (`scripts/part_b/run_cases.py:98-107`). |
| `answers_file` | string | `run_summary.answers_file` | Absolute path to the run's `answers.jsonl`. |
| `experiment` | object | `run_config.experiment` | Serialized `ExperimentConfig.to_dict()`: `experiment_name`, `embedding`, `chunking`, `retrieval`, `llm`. |
| `prompt_sha256` | string | `run_config.prompt_sha256` | SHA-256 of system/user prompt template pair. |
| `environment` | object | `run_config.environment` | `python`, `platform`, `cpu_count`. |
| `load_seconds` | number (float) | `run_config.load_seconds` | Model/index load time logged by `run_cases.py`. |

There is no stored per-run `status` field in `run_config.json` or `run_summary.json`; completion is implied by presence of `run_summary.json`/`finished_at`. The endpoint must not fabricate a status value.

### 5.5 Error responses and status codes

| Status | When | Body (PROPOSED) |
|---|---|---|
| `200 OK` | Runs directory scanned. Returns `{"runs": []}` if no qualifying run directories exist. | Success response. |
| `500 Internal Server Error` | A discovered run's files cannot be read/parsed, or required fields are missing. | `{"error": {"code": "runs_load_failed", "message": "<description>"}}` |

No `400`/`404` are defined because no parameters are accepted.

### 5.6 Database tables and relationships involved

**Database note:** Offline run listing reads file-backed sources (live suite runs are persisted by Role 1 in `runs`/`answers`):

| File-backed source | Role |
|---|---|
| `artifacts/part_b/<run_id>/run_config.json` | Run metadata/config: `run_id`, `created_at`, `cases_path`, `cases_sha256`, `num_cases`, `experiment`, `prompt_sha256`, `environment`, `load_seconds`. |
| `artifacts/part_b/<run_id>/run_summary.json` | Completion summary: `run_id`, `cases`, `new_cases_this_invocation`, `wall_seconds`, `answers_file`, `finished_at`. |
| `artifacts/part_b/<run_id>/answers.jsonl` | Per-case baseline answer records; each row is a `RAGPipeline.answer()` record with `qid`, `query`, `retrieval`, `generation`, `timings`, etc. Relationship: `answers[].qid == case_id` because `run_cases.py` passes `qid=case["case_id"]`. |

`/api/compare` `evaluation.json.answers_path` points to one of these `answers.jsonl` files.

### 5.7 Example request and successful response

Request:

```http
GET /api/runs HTTP/1.1
Host: example.local
Accept: application/json
```

Response (`200 OK`, actual values from `artifacts/part_b/part_b_heldout_A_baseline`):

```json
{
  "runs": [
    {
      "run_id": "part_b_heldout_A_baseline",
      "created_at": "2026-12-12T08:50:20.897+00:00",
      "finished_at": "2026-12-12T09:11:39.680+00:00",
      "cases_path": "data/part_b/heldout_cases.jsonl",
      "cases_sha256": "97ce4229bb4c576b5f0a68e168563ae9141b8e6ac74062c4598cc5cc5212ff2c",
      "num_cases": 90,
      "new_cases_this_invocation": 48,
      "wall_seconds": 1278.8,
      "answers_file": "artifacts/part_b/part_b_heldout_A_baseline/answers.jsonl",
      "experiment": {
        "experiment_name": "baseline_bge_m3_qwen3_4b",
        "embedding": {
          "model_name": "BAAI/bge-m3",
          "model_path": "models/bge-m3",
          "device": "cpu",
          "batch_size": 16,
          "max_seq_length": 512,
          "normalize_embeddings": true,
          "query_prefix": "",
          "document_prefix": ""
        },
        "chunking": {
          "chunk_size_chars": 450,
          "overlap_sentences": 1,
          "min_chunk_chars": 120
        },
        "retrieval": {
          "retrieve_chunk_k": 10,
          "top_docs": 5,
          "context_docs": 4
        },
        "llm": {
          "model_name": "unsloth/Qwen3-4B-Instruct-2507-GGUF",
          "model_file": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
          "model_path": "models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
          "n_ctx": 4096,
          "n_threads": 14,
          "n_batch": 256,
          "max_tokens": 300,
          "temperature": 0.0,
          "top_p": 1.0,
          "repeat_penalty": 1.05,
          "seed": 42,
          "chat_format": "chatml"
        }
      },
      "prompt_sha256": "15a25be22bef2adbf313e5717dae1996cb4d5c5bb3edabb13869cc51f7059134",
      "environment": {
        "python": "3.11.18 (main, Oct 26 2026, 18:19:35) [GCC 14.3.0]",
        "platform": "Linux-7.0.0-42-generic-x86_64-with-glibc2.43",
        "cpu_count": 16
      },
      "load_seconds": 5.8
    }
  ]
}
```

---

## 6. Cross-endpoint consistency notes

- **Implemented vs proposed:** `POST /api/query` wraps `LivePipeline.run_pipeline` (implemented in `backend/app/routers/query.py` via `LiveService`); `GET /api/runs` lists offline and live runs (`backend/app/routers/runs.py`); `GET /api/compare` reads file-backed evaluation artifacts (`backend/app/routers/compare.py`, defaulting to `eval_heldout_full_90`); `GET /api/fixes` is static metadata (`backend/app/routers/fixes.py`). All core HTTP endpoints are now implemented in `backend/app/routers/`.
- **Arm identifiers:** `"A"`, `"B"`, `"C"`, `"D"` are consistent across `/api/query`, `/api/fixes`, `/api/compare`, `evaluate_arms.py`, and `src/live_pipeline.py`. `/api/query` accepts case-insensitive arm strings, normalizes to uppercase, and returns uppercase `arm`.
- **Fixes is not a selector:** `/api/fixes` Fix `id`/`arm` values map to `arm` on `/api/query` (`POST`), not to the `fixes` request field. Non-empty `fixes` is rejected by `live_pipeline` with `NotImplementedError`; `/api/fixes` mirrors this in `custom_fixes`.
- **Fix status vs live result:** `/api/fixes` `status: "implemented"` describes code availability, not a live verification result. Per-request results are in `/api/query` fields `verifier_action`, `verifier_reason`, `abstained`, `repair_changed`, `repair_reason`, `verifier_details` (and `repair.reason` inside evaluation artifacts).
- **Verifier action mapping:** `/api/query` exposes live `verifier_action` (`pass`/`flag`/`not_checked`/`error`); `/api/fixes` lists raw verifier actions (`accept`, `review`, `flag_support`, `flag_scope`, plus `flag_language` for context-aware C/D); `/api/query` `verifier_details.action` carries the raw value. Mapping is: raw `accept` → live `pass`; raw `review`, `flag_support`, `flag_scope`, `flag_language` → live `flag`; arm A → `not_checked`; exception → `error`.
- **Raw vs effective answers:** `/api/query` exposes both `answer` (raw) and `repaired_answer` (effective); `/api/compare` summarizes effective arm outcomes and does not expose `base_answer` vs per-arm answers; source evaluation records distinguish `base_answer` and `arms[arm].answer` (see section 2.5).
- **Latency units:** `/api/query` `latency_s` and `/api/runs` `wall_seconds` are seconds (floats). Neither endpoint returns milliseconds. `/api/compare` does not expose latency.
- **Request IDs vs QIDs:** No HTTP endpoint defines `request_id` or `qid` request fields. `/api/query` returns `verifier_details.qid: null` because `live_pipeline` does not pass a `qid` to `RAGPipeline.answer`. Offline `/api/compare` and `/api/runs` artifacts use `case_id` / `qid` as described in sections 2.7 and 5.6.
- **Status/error handling:** `/api/query` preserves the live dictionary's `status: "ok"`/`"error"` values; validation exceptions are mapped to `400`/`501`/`503`, and caught pipeline exceptions (`status: "error"`) to `500` with the exact live error dict. `/api/compare`, `/api/runs`, and `/api/fixes` have only read/static errors (`400`/`404`/`500` as documented).
- **Database:** Role 1 persists live runs and cached answers via `db/migrations/002_role1_runs_and_answers.sql` (with in-memory fallback when PostgreSQL is unavailable). Compare, Fixes, Diagnose, and Report endpoints read file-backed JSON artifacts directly.


---

## 12. Role 3 upgrade notes (`part_b_v3`, language-matched-repair hardening)

- `verifier_details.verifier_version` is now `part_b_v3` for both wired verifiers; `verifier_details` keeps all v1 keys (`qid`, `question`, `answer`, `format_warning`, `intent`, `support`, `scope`, `action`, `flagged`, `used_ground_truth`) and adds `question_id`, `claim_results`, `language`, `language_check`, `answer_available`, `answer_recovered`, and intent fields including `unknown_model_tokens`. `language` is the canonical target language; `language_check` carries `status`/`detail`/`target_language`/`answer_language`.
- Wired `verifier_type` values remain `"support_only"` and `"context_aware"`; `verifier_v2.py` exposes compatibility aliases to the same v3 context-aware engine (`entity_claim` only when called explicitly).
- Context-aware verification may emit raw action `flag_language` when an otherwise supported/not-scope-flagged answer does not match the resolved target language. Support-only verification never emits scope or language flags. Action precedence is malformed `review` → abstention handling → scope → support → ambiguity/review → language. Live mapping collapses `flag_language` to `verifier_action: "flag"`; B/C gate it to `ABSTAIN_PHRASE`; D repairs it into the target language with `extractive_repair`/`polarity_repair` or safe-abstains.
- The request `language` hint is resolved by `LivePipeline` with `detect_language(question, language)`; the resolved canonical label is passed to `RAGPipeline.answer(language_label=...)` and `verifier.verify(language=...)` but is not added as a response field. Response/error `language` remains the raw request echo.
- Recognized labels (`English`, `Hindi`, `Telugu`, `Kannada`, `Tamil`, `Tanglish`, `Hinglish`) append an answer-language directive in `RAGPipeline` prompt construction; `None`/unknown labels leave the frozen prompt unchanged.
- Arm D repair reasons additionally include `conflicting_evidence`, `ambiguous_question`, `malformed_verifier_output` and `review_abstained`. Repair is hardened against malformed `verifier_out` containers (safe `ABSTAIN_PHRASE` + `malformed_verifier_output` rather than raising), and a `review` action no longer returns an unsafe non-abstaining answer unchanged: it abstains safely unless the answer already abstains (`review_not_repaired`).
- Repaired facts and yes/no answers are localized according to the question language (English, Hindi, Telugu, Kannada, Tamil, Tanglish, Hinglish); the canonical `ABSTAIN_PHRASE` remains English.
- `POST /api/query` validation and error dictionaries are unchanged; malformed generation/retrieval containers are normalized into valid list/string shapes before verification rather than surfacing as pipeline errors where possible.
- Evaluation artifacts gain additive language/entity-scoped metrics (`entity_scoped_correct`, `correct_with_language`, `language_diagnostics`, context-aware action counts); legacy `correct` and false-flag metrics remain present for compatibility.

---

## 13. Role 3 hybrid semantic upgrade (`part_b_v4_hybrid`)

- Legacy deterministic behavior and the 17-field live response/error contract are unchanged. `verifier_details.verifier_version` remains `part_b_v3` when no semantic engine is supplied (or semantic policy is `off`); hybrid runs report `part_b_v4_hybrid` with `semantic_version: "part_b_v4_hybrid_semantic"`.
- Additive live/execution fields may include `semantic_mode`, `semantic_policy`, `semantic_version`, `source`, `shared_baseline_s`, `pipeline_elapsed_s`, `repair_details`, `semantic_analysis`, `semantic_effect`, `atomic_claims` and `claim_complexity`; proposed HTTP endpoints must ignore or preserve these additively rather than treating them as required inputs.
- `verifier_details.semantic_analysis` carries `status`, `verdict`, `usable`, `valid`, `claims`, `rejected_claims`, `raw_response`, `model`, `backend`, `version`, `latency_ms`, `model_latency_ms`, `cache_hit` and `reason`. Semantic evidence is advisory except through the deterministic safety gates; deterministic contradictions/scope/language/malformed-output rules remain authoritative.
- No new HTTP endpoints are defined. `/api/fixes` remains static code metadata; hybrid availability is opt-in (`semantic_engine` / `semantic_mode`) and does not replace arms A–D or the deterministic `ExtractiveRepair` fallback. Additive repair reason values include `semantic_evidence_repair` (accepted evidence-constrained proposal) and explicit semantic rejection reasons (e.g. `repair_numeric_unit_unresolved`, `repair_not_supported:*`, `repair_language_mismatch:*`), all falling back to deterministic repair/abstention.
- Benchmark artifacts are file-backed: `artifacts/part_b_live/` holds completed live runs (`hybrid_shared_v1`: 480/480 records over 120 cases, all ok, manifest `complete`), and `artifacts/part_b_live_replay/` holds explicitly labeled frozen-answer replays. Replay manifests set `replay_only: true` and `generation_mode: "replay_frozen_live_answers"`; consumers must not present replay artifacts as new live generation results.

---

## 14. Role 2 Diagnose screen API extensions (implemented)

Implemented in `backend/app/routers/diagnose.py` to power the Diagnose screen (`/diagnose`) while keeping `GET /api/compare` unchanged (aggregate-only, no `records`, no filters). All responses return `source: "evaluation_artifact"` and read directly from stored file-backed artifacts.

- **`GET /api/suites`** — Lists the three benchmark suites (`baseline_50`, `adversarial_dev_30`, `adversarial_heldout_90`) and reports honest `available: true|false` based on whether `data/test_queries.jsonl`, `data/part_b/dev_cases.jsonl`, and `data/part_b/heldout_cases.jsonl` exist locally.
- **`GET /api/runs/{run_id}/summary?arm=A|B|C|D`** (accepts `run_id="latest"`) — Returns overall, `by_category`, and `by_language` accuracy with **Wilson 95% confidence intervals** (`wilson_95: {low, high}`) and `highlighted: true` for `Tamil` and `Romanized Tamil (Tanglish)`. Also returns additive fields:
  - `records_available` (`boolean`) — whether `evaluation.json` includes per-case `records`.
  - `matrix` (`object | null`) — exact `category -> language -> {total, correct, accuracy, wilson_95, case_ids}` computed from `records` (never guessed from marginal totals; `null` when `records` are missing).
- **`GET /api/cases`** — Optional query params: `evaluation_id`, `category`, `language`, `arm` (`A|B|C|D`, default `A`), `only_failures` (`bool`, default `false`). Returns filtered per-case rows from `evaluation.json.records`, preserving the raw `base_answer` vs effective `effective_answer` (`arms[arm].answer`) distinction, verifier actions, `repair_reason`, and `has_oracle` / `diagnosis_label`.
- **`GET /api/cases/{case_id}/diagnosis`** (optional `evaluation_id`) — Returns raw `original_answer` (`base_answer`), `oracle_answer` (from per-record fields or an optional sibling `diagnoses.json`/`diagnosis.json`), `diagnosis_label`, `explanation`, verifier checks (`support_only`, `context_aware`), `repair`, and `arms`. When no oracle replay exists for that case, it honestly returns `oracle_answer: null` and `diagnosis_label: "oracle_not_run"`.
- **`GET /api/diagnoses/baseline`** — Reads the newest `artifacts/part_b/diagnosis_*/diagnosis.json` oracle-replay file (the 6 baseline failures: `Q017`, `Q030`, `Q031`, `Q036`, `Q038`, `Q043`), returning `original_answer`, `oracle_answer`, `gold_answer`, `relevant_doc_ids`, `original_context_doc_ids`, `diagnosis_label` (`stage`), `oracle_corrected`, and `explanation`.
- **`GET /api/live-benchmarks/latest`** — Reads the newest `artifacts/part_b_live/<run_id>/summary.json` (currently `hybrid_shared_v1`, 480/480 live runs), returning per-arm `accuracy`, `correct_with_language_accuracy`, `abstention_rate`, `repair_success_rate`, semantic call/cache counts, and the derived offline `legacy_accuracy` / `legacy_repair_success_rate` comparison on the identical raw answers.
- **Default artifact & polarity guard (audit hardening):** `resolve_evaluation_path(..., "latest")` prefers `DEFAULT_EVALUATION_ID` (`eval_heldout_full_90`, 78.9% → 94.4%) over newer post-tuning regression runs unless an explicit `evaluation_id` is passed. `ExtractiveRepair.repair` now returns `repair_reason: "polarity_condition_abstain"` (with `ABSTAIN_PHRASE`) on yes/no questions containing conditions, negations, exclusions, or non-entity numbers; `LiveService` cache keys include `REPAIR_VERSION` and `VERIFIER_VERSION`.

---

## 15. Role 1 live endpoints (implemented)

`POST /api/query` and `GET /api/runs` are implemented as specified in sections 4 and 5 (`backend/app/routers/query.py`, `backend/app/routers/runs.py`, service in `backend/app/services/live_service.py`). Differences and additions, all additive:

- **Single worker.** Every `run_pipeline` call goes through one worker thread. `POST /api/query` waits for the job and returns the live dict; after `LIVE_QUERY_TIMEOUT_S` (default 900) it returns `504 query_timeout` with `error.job_id` so the client can poll.
- **Additive response fields on `/api/query`:** `cache_hit` (bool), `run_id` (the `runs.id` that produced the answer), `config_hash` (sha256 of the frozen `ExperimentConfig`, without machine paths, plus `semantic_mode`) and `resolved_language` (`detect_language(question, language)`, display only). The request's `language` is still echoed unchanged.
- **Cache.** Key = NFC-normalized, whitespace-collapsed question + language hint + arm + `config_hash`. Only `status: "ok"` results are cached, in memory and in `answers` (so the cache survives restarts when Postgres is up).
- **Input safety.** Control characters become spaces; BOM, lone surrogates and zero-width format characters other than ZWJ/ZWNJ are removed (ZWJ/ZWNJ matter in Indic scripts). The text is otherwise sent to the pipeline unchanged. New error: `400 question_too_long` over 2000 characters. A body that is not a JSON object returns `400 invalid_request`.
- **Semantic mode.** `LIVE_SEMANTIC_MODE` defaults to `deterministic`, which reproduces the frozen arms A–D. `hybrid` turns on the `part_b_v4_hybrid` semantic checks (extra LLM calls per question).
- **`GET /api/runs`** returns the contract's `runs` plus an additive `live_runs` list (live runs from memory and the `runs` table).
- **New endpoints:**
  - `POST /api/query/jobs` takes the same body as `/api/query` and returns `202` with a job (`job_id`, `run_id`, `status` queued/running/done/error, `stage`, `queue_position`, `result`, `error`). A cache hit returns `200` with `status: "done"`.
  - `GET /api/query/jobs/{job_id}` returns the job, or `404 job_not_found`. `stage` values come from `on_stage`: `loading_pipeline`, `retrieving_generating`, `verifying`, `repairing`, `complete`, plus `queued`/`error`.
  - `GET /api/query/status` returns pipeline loaded/loading/load error, semantic mode, config hash, whether the worker is busy, queued questions, active suite runs, cache size and whether persistence is on.
  - `POST /api/runs` takes `{suite_id, arm="A", limit=null, fixes=null}` and returns `202` with a live run. Errors: `400 invalid_suite`, `404 suite_not_available`, `400 invalid_arm`, `400 invalid_request` (bad `limit`), `501 custom_fixes_not_supported`. Only the question and `language_label` are read from the suite file, never gold answers. Suite cases run at a lower priority than single live questions.
  - `GET /api/runs/{run_id}` returns live run status, `progress`, `counts` (ok/error/abstained/flagged/cache_hits) and per-case `answers`, or `404 run_not_found`. `/api/runs/{run_id}/summary` is still Role 2's evaluation-artifact endpoint.
  - `POST /api/runs/{run_id}/cancel` stops the run after the current case (`status: "cancelled"`).
- **Database.** `runs` and `answers` are defined in `db/migrations/002_role1_runs_and_answers.sql`, and the backend applies that file idempotently on first use. Writes are best-effort (`LIVE_PERSIST=0` turns them off). `answers.source` is always `live`.
