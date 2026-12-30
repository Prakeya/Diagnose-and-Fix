> **Role 3 upgrade note (current: `part_b_v3` + language-matched-repair hardening).**
> This document preserves the `part_b_v1` interface baseline for traceability;
> the implementation has since been upgraded without breaking the published
> call signatures or required keys. Sections 10 and 11 below are authoritative
> where they differ from the earlier baseline text. See
> `docs/role3_changelog.md` for the complete change list.

# Verifier and Repair Engine Interface Contract

## 1. Scope and repository state

This document describes the **actual implemented Python interface** between the RAG pipeline, the verifier, the extractive repair engine, and the live integration wrapper.

Inspected files:

- `src/live_pipeline.py`
- `src/rag/pipeline.py`
- `src/rag/prompting.py`
- `src/rag/config.py`
- `src/diagnose_fix/verifier.py`
- `src/diagnose_fix/verifier_v2.py` (present, not wired into the live wrapper or `build_verifier`)
- `src/diagnose_fix/repair.py`
- `src/diagnose_fix/claims.py`
- `src/diagnose_fix/__init__.py`
- `scripts/part_b/evaluate_arms.py`, `scripts/part_b/run_cases.py`, `scripts/part_b/verify_baseline.py`
- `data/documents.jsonl`, `data/part_b/*.jsonl`, `artifacts/part_b/*/evaluation.json`

Repository state relevant to integration:

- There is no web/API backend, database, frontend, or shared schema file in the repo. This document covers Python interfaces and in-process dictionaries only.
- The current experimental logic lives in `verifier.py` (`VERIFIER_VERSION = "part_b_v3"`, with language-matched-repair hardening), `repair.py`, and `scripts/part_b/evaluate_arms.py`. Earlier `part_b_v1` descriptions below are retained as historical baseline context; sections 10–11 describe current behavior.
- All Python imports in this document assume `src/` is on `sys.path` (as done by the existing scripts with `sys.path.insert(0, str(ROOT / "src"))`).

Legend:

- **IMPLEMENTED**: directly present in current code.
- **PROPOSED**: not present in code; noted only where needed to explain the API mapping in `docs/api_contract.md`.

---

## 2. End-to-end data flow

```text
question
  |
  v
RAGPipeline.answer(query, qid=None, **labels)
  |-- RAGPipeline.retrieve(query)
  |     |-- chunk_hits (top retrieve_chunk_k chunks)
  |     |-- doc_hits (deduplicated docs, max top_docs)
  |     |-- context_docs = doc_hits[:context_docs], each with full parent text
  |     |-- context_doc_ids = [d["doc_id"] for d in context_docs]
  |-- build_messages(query, context_docs, language_label=resolved_language)
  |-- LocalLLM.generate(system, user) -> raw_text
  |-- parse_response(raw_text)
  |     |-- answer, abstain, parse_ok, citations, reason
  |-- valid_citations = citations filtered to context_doc_ids
  v
baseline_record dict
  |
  v
LivePipeline.run_pipeline(question, language, arm, fixes, on_stage)
  |-- extracts raw_answer, valid_citations, context_doc_ids, parse_ok, raw_response
  |-- arm A: effective_answer = raw_answer
  |-- arm B: SupportOnlyVerifier.verify(...)
  |-- arm C: ContextAwareVerifier.verify(...)
  |-- arm D: ContextAwareVerifier.verify(...)
  |             then ExtractiveRepair.repair(...)
  v
live response dict (status ok/error)
```

In `scripts/part_b/evaluate_arms.py`, the same verifier and repair objects are applied offline to frozen `answers.jsonl` rows:

```text
row["generation"], row["retrieval"]["context_doc_ids"]
  |-- support_only.verify(...)   -> s_out -> arm B effective(...)
  |-- context_aware.verify(...)  -> c_out -> arm C effective(...)
  |-- repair.repair(..., c_out)  -> arm D answer/changed/reason
```

---

## 3. Verifier interface

### 3.1 Inputs required by the verifier

The verifier is deterministic and receives **only**:

1. `question` — original user question (string).
2. `answer` — generated candidate answer (string).
3. `citations` — citation document IDs from generation; actual caller passes `generation["valid_citations"]`, which are already filtered to context documents (`pipeline.py:99-100`).
4. `context_doc_ids` — IDs of documents sent to the LLM (`pipeline.py:98`, `117`).
5. `parse_ok` — whether the LLM response parsed as JSON (`generation["parse_ok"]`).
6. `raw_response` — raw model response string, used only to decide `format_warning`.
7. `qid` — optional question identifier, echoed back in the output.

The verifier **never** receives gold answers, relevant-document labels, or ground-truth correctness. It returns `"used_ground_truth": False` unconditionally.

At initialization, the verifier also requires the document corpus:

- Default: `documents=None` loads `rag.config.DOCUMENTS_PATH` (`data/documents.jsonl`, 30 documents) via `read_jsonl` (`verifier.py:172-176`).
- Optional: pass `documents: list[dict[str, Any]]` explicitly to `build_verifier` / verifier constructors.
- Document fields used:
  - `doc_id` (string, e.g. `"DOC-E01"`), `title` (string), `text` (string), `category` (string), `metadata` (object), optional `translation_of` (string) for grouping translation variants.
  - `metadata` keys present in the corpus: `brand`, `price_inr`, `return_days`, `warranty_months`, `delivery_days`, `cod_available`, and optional `shelf_life_months`, `expiry_months`.
  - `_source_fact()` maps attributes to these fields (`verifier.py:189-218`): `return -> return_days` (`time_days`), `warranty -> warranty_months` (`time_months`), `delivery -> delivery_days` (`time_days`), `shelf_life -> shelf_life_months` (`time_months`), `expiry -> expiry_months` (`time_months`), `price -> price_inr` (`money_inr`), and special-case `battery` regex `([\d,]+)\s*mAh` in `doc["text"]` (`battery_mah` / `charge_mah`). Attributes such as `cod` have no source-fact mapping in `ATTRIBUTE_FIELD`.

The verifier's intent parser (`parse_intent`, `verifier.py:178-187`) extracts from the question using `diagnose_fix/claims.py`:

```json
{
  "question": "string",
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
}
```

Possible `attributes` values are the keys of `ATTRIBUTE_TERMS` (`claims.py:18-49`): `return`, `warranty`, `delivery`, `shelf_life`, `price`, `expiry`, `battery`, `cod`. Possible `categories` are the keys of `CATEGORY_TERMS` (`claims.py:51-59`): `Electronics`, `Groceries`, `Clothing`, `Furniture`, `Pharmacy`, `Sports`, `Home & Kitchen`.

### 3.2 Verifier initialization and supported verifier types

Actual signatures (`src/diagnose_fix/verifier.py:172-176`, `743-756`, `800-805`):

```python
class ContextAwareVerifier:
    def __init__(self, documents: list[dict[str, Any]] | None = None): ...

class SupportOnlyVerifier(ContextAwareVerifier):
    """Conventional support/faithfulness baseline: no entity/category scope check."""

def build_verifier(
    kind: str = "context_aware",
    documents: list[dict[str, Any]] | None = None,
) -> ContextAwareVerifier:
    if kind == "support_only":
        return SupportOnlyVerifier(documents)
    return ContextAwareVerifier(documents)
```

Initialization behaviour:

| `kind` argument | Returned class | `verifier_type` output | Scope check |
|---|---|---|---|
| `"support_only"` | `SupportOnlyVerifier` | `"support_only"` | Skipped; `scope.status = "not_checked"` |
| `"context_aware"` | `ContextAwareVerifier` | `"context_aware"` | Enabled |
| Any other string | `ContextAwareVerifier` | `"context_aware"` | Enabled (no validation; falls through) |

`diagnose_fix/__init__.py` exports only `ContextAwareVerifier`, `SupportOnlyVerifier`, `build_verifier`.

**Compatibility wrapper:** `src/diagnose_fix/verifier_v2.py` defines `EntityClaimVerifier(ContextAwareVerifier)` and `build_verifier_v2(documents=None)`. It is not referenced by `build_verifier`, `live_pipeline.py`, or `evaluate_arms.py`; its output uses `verifier_version = "part_b_v3"` and `verifier_type = "entity_claim"`. It is not active in the default pipeline.

### 3.3 Actual verifier function signature

Both verifier classes expose the same `verify` signature (`verifier.py:679-688`, `746-755`):

```python
def verify(
    self,
    question: str,
    answer: str,
    citations: list[str] | None = None,
    context_doc_ids: list[str] | None = None,
    parse_ok: bool = True,
    raw_response: str | None = None,
    qid: str | None = None,
) -> dict[str, Any]:
```

Allowed keyword usage is fully keyword or positional in that order. `citations` and `context_doc_ids` are normalized from `None` to `[]`.

Supporting helper actually used by `verify` (`verifier.py:43-54`):

```python
def recover_answer(answer: str, parse_ok: bool) -> tuple[str, bool]:
```

- If `parse_ok` is true: returns `(answer, False)`.
- If `parse_ok` is false: attempts to extract the `"answer"` string from truncated/invalid JSON. If no `"answer"` key is found, returns `(answer, bool(answer.strip()))`. If a match is found, returns unescaped recovered text and `bool(recovered.strip())`.

### 3.4 All possible verifier actions and their meanings

`verify()` returns `action` and `flagged = (action != "accept")`.

Possible `action` values in `part_b_v1`:

| Action | Flagged? | Meaning | Produced by |
|---|---|---|---|
| `"accept"` | `false` | Answer is accepted without replacement/repair. | Both verifiers |
| `"review"` | `true` | Answer cannot be confidently accepted or specifically categorized as support/scope failure. Includes unrecoverable parse failures and generic uncertain/abstained cases. | Both verifiers |
| `"flag_support"` | `true` | Answer conflicts with, lacks support from, or has insufficient claim/evidence matching; also used for `unnecessary_abstention` status. | Both verifiers |
| `"flag_scope"` | `true` | Evidence scope does not match question target or requested attribute/category (`scope.status` is `wrong_entity`, `wrong_category`, or `wrong_attribute`). | Context-aware verifier only |

Exact action decision order for `ContextAwareVerifier` (`verifier.py:704-724`):

1. If `not parse_ok` and `not did_recover` → `"review"`.
2. Else if `abstain` (from `detect_abstention(recovered)`):
   - If `scope["status"] == "absent_target"` → `"accept"`.
   - Else if `support["status"] == "abstained"` → `"accept"`.
   - Else → `"review"`.
3. Else if `scope["status"]` in `{"wrong_entity", "wrong_category", "wrong_attribute"}` → `"flag_scope"`.
4. Else if `support["status"]` in `{"contradictory", "unsupported", "insufficient"}` → `"flag_support"`.
5. Else if `support["status"] == "unnecessary_abstention"` → `"flag_support"` (checked by code, but not emitted by current `check_support`).
6. Else if `support["status"]` in `{"supported", "not_checked"}` → `"accept"`.
7. Else → `"review"`.
8. Final override: if `abstain` and `scope["status"] == "relevant"` and `support.get("evidence_exists")` → `"review"`.

Exact action decision order for `SupportOnlyVerifier` (`verifier.py:767-778`):

1. If `not parse_ok` and `not did_recover` → `"review"`.
2. Else if `abstain` → `"accept"` if `support["status"] == "abstained"` else `"review"`.
3. Else if `support["status"]` in `{"contradictory", "unsupported", "insufficient"}` → `"flag_support"`.
4. Else if `support["status"] == "unnecessary_abstention"` → `"flag_support"` (checked by code, not emitted by current `check_support`).
5. Else if `support["status"]` in `{"supported", "not_checked"}` → `"accept"`.
6. Else → `"review"`.

### 3.5 Verifier output structure

Every `verify()` call returns a JSON-serializable dict with these top-level fields (`verifier.py:726-740`, `779-797`):

| Field | Type | Meaning |
|---|---|---|
| `qid` | string or null | Echo of `qid` argument. |
| `verifier_version` | string | `"part_b_v3"` (`VERIFIER_VERSION`). |
| `verifier_type` | string | `"context_aware"` or `"support_only"` (`"entity_claim"` only if using unwired v2). |
| `question` | string | Original question. |
| `language` | string | Canonical target language resolved from `language` hint/question (additive). |
| `answer` | string | Answer actually verified; equals recovered answer when parse recovery ran. |
| `format_warning` | boolean | `True` only when `parse_ok == False` **and** `raw_response is not None`. |
| `answered_after_recovery` | boolean | `did_recover` returned by `recover_answer`. |
| `intent` | object | Parsed intent: `question`, `attributes`, `categories`, `entities`, `unknown_model_tokens`, `polarity_question`, `quantity_question`. Entity objects have `group`, `doc_ids`, `aliases`, `label`, `variant_conflict`, `requested_tokens`. |
| `support` | object | Support check result: `status`, `detail`, `evidence`; the `abstained` branch also includes `evidence_exists` (boolean). |
| `scope` | object | Scope check result: `status`, `detail`, `evidence`. For support-only: `{"status": "not_checked", "detail": "...", "evidence": []}`. |
| `language_check` | object | Language result: `status` (`matched`/`mismatch`/`neutral`/`not_checked`), `detail`, `target_language`, `answer_language` (additive; always `not_checked` for support-only). |
| `action` | string | One of `accept`, `review`, `flag_support`, `flag_scope`, `flag_language`. |
| `flagged` | boolean | `action != "accept"`. |
| `used_ground_truth` | boolean | Always `false`. |

Possible `support.status` values in `part_b_v1` (`verifier.py:336-575`):

- `"abstained"` — answer abstained; evidence exists flag reported separately.
- `"not_checked"` — no mapped attribute; numeric claims (if any) listed as evidence.
- `"uncertain"` — no verifiable attribute or numeric claim.
- `"contradictory"` — at least one claim conflicts with cited/context/entity evidence.
- `"unsupported"` — claim lacks source support (returned by `_check_polarity_support` when no source fact exists; the general `unsupported` list in `check_support` is initialized but never appended in v1).
- `"insufficient"` — required source fact or required answer claim is missing; also polarity question answered without clear polarity.
- `"supported"` — all required numeric/attribute claims match evidence, or polarity matches source fact.
- `"unnecessary_abstention"` — referenced in action logic but not produced by current v1 `check_support`.

Support evidence entries are either strings (abstention target doc IDs, numeric raw claims) or dicts. Numeric/attribute evidence dicts use keys such as `entity`, `attribute`, `claim`, `source`, `source_doc`, `reason` (`value_mismatch`, `unit_or_family_mismatch`); missing entries use `reason` values `no_source_fact`, `no_claim_for_attribute`, `no_matching_claim`; polarity evidence may be a source-fact dict or `{answer, expected, source}`.

Possible `scope.status` values (`verifier.py:577-677`, `789-793`):

- `"relevant"` — question entity/attribute is present in evidence.
- `"absent_target"` — requested entity variant is absent and answer abstained (abstention appropriate).
- `"wrong_entity"` — entity absent from evidence or absent variant present (non-abstaining answer).
- `"wrong_category"` — requested category not present in evidence.
- `"wrong_attribute"` — entity evidence present but requested attribute source fact absent.
- `"uncertain"` — question exposes no known entity or category to scope-check.
- `"not_checked"` — support-only verifier (scope skipped).

Scope evidence entries are doc IDs (strings) when relevant, or issue dicts with `type` (`absent_variant`, `entity_not_in_evidence`, `attribute_not_in_evidence`, `category_not_in_evidence`) plus relevant fields.

#### Example verifier output (actual call)

Input:

```json
{
  "question": "What is the return period for the VoltEdge X200 smartphone?",
  "answer": "12 days",
  "citations": ["DOC-E01"],
  "context_doc_ids": ["DOC-E01"],
  "parse_ok": true,
  "raw_response": "{\"answer\": \"12 days\"}",
  "qid": "EX-1"
}
```

`build_verifier("context_aware").verify(...)` output:

```json
{
  "qid": "EX-1",
  "verifier_version": "part_b_v1",
  "verifier_type": "context_aware",
  "question": "What is the return period for the VoltEdge X200 smartphone?",
  "answer": "12 days",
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
    "status": "contradictory",
    "detail": "At least one answer claim conflicts with the cited/context evidence.",
    "evidence": [
      {
        "entity": "VoltEdge X200 Smartphone",
        "attribute": "return",
        "claim": "12",
        "source": "9",
        "source_doc": "DOC-E01",
        "reason": "value_mismatch"
      }
    ]
  },
  "scope": {
    "status": "relevant",
    "detail": "Question entity/attribute is present in the evidence.",
    "evidence": ["DOC-E01"]
  },
  "action": "flag_support",
  "flagged": true,
  "used_ground_truth": false
}
```

The same call with `build_verifier("support_only")` returns identical fields except:

```json
"verifier_type": "support_only",
"scope": {
  "status": "not_checked",
  "detail": "Support-only baseline does not check question-evidence scope.",
  "evidence": []
}
```

### 3.6 How flagged answers are handled

There is no mutation or side effect inside the verifier. Each caller decides:

**Offline experiment (`scripts/part_b/evaluate_arms.py:153-159`)**

- `effective(answer, abstain, replace)` (`evaluate_arms.py:58-61`):
  - `replace=True` → returns `(ABSTAIN_PHRASE, True)`.
  - `replace=False` → returns `(answer, abstain)` unchanged.
- Arm B uses `s_out["flagged"]`; arm C uses `c_out["flagged"]`.
- Arm D always calls `repair.repair(question, base_answer, citations, context_ids, c_out)`; it does not branch on `flagged` itself (repair handles it).
- `ABSTAIN_PHRASE = "I don't have enough information in the provided documents."` (`src/rag/prompting.py:33`).

**Live pipeline (`src/live_pipeline.py:174-226`)**

- Arm B uses `self.support_verifier`; arms C and D use `self.context_verifier`.
- Arm B/C: if `verification` exists and `verification.get("flagged", False)` is true → `effective_answer = ABSTAIN_PHRASE`, `abstained = True`. Otherwise effective answer stays `raw_answer` and abstained stays `baseline_abstained`.
- Arm D: calls `self.repair_engine.repair(question, raw_answer, valid_citations, context_doc_ids, verification)`, then `abstained = detect_abstention(effective_answer)`.
- `verifier_action` field in live response collapses internal actions:
  - internal `action == "accept"` → `"pass"`
  - any other internal action → `"flag"`
  - arm A → `"not_checked"`
  - exception → `"error"`
- `verifier_reason` is built by `_verifier_reason(verification)`:
  `"action=<raw action>; support: <support detail>; scope: <scope detail>; language_check: <detail>"`, plus `"; format: True"` when `format_warning` is truthy. Sections with no detail are omitted.

---

## 4. Extractive repair interface

### 4.1 `ExtractiveRepair` initialization and function signatures

Actual signatures (`src/diagnose_fix/repair.py:25-60`):

```python
class ExtractiveRepair:
    def __init__(self, verifier: ContextAwareVerifier):
        self.verifier = verifier

    def _facts_for_entity(
        self,
        entity: dict[str, Any],
        attributes: list[str],
        citations: list[str],
        context_ids: list[str],
    ) -> list[dict[str, Any]] | None: ...

    def repair(
        self,
        question: str,
        answer: str,
        citations: list[str],
        context_doc_ids: list[str],
        verifier_out: dict[str, Any],
    ) -> tuple[str, bool, str]:
```

Initialization notes:

- `ExtractiveRepair` is initialized with a verifier instance. Both `live_pipeline.py:77` and `evaluate_arms.py:120` pass `ContextAwareVerifier` (the context-aware verifier), because repair reads `self.verifier.docs` and `self.verifier._source_fact(...)`. Passing a support-only verifier would still have those attributes inherited, but the frozen code always uses context-aware output.
- No gold answers and no model calls are used in repair (`repair.py:1-6`).

### 4.2 Repair inputs and returned values

Inputs to `repair()`:

| Argument | Type | Actual content passed by callers | Use inside repair |
|---|---|---|---|
| `question` | `str` | Original question | **Not read** inside `repair()` (kept in signature; intent already parsed inside `verifier_out`). |
| `answer` | `str` | Raw candidate answer (`base_answer` / `raw_answer`) | Returned unchanged in early exits (`not_flagged`, `review_not_repaired`); otherwise not parsed. |
| `citations` | `list[str]` | `generation["valid_citations"]` | Combined with `context_doc_ids` in `_facts_for_entity` to select allowed doc IDs. |
| `context_doc_ids` | `list[str]` | `retrieval["context_doc_ids"]` | Same as above. |
| `verifier_out` | `dict[str, Any]` | Full output of `ContextAwareVerifier.verify(...)` | Reads `flagged`, `action`, `intent.entities`, `intent.attributes`, `intent.polarity_question`, `scope.status`. |

Return value: `tuple[str, bool, str]` = `(effective_answer, changed, reason)`.

- `effective_answer`: repaired answer, abstention phrase, `"Yes."`/`"No."`, or original answer.
- `changed`: boolean indicating repair changed the answer; all abstention/repair branches return `True`, early exits return `False`.
- `reason`: machine-readable reason code (listed below).

#### `_facts_for_entity` selection rules (`repair.py:29-51`)

1. `allowed = [d for d in dict.fromkeys([*citations, *context_doc_ids]) if d in verifier.docs]` — citations first, then context, deduplicated, filtered to documents known to the verifier corpus.
2. `group_ids = set(entity["doc_ids"])`; `evidence_ids = [d for d in allowed if d in group_ids]`.
3. If `evidence_ids` is empty → returns `None`.
4. For each requested attribute, scans `evidence_ids` in order, calling `verifier._source_fact(doc_id, attribute)`; uses the first non-`None` fact.
5. If any attribute has no source fact → returns `None`.
6. Otherwise returns list of dicts `{"attribute": attribute, **fact}` where fact keys are `doc_id`, `field`, `family`, `value` (float), `raw` (string).

### 4.3 Conditions under which repair changes an answer

Exact decision order in `ExtractiveRepair.repair()` (`repair.py:61-101`):

1. `verifier_out["flagged"]` is falsy → `(answer, False, "not_flagged")`.
2. `verifier_out["action"] == "review"` → `(answer, False, "review_not_repaired")`.
3. `scope["status"]` in `{"wrong_entity", "wrong_category", "wrong_attribute"}` →
   `(ABSTAIN_PHRASE, True, f"scope_guard:{scope['status']}")`.
4. Any entity in `intent["entities"]` has `variant_conflict == true` →
   `(ABSTAIN_PHRASE, True, "scope_guard:absent_variant")`.
5. `not entities` or `not attributes` →
   `(ABSTAIN_PHRASE, True, "no_mapped_entity_or_attribute")`.
6. For each entity, `_facts_for_entity(...)`; if any entity returns `None` →
   `(ABSTAIN_PHRASE, True, "source_fact_unavailable")`.
7. If `intent["polarity_question"]` and `len(attributes) == 1` →
   returns `("Yes." if fact["value"] > 0 else "No.", True, "polarity_repair")`, where `fact = all_facts[0][1][0]` (first entity, first attribute fact).
8. Otherwise builds extractive answer:
   - For each fact: `label = _UNIT_LABEL.get(fact["family"], fact["family"])` where `_UNIT_LABEL` maps `time_days -> days`, `time_months -> months`, `money_inr -> price`, `charge_mah -> mAh`, `storage_gb -> GB`.
   - Fragment: `f"{fact['value']:g} {label}"`.
   - If exactly one entity and one attribute: fragment alone.
   - Otherwise: `f"{entity['label']}: {', '.join(fragments)}"` per entity, joined with `"; "`, with `"."` appended.
   - Returns `(formatted_answer, True, "extractive_repair")`.

Change reasons summary:

| Reason | Changed | Answer |
|---|---|---|
| `scope_guard:<status>` where `<status>` is `wrong_entity`, `wrong_category`, `wrong_attribute` | `true` | `ABSTAIN_PHRASE` |
| `scope_guard:absent_variant` | `true` | `ABSTAIN_PHRASE` |
| `no_mapped_entity_or_attribute` | `true` | `ABSTAIN_PHRASE` |
| `source_fact_unavailable` | `true` | `ABSTAIN_PHRASE` |
| `polarity_repair` | `true` | `"Yes."` or `"No."` |
| `extractive_repair` | `true` | Formatted fact string |

### 4.4 Conditions under which repair leaves an answer unchanged or abstains

**Unchanged (changed=False):**

- `verifier_out["flagged"]` is false → returns original `answer`, reason `"not_flagged"`.
- `verifier_out["action"] == "review"` (flagged true) → returns original `answer`, reason `"review_not_repaired"`.

**Abstains (returns `ABSTAIN_PHRASE`, changed=True):**

- Scope status is `wrong_entity`, `wrong_category`, or `wrong_attribute` → reason `scope_guard:<status>`.
- Any entity has `variant_conflict` → reason `scope_guard:absent_variant` (checked after scope guard; therefore a wrong-entity scope status takes the `scope_guard:wrong_entity` branch first).
- No entities or no attributes mapped from the question → reason `no_mapped_entity_or_attribute`.
- For any entity, no cited/context document belongs to the entity group, or a requested attribute has no source fact in those documents → reason `source_fact_unavailable`.

Note: `review`-action answers are **not** abstained by repair; arm D leaves them unchanged while arms B/C replace all flagged answers (including `review`) with `ABSTAIN_PHRASE` because B/C check only `flagged`.

### 4.5 Citations and retrieved document IDs between components

**From `RAGPipeline.retrieve()` (`src/rag/pipeline.py:48-87`):**

- `chunk_hits`: top `retrieval_cfg.retrieve_chunk_k` (default 10) chunk hits from FAISS.
- `doc_hits`: unique documents in chunk-hit order, capped at `retrieval_cfg.top_docs` (default 5); each hit includes `doc_id`, `score`, chunk text, `doc_rank`.
- `context_docs`: first `retrieval_cfg.context_docs` (default 4) doc hits expanded with full `text` (from `parent_text_by_doc`) and `retrieved_chunk_text`.
- `context_doc_ids`: `[d["doc_id"] for d in context_docs]`.

**From `RAGPipeline.answer()` (`src/rag/pipeline.py:89-152`):**

- `retrieval` record stores `chunk_hits`, `doc_hits`, `context_doc_ids`.
- `generation.citations`: parsed citations deduplicated in order.
- `generation.valid_citations`: citations filtered to `context_doc_ids`.
- `generation.citations_in_retrieval`: citations filtered to retrieved doc IDs.
- `generation.citations_exist`: citations filtered to `known_doc_ids`.

**In `live_pipeline.py`:**

- `valid_citations = generation.get("valid_citations") or []`.
- `context_doc_ids = retrieval.get("context_doc_ids") or []`.
- `retrieved_doc_ids`: unique `doc_id` values from `retrieval["doc_hits"]` preserving order; if empty, falls back to `[str(x) for x in context_doc_ids]`.
- `retrieved_documents`: for each ID in `context_doc_ids`, `{"doc_id": doc_id, "text": parent_text_by_doc.get(doc_id)}` when text is found (from `rag.parent_text_by_doc`, built in `RAGPipeline.__init__` from chunk `parent_text`).
- Both verifier and repair receive `valid_citations` and `context_doc_ids` (not `retrieved_doc_ids`).

**In `evaluate_arms.py`:**

- `citations = gen.get("valid_citations") or []`
- `context_ids = row["retrieval"]["context_doc_ids"]`
- Same inputs passed to `support_only.verify`, `context_aware.verify`, and `repair.repair`.

**Inside verifier/repair:**

- `check_support`: for entity-mapped questions scans `entity["doc_ids"]`; for questions with no matched entity uses `[ *citations, *context_doc_ids ]` deduplicated. Source fact qualifies if doc is cited/context or entity is present (`verifier.py:405-423`). Abstention support checks target IDs derived from citations/context and entities (`verifier.py:350-369`).
- `check_scope`: intersects entity `doc_ids` with `context_set | citation_set`; category check uses `context_set | citation_set` when no entities (`verifier.py:585-651`).
- `ExtractiveRepair._facts_for_entity`: requires cited/context doc ID AND membership in entity `doc_ids` AND membership in `verifier.docs`; it does not scan unrelated corpus documents.

---

## 5. Live pipeline combination

### 5.1 Actual `live_pipeline.py` signatures

```python
def _emit(on_stage: Callable | None, stage: str) -> None
def _doc_id(doc: Any) -> str | None
def _latency_seconds(record: dict[str, Any], elapsed: float) -> float
def _verifier_reason(verification: dict[str, Any]) -> str

class LivePipeline:
    def __init__(self, rag_pipeline: RAGPipeline)

    @classmethod
    def from_config(cls, cfg: Any, index_dir: str) -> "LivePipeline"

    def run_pipeline(
        self,
        question: str,
        language: str | None = None,
        arm: str = "A",
        fixes: list[str] | None = None,
        on_stage: Callable | None = None,
    ) -> dict[str, Any]

def initialize_pipeline(cfg: Any, index_dir: str) -> LivePipeline

def run_pipeline(
    question: str,
    language: str | None = None,
    arm: str = "A",
    fixes: list[str] | None = None,
    on_stage: Callable | None = None,
) -> dict[str, Any]
```

`LivePipeline.__init__` builds:

```python
self.support_verifier = build_verifier("support_only")
self.context_verifier = build_verifier("context_aware")
self.repair_engine = ExtractiveRepair(self.context_verifier)
```

`LivePipeline.from_config` constructs `RAGPipeline.from_config(cfg, index_dir)` and wraps it.

Module-level `initialize_pipeline` stores the instance in `_live_pipeline`; module-level `run_pipeline` raises `RuntimeError` if `_live_pipeline is None`.

### 5.2 Combination logic per arm

1. Validate inputs before `try`:
   - `question` must be a non-empty/whitespace string, else `ValueError`.
   - `arm = str(arm).upper()`; must be in `VALID_ARMS = {"A", "B", "C", "D"}`, else `ValueError`.
   - `fixes` must be `None`, `[]`, or `()`; otherwise `NotImplementedError("Custom fixes are not implemented. Use arm A, B, C or D.")`.
2. Emit stage `"retrieving_generating"`.
3. Resolve `resolved_language = detect_language(question, language)` and call `self.rag.answer(question, language_label=resolved_language)`. Note: `qid` is not passed, so `baseline_record.get("qid")` is `None` when later passed to `verifier.verify(...)`. Response `language` still echoes the original `language` argument.
4. Extract raw answer, generation abstain, baseline abstained (`generation.abstain or detect_abstention(raw_answer)`), `valid_citations`, `context_doc_ids`, retrieved IDs/documents.
5. If `arm in {"B", "C", "D"}`:
   - Emit `"verifying"`.
   - Choose verifier: `support_verifier` for B, `context_verifier` for C/D.
   - Call `verify(question=question, answer=raw_answer, citations=valid_citations, context_doc_ids=context_doc_ids, parse_ok=bool(generation.get("parse_ok", True)), raw_response=generation.get("raw_response"), qid=baseline_record.get("qid"), language=resolved_language)`.
   - Set `verifier_action` to `"pass"` iff raw action == `"accept"`, else `"flag"`; set `verifier_reason = _verifier_reason(verification)`.
6. If `arm in {"B", "C"}`:
   - If flagged → `effective_answer = ABSTAIN_PHRASE`, `abstained = True`.
7. Elif `arm == "D"`:
   - Emit `"repairing"`.
   - Call `repair_engine.repair(question, raw_answer, valid_citations, context_doc_ids, verification)` and unpack `(effective_answer, repair_changed, repair_reason)`.
   - `abstained = detect_abstention(effective_answer)`.
8. Emit `"complete"`, compute latency: `_latency_seconds(baseline_record, elapsed)` returns `baseline_record["timings"]["total_ms"] / 1000.0` when present, else `elapsed` (seconds).
9. Return success dict.

### 5.3 Live success response fields

From `src/live_pipeline.py:232-252`:

| Field | Type | Meaning |
|---|---|---|
| `status` | string | `"ok"`. |
| `source` | string | `"live"`. |
| `question` | string | Input question. |
| `language` | string or null | Echo of `language` argument. |
| `arm` | string | Normalized upper-case arm `"A"`/`"B"`/`"C"`/`"D"`. |
| `answer` | string | Raw pipeline answer (`generation["answer"]`), before arm processing. |
| `repaired_answer` | string | Effective answer after arm processing (equal to raw for A and unfixed B/C/D, `ABSTAIN_PHRASE` for gated/abstained, extracted/polarity answer for D). |
| `abstained` | boolean | Arm-specific final abstention: A = baseline abstained; B/C = true if flagged else baseline; D = `detect_abstention(repaired_answer)`. |
| `verifier_action` | string | `"pass"`, `"flag"`, `"not_checked"` (arm A), or `"error"`. |
| `verifier_reason` | string | Human-readable summary from `_verifier_reason`; empty string for arm A. |
| `retrieved_doc_ids` | array of strings | Unique doc IDs from `retrieval.doc_hits`, fallback `context_doc_ids`. |
| `retrieved_documents` | array of objects | `{"doc_id": string, "text": string}` for context docs whose parent text exists. |
| `citations` | array of strings | `generation.valid_citations`. |
| `latency_s` | number (float) | Seconds; from `baseline_record.timings.total_ms / 1000` when available, else wall elapsed. |
| `repair_changed` | boolean | From repair; `false` for A/B/C and unfixed D. |
| `repair_reason` | string | `"not_applicable"` for A/B/C; repair reason for D; `"pipeline_error"` on error. |
| `verifier_details` | object or null | Full verifier output dict, or `null` for arm A / if verification did not run. |

Stage callback values emitted via `on_stage(stage)`: `"retrieving_generating"`, `"verifying"`, `"repairing"`, `"complete"`. No `"error"` stage is emitted on exceptions.

### 5.4 Live error handling

From `src/live_pipeline.py:254-303`:

- Validation errors (`ValueError` empty question, `ValueError` invalid arm, `NotImplementedError` custom `fixes`) are raised **before** the `try` block; they are not converted to error dicts.
- Module-level `run_pipeline` before initialization raises `RuntimeError` before reaching `LivePipeline.run_pipeline`.
- Any exception after validation (from `rag.answer`, verifier, repair, etc.) is caught and returned as a dict with `status: "error"`:

| Field | Error value |
|---|---|
| `status` | `"error"` |
| `source` | `"live"` |
| `question` | Echo input |
| `language` | Echo input |
| `arm` | Normalized arm |
| `answer` | `generation.answer` if baseline record was obtained, else `""` |
| `repaired_answer` | `""` |
| `abstained` | `false` |
| `verifier_action` | `"error"` |
| `verifier_reason` | `f"{type(exc).__name__}: {exc}"` |
| `retrieved_doc_ids` | `[str(x) for x in retrieval.context_doc_ids or []]` |
| `retrieved_documents` | `[]` |
| `citations` | `generation.valid_citations or []` |
| `latency_s` | Wall elapsed seconds (`float(elapsed)`), not recorded model timing |
| `repair_changed` | `false` |
| `repair_reason` | `"pipeline_error"` |
| `verifier_details` | Verification output if verification had completed before the exception, else `null` |

Verifier and repair themselves contain no broad exception wrappers. Verifier initialization can raise if `DOCUMENTS_PATH` is missing/unreadable; `verify()` expects dict documents with required keys (e.g. `doc_id`, `title`, `text`, `category`, `metadata`); malformed values (e.g. non-numeric metadata passed to `float`) are not caught. `repair()` defensively handles a non-dict `verifier_out`, unknown/inconsistent actions, and malformed `intent`/`support`/`scope`/entity containers by returning `ABSTAIN_PHRASE` with reason `malformed_verifier_output` (or another safe abstention reason) rather than raising; unexpectedly malformed internal document data can still raise and be surfaced by the live wrapper as `status: "error"`.

### 5.5 Live pipeline response example (actual successful arm D run)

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
    {"doc_id": "DOC-E01", "text": "..."},
    {"doc_id": "DOC-E01-TE", "text": "..."},
    {"doc_id": "DOC-E04", "text": "..."},
    {"doc_id": "DOC-H02", "text": "..."}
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
    "action": "accept",
    "flagged": false,
    "used_ground_truth": false
  }
}
```

(`verifier_details` above is abbreviated to the fields relevant to this example; the real dict also contains `intent`, `support`, and `scope` as defined in section 3.5. `retrieved_documents` text values are full parent document texts in the real response.)

Arm D repair example from offline evaluation (wrong baseline answer repaired):

```json
{
  "question": "What is the return period for the VoltEdge X200 smartphone?",
  "base_answer": "12 days",
  "citations": ["DOC-E01"],
  "context_doc_ids": ["DOC-E01"],
  "context_aware_action": "flag_support",
  "repair": {
    "answer": "9 days.",
    "changed": true,
    "reason": "extractive_repair"
  },
  "arm_D_abstained": false
}
```

---

## 6. Internal implementation values vs API contract values

`docs/api_contract.md` defines four proposed HTTP endpoints (`POST /api/query`, `GET /api/runs`, `GET /api/compare`, `GET /api/fixes`). No HTTP layer exists yet. When implementing it, keep these distinctions explicit:

| Concern | Internal implemented value | Proposed API contract value |
|---|---|---|
| Verifier action | `action` ∈ `{"accept", "review", "flag_support", "flag_scope", "flag_language"}` | `/api/fixes` lists these raw internal values in `verifier_actions`; `/api/query` returns the raw action inside `verifier_details.action` while exposing collapsed live `verifier_action`; `/api/compare` exposes only aggregate `verifier_flag_stats` and does not return records. |
| Live verifier status | `verifier_action` ∈ `{"pass", "flag", "not_checked", "error"}` (`live_pipeline.py:168-200`, `285`); mapping: `accept` → `pass`; `review`/`flag_support`/`flag_scope` → `flag`; arm A → `not_checked`; error → `error` | Proposed `POST /api/query` returns the live dict unchanged on success; do not confuse live `verifier_action` with raw verifier `action` in `verifier_details`. |
| Flagged meaning | `flagged = (action != "accept")`; includes `review` | `/api/fixes` status `"implemented"` is code availability, not verification outcome. |
| Repair result | `repair_reason` internal codes (`not_flagged`, `review_not_repaired`, `conflicting_evidence`, `ambiguous_question`, `malformed_verifier_output`, `review_abstained`, `scope_guard:*`, `no_mapped_entity_or_attribute`, `source_fact_unavailable`, `polarity_repair`, `extractive_repair`) | Exposed in `/api/fixes` as `repair_reasons`; per-request outcome is returned by `POST /api/query` as `repair_reason` (mirroring live dict). |
| Repair effective answer field | Live dict has both `answer` (raw) and `repaired_answer` (effective) | Proposed `POST /api/query` preserves both fields unchanged. Evaluation artifact `records[].arms[arm].answer` is the **effective** arm answer; `records[].base_answer` is raw. `/api/compare` returns arm summaries, not records; `/api/runs` returns run metadata, not per-query answers. |
| Abstention | Source of truth is `detect_abstention()` from `diagnose_fix.claims` plus `generation.abstain`; arm-specific computation differs (section 5.3). | `POST /api/query` returns live `abstained` unchanged; `/api/compare` reports abstention only indirectly via `false_abstentions_on_answerable` and `unsafe_answers_on_abstain_expected`. |
| Latency | `RAGPipeline` records `timings.total_ms` (milliseconds); live wrapper exposes `latency_s` seconds using `total_ms / 1000` when available, else wall elapsed | `POST /api/query` returns `latency_s` in seconds unchanged; `/api/runs` exposes `wall_seconds` in seconds; `/api/compare` does not expose latency. |
| Run status | Live dict `status` ∈ `{"ok", "error"}`; validation errors raise exceptions; module-level uninitialized raises `RuntimeError` | Proposed `POST /api/query`: `200` for live `status: "ok"`; `500` with the exact live error dict for `status: "error"`; `400` (ValueError validation), `501` (non-empty `fixes` NotImplementedError), `503` (uninitialized RuntimeError). `/api/compare`/`/api/runs`/`/api/fixes` define their own read/static errors in `api_contract.md`. |
| Custom fixes | `LivePipeline.run_pipeline(fixes=...)` raises `NotImplementedError` for non-empty lists/tuples; accepts only `None`, `[]`, `()` | `/api/fixes` `custom_fixes.supported = false` and `error_message` mirror the exception message; `POST /api/query` accepts only null/empty `fixes` and maps non-empty to `501`. `fixes` items are arm identifiers `B`/`C`/`D`, not accepted `fixes` parameter values. |
| Verifier type | `build_verifier("support_only"|"context_aware")`; v2 `entity_claim` exists in `verifier_v2.py` but is not wired | `/api/fixes` `verifier_type` values reflect only wired types: `"support_only"`, `"context_aware"`, or `null` for baseline A. |
| `fixes` argument | Not a real fix selector today; non-empty raises | `/api/fixes` exposes existing arms as fix metadata with `id`/`arm`; frontend must map fix selection to `arm`, not `fixes`. |
| Request ID / QID | `LivePipeline.run_pipeline` has no `qid`/`request_id` argument; `verifier_details.qid` is `null` in live runs; offline `run_cases.py` passes `qid=case["case_id"]` | `POST /api/query` defines no `qid`/`request_id` request fields and returns no top-level QID; `/api/runs` and `/api/compare` expose stored `run_id`/`case_id` identifiers from file artifacts. Do not map an HTTP request ID onto `qid` without changing this contract. |
| D repair on `review` | Leaves answer unchanged (`review_not_repaired`); B/C still abstain because they check `flagged` only | `/api/fixes` descriptions must state this distinction; `POST /api/query` returns `answer`/`repaired_answer` with `repair_reason: "review_not_repaired"` for D on `review`, whereas B/C return `repaired_answer = ABSTAIN_PHRASE`, `abstained = true`. |
| `qid` in live verify | `live_pipeline.py` calls `rag.answer` without `qid`, then passes `qid=baseline_record.get("qid")` which is `None`; offline `evaluate_arms.py` passes `qid=case_id` | Any future live API must define its own request identifier; current live verifier `verifier_details.qid` is `null`. |

No verifier rules, repair strategies, or functions are added by this document. The behavior described through section 6 is the historical frozen `part_b_v1` implementation; sections 10–11 describe current behavior.


---

## 10. Role 3 upgrade to `part_b_v3`

This section supersedes the `part_b_v1` behavior notes above where they differ.

- `VERIFIER_VERSION` is `part_b_v3`. `build_verifier("support_only"| "context_aware", documents=None)` remains the supported entry point; `EntityClaimVerifier` / `build_verifier_v2` are compatibility aliases (`verifier_type="entity_claim"`, same v3 behavior).
- Entity-scoped matching is built into `ContextAwareVerifier`: multi-entity questions attribute model/capacity tokens to the owning entity only (e.g. `VoltEdge X300 Smartphone` flags only the VoltEdge group), so valid mixed-variant questions are not falsely blocked. Missing parameter variants on any requested entity make abstention acceptable (`scope.status="absent_target"` for abstaining answers, `wrong_entity` for non-abstaining answers).
- Support facts are fetched only from `citations ∪ context_doc_ids` (intersected with the matched entity's document group when entities are named), never from the whole corpus. More than one distinct source value for the same entity/attribute yields `support.status="conflicting"`; repair returns `ABSTAIN_PHRASE` with reason `conflicting_evidence`.
- Additional support statuses/handling: `unnecessary_abstention` when an answer abstains although grounded evidence exists (arms B/C flag it; arm D repairs it), extra numeric claims beyond the requested attribute(s) are verified too, and polarity answers are checked against source facts (with localized yes/no repair).
- `ExtractiveRepair.repair` detects the question language (or uses an optional language hint passed in `verifier_out`), emits localized units/polarity for English, Hindi, Telugu, Kannada, Tamil, Tanglish and Hinglish, and validates conflicting evidence before building an answer. `action == "review"` never passes an answer through unchanged unless the answer already abstains (`review_not_repaired`); non-abstaining reviewed answers become `ABSTAIN_PHRASE` with `malformed_verifier_output`, `ambiguous_question`, or `review_abstained`.
- New additive repair reasons: `conflicting_evidence`, `ambiguous_question`, `malformed_verifier_output`, `review_abstained`.
- Verifier output keeps all existing keys and adds `claim_results`, `qid`, `question`, `flagged`, `used_ground_truth`. `format_warning` is true for parse failures or malformed/non-string candidates.
- `src/live_pipeline.py` normalizes non-list citation/context/doc-hit values and malformed answers before verification/repair; arms A–D, stage callbacks, and error dictionary semantics are unchanged.
- Tests: `tests/test_verifier.py` (12 baseline tests) and `tests/test_role3_verification_repair.py` (26 additional Role 3 tests). Offline adversarial evaluation with frozen baseline answers: dev D 30/30; heldout D 90/90 (A 71/90, B/C 74/90).

---

## 11. Language-matched repair hardening (`part_b_v3`, current)

This section supersedes section 10 where it differs. The public version remains
`part_b_v3`, and the 17-field response contract and arms A–D semantics are
unchanged.

### 11.1 Verifier identity and scope guards

- `build_verifier("support_only")` still runs `SupportOnlyVerifier`; it checks
  evidence support only and sets `scope.status="not_checked"` and
  `language_check.status="not_checked"`.
- `build_verifier("context_aware")` runs `ContextAwareVerifier` with scope
  checks, entity-scoped variant ownership and language matching.
- For multi-entity numeric answers whose claims all follow all entity aliases
  (for example "... X and Y ... 12 ... and 24 ..."), a single-attribute answer
  with one claim per entity is associated in entity mention order; explicit
  entity-adjacent labels and swapped-value detection remain intact.
- Model/variant token ownership is local: a token belongs to an entity only if
  it overlaps an alias span or immediately follows a preceding alias. There is
  no global nearest-alias fallback. Unrecognized model-like tokens are recorded
  in `intent.unknown_model_tokens`; unknown model tokens in the question or answer
  and answer-side wrong variants yield `scope.status="wrong_entity"`
  (`flag_scope`). For an abstaining answer, matching an `absent_target` scope
  result flags with `flag_scope`; for a non-abstaining answer it yields
  `scope.status="wrong_entity"`.
- Scope quantity checks convert through `UNIT_FAMILY` in question context and
  map attribute field names (`ATTRIBUTE_FIELD`, including `price` →
  `money_inr`, `delivery` → `time_days`) in stored metadata; directly
  mentioned parameters keep canonical unit families (e.g. `amperage`,
  `battery`, `storage`).

### 11.2 Language matching (additive output only)

- `verify(..., language=None)` accepts an optional language hint. The verifier
  resolves the target with `detect_language(question, language)` and returns
  additive keys `language` (canonical target label) and `language_check`
  (`status`, `detail`, `target_language`, `answer_language`).
- `language_check.status` is one of:
  - `matched`: answer prose/markers match the target language;
  - `mismatch`: answer is in another language while a target is determinable;
  - `neutral`: numeric/unit-only (or otherwise language-neutral) answer and the
    target is not a named language script conflict;
  - `not_checked`: support-only profile, abstaining answers, parse failures,
    unavailable/malformed answers, or questions without at least one
    checkable attribute/entity target.
- When support/scope already flagged, those factual flags take precedence.
  `flag_language` (`flagged=True`, `action="flag_language"`) is emitted only
  when the answer is otherwise supported/not scope-flagged and
  `language_check.status == "mismatch"`.
- Answer language uses script ranges and romanized Tanglish/Hinglish markers
  (`naal`, `maasam`, `varusham`, `rupaai`, `haan`, `saal`, `mahine`, `din`,
  `rupaye`, etc.); numeric/unit-only answers are classified neutral.

### 11.3 Repair behavior

- `ExtractiveRepair.repair` remains deterministic and extractive. For
  `flag_language` it uses the same localized numeric/polarity extraction paths
  as other flags, so a supported wrong-language answer is repaired into the
  question language (e.g. Tamil warranty repair emits Tamil months). If the
  repair path cannot produce a valid localized answer, it safe-abstains.
- `repair(..., verifier_out)` is hardened for untrusted/malformed output:
  non-dict `verifier_out`, non-dict `intent`/`support`/`scope`, malformed
  entity/attribute lists, unknown actions, or inconsistent `flagged`/`action`
  return `ABSTAIN_PHRASE` with `malformed_verifier_output` instead of raising.
- Polarity repair uses the shared `question_expected_value` check, so a
  specific-value question is answered with `No.` when the source fact differs
  (e.g. 12-day policy for a 15-day return question), not merely generic yes/no
  polarity.
- Existing reason codes are preserved; additive codes are
  `conflicting_evidence`, `ambiguous_question`, `malformed_verifier_output`,
  `review_abstained`. Language repairs report the existing
  `extractive_repair` / `polarity_repair` reason.

### 11.4 Prompt and pipeline language propagation

- `build_messages(query, context_docs, language_label=None)` appends a rule to
  the user prompt only when `language_label` is a recognized English, Hindi,
  Telugu, Kannada, Tamil, Tanglish or Hinglish label: it asks the model to write
  `answer` in that language/script/register. With `None` or an unknown label,
  the returned messages are unchanged from the previous frozen prompt pair
  (`SYSTEM_PROMPT` itself is untouched).
- `RAGPipeline.answer(..., language_label=...)` passes the label to
  `build_messages` and continues to record/echo the label in its baseline
  record.
- `LivePipeline.run_pipeline(question, language=None, arm="A", fixes=None,
  on_stage=None)` resolves `resolved_language = detect_language(question,
  language)` once, passes it to `RAGPipeline.answer(..., language_label=...)`
  and `verifier.verify(..., language=resolved_language)`, and still echoes the
  original request `language` value in response and error dictionaries. It does
  not add a new response field for the resolved label.

### 11.5 Tests and offline evaluation

- `tests/test_verifier.py` (12 baseline tests) plus
  `tests/test_role3_verification_repair.py` (44 Role 3 tests) = **56 passed**.
- Frozen baseline answers were re-evaluated offline into new directories
  `artifacts/part_b/eval_role3_v4_dev_30` and
  `eval_role3_v4_heldout_90` (v3 artifacts preserved):
  - Dev 30: A 26/30, B 27/30, C 20/30, D 30/30 legacy and entity-scoped;
    correct+language A 19/30, B 20/30, C 20/30, D 30/30.
  - Heldout 90: A 71/90, B 74/90, C 61/90, D 90/90 legacy and entity-scoped;
    correct+language A 58/90, B 61/90, C 61/90, D 90/90.
  - Context-aware heldout actions: 58 `accept`, 19 `flag_support`, 13
    `flag_language`; all 13 false flags on legacy-gold-correct are language-only
    (0 non-language false flags). D leaves 0 answerable language mismatches.
  - Tradeoff: C's legacy accuracy decreases versus v3 because wrong-language
    answers that have correct values are now flagged and gated to
    `ABSTAIN_PHRASE` under the context-aware arm contract; D repairs them.
- No live model/index inference was rerun for this hardening pass; propagation
  is covered by deterministic tests with fake RAG components and offline
  evaluation.

---

## 12. Hybrid semantic verification and repair (`part_b_v4_hybrid`)

This section adds an optional hybrid layer while preserving the deterministic `part_b_v3` contract and all existing arms A–D semantics.

### 12.1 Versions and entry points

- `VERIFIER_VERSION` remains `"part_b_v3"` for deterministic verifiers.
- `HYBRID_VERIFIER_VERSION = "part_b_v4_hybrid"` and `SEMANTIC_VERSION = "part_b_v4_hybrid_semantic"`.
- `build_verifier(kind, documents=None, semantic_engine=None, semantic_policy="selective")` returns legacy deterministic verifiers when no usable engine is supplied (or `semantic_policy="off"`), and hybrid verifiers (`support_only_v1_hybrid`, `context_aware_hybrid`) when an engine with callable `analyze` is supplied.
- `QwenSemanticEngine` reuses `rag.llm.LocalLLM.generate`; no additional model or dependency is required. **Selective** policy is the default.

### 12.2 Semantic analysis and safety gates

- Semantic claims require strict JSON, allowed schema values, exact normalized contiguous answer-substring `text` (`claim_text_not_in_answer` otherwise), verbatim allowed evidence quotes (`evidence_quote_not_verbatim`), entity-specific evidence scope, and a deterministic numeric gate against source metadata.
- Deterministic contradictions, scope violations, language failures, conflicting facts and malformed output remain authoritative; semantic results can rescue uncertain/supported cases but cannot override those failures. Invalid semantic output falls back conservatively.
- Semantic analysis metadata is exposed additively under `verifier_details.semantic_analysis` and record-level `semantic_analysis`: `status` (`escalated`, `not_escalated`, `error`, `disabled`), `verdict`, `usable`, `valid`, `claims`, `rejected_claims`, `raw_response`, `model`, `backend`, `version`, `latency_ms`, `model_latency_ms`, `cache_hit` and `reason`.
- `QwenSemanticEngine` caches identical requests in-process. B, C and D share one engine in `LivePipeline`; cache hits retain original `model_latency_ms`, report `cache_hit: true`, and are reported separately from model calls in summary metrics (`semantic_model_calls`, `semantic_cache_hits`, `semantic_model_latency_mean_ms`, `semantic_model_latency_median_ms`).

### 12.3 Semantic repair

- Semantic repair is optional and only validates exact ordered `from`→`to` edits that reconstruct the original answer; free-form rewrites are rejected.
- Validation also requires verbatim allowed evidence quotes, negation grounding, matching output language, and deterministic support/scope checks on the reconstructed answer.
- Rejected or unavailable semantic repairs fall back to the existing deterministic `ExtractiveRepair` / safe abstention behavior. Rejection reasons are additive and explicit (`repair_numeric_unit_unresolved`, `repair_not_supported:*`, `repair_language_mismatch:*`, `repair_not_preserving_original`, `repair_evidence_quote_not_verbatim`, `repair_negation_not_grounded`, ...); accepted semantic repairs use `repair_reason = "semantic_evidence_repair"`. `D` remains the only repairing arm; `B` and `C` gate flagged answers to `ABSTAIN_PHRASE`.

### 12.4 Pipeline, benchmark and replay

- `LivePipeline(..., semantic_engine=None, semantic_mode="off", semantic_policy="selective")`; hybrid mode is opt-in. `run_pipeline` accepts the same request fields and preserves the response/error contract; semantic fields are additive.
- With shared generation mode (`run_live_benchmark.py --generation-mode shared`), one real live baseline generation per case is reused for B–D, with `provided_baseline=True`; `pipeline_elapsed_s` includes `shared_baseline_s`. This is paired live arm execution, not 480 independent generations.
- `scripts/part_b/evaluate_hybrid_replay.py` explicitly replays frozen live baseline answers through the real hybrid pipeline (including actual Qwen when semantic policy is enabled) without generating new answers. Its output sets `replay_only: true`, `generation_mode: "replay_frozen_live_answers"`, execution `source: "replay_frozen_live_answers"`, and inserts a replay notice in `report.md`. Replay outputs must not be reported as new live benchmark results.
- Runner manifests include top-level `semantic_version`, `verifier_version` and `hybrid_verifier_version`. Report-only/partial-arm reports iterate only arms present in the saved summary.
