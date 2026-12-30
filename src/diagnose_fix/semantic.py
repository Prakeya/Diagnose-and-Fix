"""Hybrid semantic claim extraction, verification and constrained repair.

The deterministic verifier remains the safety authority.  This module adds:
* deterministic atomic-claim decomposition for traceable claim extraction;
* an optional Qwen-backed structured semantic engine that returns validated
  claim verdicts with verbatim evidence quotes;
* strict validation of model claims and repair proposals before they may affect
  a final response.

No model call is made unless an engine is explicitly supplied and the hybrid
policy escalates the answer.  Validation failure is always safe: the
deterministic verifier/repair result is kept.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from rag.prompting import _extract_json_object
from rag.utils import normalize_text

from .claims import (
    ATTRIBUTE_FIELD,
    ATTRIBUTE_TERMS,
    UNIT_FAMILY,
    UNIT_TERMS,
    _find_unit,
    detect_polarity,
    extract_numeric_claims,
    find_attributes,
)

VERDICTS = {"SUPPORTED", "CONTRADICTED", "INSUFFICIENT"}
SEMANTIC_VERSION = "part_b_v4_hybrid_semantic"
DEFAULT_SEMANTIC_POLICY = "selective"

_NEGATION_MARKERS = [
    "not", "no", "never", "cannot", "can not", "can't", "doesn't", "does not",
    "don't", "do not", "isn't", "is not", "aren't", "are not", "won't",
    "will not", "without", "except", "nahi", "nahin", "illa", "illai",
    "नहीं", "नही", "இல்லை", "இல்ல", "లేదు", "లేవు", "ಇಲ್ಲ", "ಇಲ್ಲದ",
]
_NEGATION_RE = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(m) for m in _NEGATION_MARKERS) + r")(?!\w)",
    re.I,
)
_CONJUNCTION_RE = re.compile(
    r"\s+(?:and|but|while|whereas|however|மற்றும்|மத்து|మరియు|ಮತ್ತು|और)\s+",
    re.I,
)
_CLAUSE_PUNCT_RE = re.compile(r"[;।\n]|[.!?](?=\s|$)")
_VALID_SPAN_RE = re.compile(r"^[A-Za-z]$")


def has_negation(text: str) -> bool:
    if not isinstance(text, str):
        return False
    lowered = text.lower()
    if _NEGATION_RE.search(lowered):
        return True
    return any(marker in lowered for marker in _NEGATION_MARKERS if not marker.isascii())


def has_mixed_script(text: str) -> bool:
    if not isinstance(text, str):
        return False
    latin = bool(re.search(r"[A-Za-z]", text))
    indic = bool(re.search(r"[\u0900-\u0DFF]", text))
    return latin and indic


def _clause_spans(text: str) -> list[tuple[int, int]]:
    if not isinstance(text, str) or not text:
        return []
    base: list[tuple[int, int]] = []
    start = 0
    for match in _CLAUSE_PUNCT_RE.finditer(text):
        end = match.start()
        prefix = text[start:end]
        if match.group(0) == "." and prefix.rstrip().lower().endswith(("rs", "mr", "dr")):
            continue
        if prefix.strip():
            base.append((start, end))
        start = match.end()
    if start < len(text) and text[start:].strip():
        base.append((start, len(text)))

    spans: list[tuple[int, int]] = []
    for left, right in base:
        chunk = text[left:right]
        inner_start = 0
        for match in _CONJUNCTION_RE.finditer(chunk):
            if chunk[inner_start : match.start()].strip():
                spans.append((left + inner_start, left + match.start()))
            inner_start = match.end()
        if chunk[inner_start:].strip():
            spans.append((left + inner_start, right))
    return spans or [(0, len(text))]


def _entity_for_span(
    clause: str,
    entities: list[dict[str, Any]],
    verifier: Any | None = None,
) -> tuple[str | None, str | None]:
    if not entities:
        return None, None
    if len(entities) == 1:
        return entities[0].get("label"), entities[0].get("group")
    found: list[dict[str, Any]] = []
    if verifier is not None and hasattr(verifier, "index"):
        try:
            spans = verifier.index.alias_spans_for_entities(clause.lower(), entities)
            groups = {group for _start, _end, group in spans}
            found = [entity for entity in entities if entity.get("group") in groups]
        except Exception:
            found = []
    if not found:
        clause_norm = " ".join(re.findall(r"[^\W_]+", clause.lower(), flags=re.UNICODE))
        for entity in entities:
            label = str(entity.get("label") or "").strip().lower()
            if label and label in clause.lower():
                found.append(entity)
            elif label:
                label_norm = " ".join(re.findall(r"[^\W_]+", label, flags=re.UNICODE))
                if label_norm and f" {label_norm} " in f" {clause_norm} ":
                    found.append(entity)
    unique = {entity.get("group"): entity for entity in found}
    if len(unique) == 1:
        entity = next(iter(unique.values()))
        return entity.get("label"), entity.get("group")
    return None, None


def decompose_claims(
    answer: str,
    intent: dict[str, Any],
    verifier: Any | None = None,
) -> list[dict[str, Any]]:
    """Deterministically decompose an answer into traceable atomic claims."""
    if not isinstance(answer, str) or not answer.strip():
        return []
    attributes = list(intent.get("attributes") or [])
    entities = list(intent.get("entities") or [])
    claims: list[dict[str, Any]] = []
    for start, end in _clause_spans(answer):
        clause = answer[start:end]
        if not clause.strip():
            continue
        entity_label, entity_group = _entity_for_span(clause, entities, verifier)
        negated = has_negation(clause)
        polarity = detect_polarity(clause)
        numeric = extract_numeric_claims(clause, attributes)
        for numeric_claim in numeric:
            local_start = int(numeric_claim.get("start", 0))
            local_end = int(numeric_claim.get("end", 0))
            unit = numeric_claim.get("unit")
            attr = numeric_claim.get("attribute")
            temporal = (
                attr in {"warranty", "return", "delivery", "shelf_life", "expiry"}
                or unit in {"days", "months", "years", "hours"}
            )
            claims.append({
                "claim_id": f"c{len(claims) + 1}",
                "kind": "numeric",
                "text": clause.strip(),
                "raw": numeric_claim.get("raw"),
                "start": start + local_start,
                "end": start + local_end,
                "span_start": start,
                "span_end": end,
                "entity": entity_label,
                "entity_group": entity_group,
                "attribute": attr,
                "value": numeric_claim.get("value"),
                "unit": unit,
                "family": numeric_claim.get("family"),
                "base_value": numeric_claim.get("base_value"),
                "polarity": polarity,
                "negated": negated,
                "temporal": bool(temporal),
                "source": "deterministic",
            })
        if numeric:
            continue
        text_attr = attributes[0] if len(attributes) == 1 else None
        clause_attrs = find_attributes(clause)
        if clause_attrs:
            chosen = [a for a in clause_attrs if a in attributes]
            text_attr = chosen[0] if chosen else clause_attrs[0]
        kind = "polarity" if polarity != "unknown" else ("attribute" if text_attr else "text")
        claims.append({
            "claim_id": f"c{len(claims) + 1}",
            "kind": kind,
            "text": clause.strip(),
            "raw": None,
            "start": start,
            "end": end,
            "span_start": start,
            "span_end": end,
            "entity": entity_label,
            "entity_group": entity_group,
            "attribute": text_attr,
            "value": None,
            "unit": None,
            "family": None,
            "base_value": None,
            "polarity": polarity,
            "negated": negated,
            "temporal": bool(
                text_attr in {"warranty", "return", "delivery", "shelf_life", "expiry"}
            ),
            "source": "deterministic",
        })
    return claims


def complexity_signals(answer: str, claims: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "clause_count": len(_clause_spans(answer)),
        "claim_count": len(claims),
        "has_negation": has_negation(answer),
        "mixed_script": has_mixed_script(answer),
        "has_temporal": any(claim.get("temporal") for claim in claims),
        "has_non_numeric": any(claim.get("kind") != "numeric" for claim in claims),
    }


_SEMANTIC_SYSTEM_PROMPT = """You are a strict evidence-entailment and claim-extraction engine for a product knowledge base.
Use ONLY the supplied evidence documents. Never use outside knowledge.
Return ONLY one JSON object, with no markdown, in exactly this schema:
{"claims":[{"text":"<exact contiguous substring copied from the answer>","entity":"<product name or null>","attribute":"warranty|return|delivery|shelf_life|price|expiry|battery|cod|null","kind":"numeric|polarity|attribute|other","polarity":"affirmative|negative|neutral","value":<number or null>,"unit":"months|years|days|inr|mah|gb|hours|kg|litre|null","temporal":"duration|deadline|none","verdict":"SUPPORTED|CONTRADICTED|INSUFFICIENT","evidence_doc_ids":["DOC-..."],"evidence_quote":"<exact contiguous text copied from the cited evidence>"}],"reason":"<one short sentence>"}
Rules:
1. Split the answer into atomic claims. Every claim "text" MUST be an exact contiguous substring copied from the ANSWER, in the answer's original language and wording; never translate, paraphrase or normalize it. Handle multiple facts in one sentence, numeric and non-numeric attributes, entity-specific facts, negation, temporal facts and cross-document evidence.
2. SUPPORTED means the cited evidence entails the claim; CONTRADICTED means all cited evidence conflicts with it; INSUFFICIENT means evidence does not decide.
3. Every SUPPORTED or CONTRADICTED claim MUST have at least one valid evidence_doc_id and an exact verbatim evidence_quote copied from that document. Never paraphrase the quote and never cite a document not supplied.
4. Attribute numeric claims to the correct product. Use null when the answer does not name a product. Report the numeric value and unit in the same terms as the answer: never silently convert a localized year/month/day unit to a different unit.
5. Do not repair the answer in this step; only extract and verify claims. Be conservative: if unsure use INSUFFICIENT.
6. Keep "reason" to at most 25 words. Return the JSON object only."""


_REPAIR_SYSTEM_PROMPT = """You are an evidence-constrained answer repair engine.
Use ONLY the supplied evidence documents. Never use outside knowledge and never invent facts.
Return ONLY one JSON object, with no markdown, in exactly this schema:
{"edits":[{"from":"<exact substring of the original answer>","to":"<corrected evidence-grounded text>","evidence_doc_id":"DOC-...","evidence_quote":"<exact verbatim text from that evidence document>"}],"answer":"<original answer with only those edits applied>","reason":"<short reason>"}
Rules:
1. Preserve all unaffected wording, product names, attributes and the answer language exactly.
2. Replace ONLY the incorrect or unsupported claim text. Each "from" MUST be an exact substring of the original answer. Each "to" must contain only facts supported by the cited evidence_quote.
3. The "answer" MUST equal the original answer after applying the edits in order. Do not rewrite the whole answer.
4. If no safe edit is possible, return {"edits":[],"answer":null,"reason":"unsafe"}.
5. Keep the answer concise and in the requested language."""


def _clip_text(value: Any, limit: int = 2400) -> str:
    text = value if isinstance(value, str) else ""
    if len(text) <= limit:
        return text
    return text[:limit]


def _normalise_text_for_quote(text: Any) -> str:
    return normalize_text(text if isinstance(text, str) else "")


def _render_evidence(evidence_docs: list[dict[str, Any]]) -> str:
    blocks = []
    for doc in evidence_docs:
        doc_id = str(doc.get("doc_id") or "")
        title = str(doc.get("title") or "")
        text = _clip_text(doc.get("text"))
        blocks.append(f"DOCUMENT {doc_id} | {title}\n{text}")
    return "\n\n".join(blocks)


class QwenSemanticEngine:
    """Structured semantic engine backed by the existing local Qwen model."""

    name = "qwen_structured_semantic"

    def __init__(self, llm: Any, *, max_claims: int = 8, max_repair_edits: int = 6):
        self.llm = llm
        self.max_claims = max_claims
        self.max_repair_edits = max_repair_edits
        self._cache: dict[str, dict[str, Any]] = {}
        self.model_info = {}
        info_fn = getattr(llm, "info", None)
        if callable(info_fn):
            try:
                info = info_fn()
                self.model_info = info if isinstance(info, dict) else {}
            except Exception:
                self.model_info = {}

    @property
    def available(self) -> bool:
        return callable(getattr(self.llm, "generate", None))

    def info(self) -> dict[str, Any]:
        return {
            "backend": self.name,
            "version": SEMANTIC_VERSION,
            "available": self.available,
            "max_claims": self.max_claims,
            "max_repair_edits": self.max_repair_edits,
            "model": self.model_info,
        }

    @staticmethod
    def _cache_key(kind: str, system: str, user: str) -> str:
        import hashlib

        payload = f"{kind}\n{system}\n{user}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def _cached_result(self, key: str) -> dict[str, Any] | None:
        cached = self._cache.get(key)
        if cached is None:
            return None
        result = dict(cached)
        meta = dict(cached.get("meta") or {})
        previous_latency = float(cached.get("model_latency_ms", 0.0) or 0.0)
        meta.update({
            "cache_hit": True,
            "latency_ms": 0.0,
            "model_latency_ms": previous_latency,
        })
        result.update({
            "meta": meta,
            "latency_ms": 0.0,
            "cache_hit": True,
            "model_latency_ms": previous_latency,
        })
        return result

    def _store_result(self, key: str, result: dict[str, Any]) -> dict[str, Any]:
        stored = dict(result)
        stored["cache_hit"] = bool(stored.get("cache_hit", False))
        stored["model_latency_ms"] = float(
            stored.get("model_latency_ms", stored.get("latency_ms", 0.0)) or 0.0
        )
        self._cache[key] = stored
        return result

    def _generate_json(
        self, system: str, user: str, *, max_tokens: int = 420
    ) -> tuple[str, dict[str, Any], dict[str, Any] | None, str | None]:
        if not self.available:
            return "", {}, None, "semantic_engine_unavailable"
        started = time.perf_counter()
        try:
            kwargs: dict[str, Any] = {"max_tokens": max_tokens}
            if not isinstance(getattr(self.llm, "cfg", None), type(None)):
                kwargs["temperature"] = 0.0
                seed = getattr(getattr(self.llm, "cfg", None), "seed", None)
                if seed is not None:
                    kwargs["seed"] = seed
            try:
                raw_text, meta = self.llm.generate(system, user, **kwargs)
            except TypeError:
                raw_text, meta = self.llm.generate(system, user)
        except Exception as exc:
            return "", {"latency_ms": round((time.perf_counter() - started) * 1000, 1)}, None, f"{type(exc).__name__}: {exc}"
        if not isinstance(raw_text, str):
            return "", meta if isinstance(meta, dict) else {}, None, "semantic_non_string_output"
        meta = dict(meta) if isinstance(meta, dict) else {}
        meta["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        parsed = _extract_json_object(raw_text)
        if parsed is None:
            return raw_text, meta, None, "semantic_invalid_json"
        return raw_text, meta, parsed, None

    def analyze(
        self,
        question: str,
        answer: str,
        intent: dict[str, Any],
        deterministic_claims: list[dict[str, Any]],
        evidence_docs: list[dict[str, Any]],
        language: str | None = None,
    ) -> dict[str, Any]:
        user_prompt = "\n\n".join([
            f"QUESTION ({language or 'unknown language'}): {question}",
            f"ANSWER TO VERIFY:\n{answer}",
            "DETERMINISTIC CLAIMS (for context, not authoritative):\n"
            + json.dumps(deterministic_claims[: self.max_claims], ensure_ascii=False),
            "EVIDENCE DOCUMENTS:\n" + _render_evidence(evidence_docs),
            "JSON:",
        ])
        key = self._cache_key("analyze", _SEMANTIC_SYSTEM_PROMPT, user_prompt)
        cached = self._cached_result(key)
        if cached is not None:
            return cached
        raw_text, meta, parsed, error = self._generate_json(
            _SEMANTIC_SYSTEM_PROMPT, user_prompt
        )
        result = {
            "backend": self.name,
            "version": SEMANTIC_VERSION,
            "model": self.model_info,
            "raw_response": raw_text,
            "parsed": parsed,
            "meta": {**meta, "cache_hit": False},
            "latency_ms": meta.get("latency_ms", 0.0),
            "model_latency_ms": meta.get("latency_ms", 0.0),
            "cache_hit": False,
            "error": error,
        }
        return self._store_result(key, result)

    def propose_repair(
        self,
        question: str,
        answer: str,
        intent: dict[str, Any],
        verifier_out: dict[str, Any],
        evidence_docs: list[dict[str, Any]],
        language: str | None = None,
    ) -> dict[str, Any]:
        reason = verifier_out.get("support", {}).get("detail") if isinstance(verifier_out.get("support"), dict) else ""
        user_prompt = "\n\n".join([
            f"QUESTION ({language or 'unknown language'}): {question}",
            f"ORIGINAL ANSWER:\n{answer}",
            f"VERIFIER DIAGNOSTIC: {reason}",
            "EVIDENCE DOCUMENTS:\n" + _render_evidence(evidence_docs),
            "JSON:",
        ])
        key = self._cache_key("repair", _REPAIR_SYSTEM_PROMPT, user_prompt)
        cached = self._cached_result(key)
        if cached is not None:
            return cached
        raw_text, meta, parsed, error = self._generate_json(
            _REPAIR_SYSTEM_PROMPT, user_prompt, max_tokens=320
        )
        result = {
            "backend": self.name,
            "version": SEMANTIC_VERSION,
            "model": self.model_info,
            "raw_response": raw_text,
            "parsed": parsed,
            "meta": {**meta, "cache_hit": False},
            "latency_ms": meta.get("latency_ms", 0.0),
            "model_latency_ms": meta.get("latency_ms", 0.0),
            "cache_hit": False,
            "error": error,
        }
        return self._store_result(key, result)


def semantic_evidence_docs(verifier: Any, allowed_ids: list[str]) -> list[dict[str, Any]]:
    docs: list[dict[str, Any]] = []
    for doc_id in allowed_ids:
        raw = verifier.docs.get(doc_id) if hasattr(verifier, "docs") else None
        if not isinstance(raw, dict):
            continue
        docs.append({
            "doc_id": doc_id,
            "title": raw.get("title") or "",
            "category": raw.get("category"),
            "language": raw.get("language"),
            "text": raw.get("text") or "",
        })
    return docs


def _normalise_verdict(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    upper = value.strip().upper().replace(" ", "_").replace("-", "_")
    aliases = {
        "SUPPORT": "SUPPORTED",
        "ENTAILED": "SUPPORTED",
        "CONTRADICT": "CONTRADICTED",
        "CONTRADICTION": "CONTRADICTED",
        "REFUTED": "CONTRADICTED",
        "UNSUPPORTED": "INSUFFICIENT",
        "NOT_SUPPORTED": "INSUFFICIENT",
        "UNKNOWN": "INSUFFICIENT",
        "NOT_ENOUGH_INFORMATION": "INSUFFICIENT",
    }
    upper = aliases.get(upper, upper)
    return upper if upper in VERDICTS else None


def _resolve_entity(
    raw_entity: Any,
    entities: list[dict[str, Any]],
    allowed_ids: set[str],
) -> tuple[str | None, str | None, str | None]:
    if not entities:
        if raw_entity in (None, "", "null", "None"):
            return None, None, None
        if isinstance(raw_entity, str):
            norm = " ".join(re.findall(r"[^\W_]+", raw_entity.lower(), flags=re.UNICODE))
            if norm in {"", "unknown", "none", "null", "n/a"}:
                return None, None, None
        return None, None, "unknown_entity"
    if raw_entity in (None, "", "null", "None"):
        if len(entities) == 1:
            entity = entities[0]
            return entity.get("label"), entity.get("group"), None
        return None, None, "missing_entity"
    if not isinstance(raw_entity, str):
        return None, None, "invalid_entity"
    norm = " ".join(re.findall(r"[^\W_]+", raw_entity.lower(), flags=re.UNICODE))
    matches: list[dict[str, Any]] = []
    for entity in entities:
        label = str(entity.get("label") or "")
        label_norm = " ".join(re.findall(r"[^\W_]+", label.lower(), flags=re.UNICODE))
        group = str(entity.get("group") or "")
        if norm and (
            norm == label_norm
            or norm == group.lower()
            or f" {label_norm} " in f" {norm} "
            or f" {norm} " in f" {label_norm} "
        ):
            matches.append(entity)
    unique = {entity.get("group"): entity for entity in matches}
    if len(unique) == 1:
        entity = next(iter(unique.values()))
        if allowed_ids and entity.get("doc_ids"):
            if not (set(entity.get("doc_ids") or []) & allowed_ids):
                return None, None, "entity_evidence_unavailable"
        return entity.get("label"), entity.get("group"), None
    return None, None, "unknown_or_ambiguous_entity"


def _validate_numeric_claim(
    verifier: Any,
    value: Any,
    unit: Any,
    text: str,
    entity_label: str | None,
    entity_group: str | None,
    attribute: str | None,
    evidence_ids: list[str],
    entities: list[dict[str, Any]],
) -> tuple[str | None, dict[str, Any] | None, str | None]:
    if value is None:
        return None, None, None
    if isinstance(value, bool):
        return None, None, "invalid_numeric_value"
    try:
        number = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None, None, "invalid_numeric_value"
    unit_key = None
    if isinstance(unit, str) and unit.strip():
        found = _find_unit(unit, anchor=0)
        unit_key = found if found in UNIT_TERMS else None
        if unit_key is None:
            direct = unit.strip().lower()
            unit_key = direct if direct in UNIT_TERMS else None
    family, multiplier = UNIT_FAMILY.get(unit_key or "", (None, 1))
    if family is None and attribute:
        expected = {
            "return": "time_days",
            "warranty": "time_months",
            "delivery": "time_days",
            "shelf_life": "time_months",
            "expiry": "time_months",
            "price": "money_inr",
        }.get(attribute)
        if expected:
            family = expected
            multiplier = 1
    if family is None:
        extracted = extract_numeric_claims(text, [attribute] if attribute else [])
        if extracted:
            family = extracted[0].get("family")
            multiplier = 1
            unit_key = extracted[0].get("unit")
            value = extracted[0].get("value")
            if value is not None:
                number = float(value)
    if family is None:
        return "INSUFFICIENT", {"value": number, "unit": unit_key, "family": None}, "numeric_unit_unresolved"
    base_value = number * multiplier
    if entity_group:
        target = next(
            (e for e in entities if e.get("group") == entity_group), None
        )
        if target is not None:
            evidence_ids = [
                doc for doc in (target.get("doc_ids") or [])
                if doc in evidence_ids
            ] or evidence_ids
    if not attribute:
        # Infer from the unit family when unambiguous.
        family_attrs = {
            "time_months": ["warranty", "shelf_life", "expiry"],
            "time_days": ["return", "delivery"],
            "money_inr": ["price"],
            "charge_mah": ["battery"],
        }.get(family, [])
        attribute = family_attrs[0] if len(family_attrs) == 1 else None
        if attribute is None:
            return "INSUFFICIENT", {"value": number, "unit": unit_key, "family": family}, "numeric_attribute_unresolved"
    facts = verifier._source_facts(evidence_ids, attribute)
    if len(facts) > 1:
        return "INSUFFICIENT", {"value": number, "unit": unit_key, "family": family}, "conflicting_source_facts"
    if not facts:
        return "INSUFFICIENT", {"value": number, "unit": unit_key, "family": family}, "no_source_fact"
    fact = facts[0]
    if fact.get("family") != family:
        return "CONTRADICTED", {"value": number, "unit": unit_key, "family": family, "source_family": fact.get("family")}, "unit_or_family_mismatch"
    if abs(float(base_value) - float(fact.get("value"))) > 1e-6:
        return "CONTRADICTED", {"value": number, "unit": unit_key, "family": family, "source_value": fact.get("value")}, "value_mismatch"
    return "SUPPORTED", {
        "value": number,
        "unit": unit_key,
        "family": family,
        "base_value": base_value,
        "source_value": fact.get("value"),
        "source_doc": fact.get("doc_id"),
    }, None


def validate_semantic_analysis(
    raw_result: dict[str, Any],
    verifier: Any,
    intent: dict[str, Any],
    answer: str,
    allowed_ids: list[str],
    evidence_docs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate model claims against evidence and deterministic safety gates."""
    base: dict[str, Any] = {
        "backend": raw_result.get("backend") if isinstance(raw_result, dict) else None,
        "version": SEMANTIC_VERSION,
        "model": raw_result.get("model") if isinstance(raw_result, dict) else {},
        "latency_ms": raw_result.get("latency_ms", 0.0) if isinstance(raw_result, dict) else 0.0,
        "model_latency_ms": raw_result.get(
            "model_latency_ms",
            raw_result.get("latency_ms", 0.0) if isinstance(raw_result, dict) else 0.0,
        ) if isinstance(raw_result, dict) else 0.0,
        "cache_hit": bool(raw_result.get("cache_hit", False)) if isinstance(raw_result, dict) else False,
        "raw_response": raw_result.get("raw_response", "") if isinstance(raw_result, dict) else "",
        "claims": [],
        "rejected_claims": [],
        "verdict": "INSUFFICIENT",
        "valid": False,
        "usable": False,
        "reason": None,
        "error": None,
    }
    if not isinstance(raw_result, dict):
        base["error"] = "malformed_semantic_result"
        return base
    if raw_result.get("error"):
        base["error"] = str(raw_result.get("error"))
        return base
    parsed = raw_result.get("parsed")
    if not isinstance(parsed, dict) or not isinstance(parsed.get("claims"), list):
        base["error"] = "invalid_semantic_schema"
        return base
    entities = list(intent.get("entities") or [])
    allowed = set(allowed_ids)
    doc_by_id = {
        str(doc.get("doc_id")): doc for doc in evidence_docs if doc.get("doc_id")
    }
    doc_quote_text = {
        doc_id: _normalise_text_for_quote(
            f"{doc.get('title') or ''} {doc.get('text') or ''}"
        )
        for doc_id, doc in doc_by_id.items()
    }
    answer_norm = _normalise_text_for_quote(answer)
    raw_claims = parsed.get("claims")
    if len(raw_claims) > 16:
        base["error"] = "too_many_semantic_claims"
        return base
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for index, raw_claim in enumerate(raw_claims[: 16]):
        claim_id = f"s{index + 1}"
        issues: list[str] = []
        if not isinstance(raw_claim, dict):
            rejected.append({"claim_id": claim_id, "reason": "claim_not_object"})
            continue
        text = raw_claim.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 600:
            rejected.append({"claim_id": claim_id, "reason": "invalid_claim_text"})
            continue
        text = text.strip()
        text_norm = _normalise_text_for_quote(text)
        if not text_norm or f" {text_norm} " not in f" {answer_norm} ":
            rejected.append({
                "claim_id": claim_id,
                "text": text,
                "reason": "claim_text_not_in_answer",
            })
            continue
        verdict = _normalise_verdict(raw_claim.get("verdict"))
        if verdict is None:
            rejected.append({"claim_id": claim_id, "text": text, "reason": "invalid_verdict"})
            continue
        attribute = raw_claim.get("attribute")
        if isinstance(attribute, str):
            attribute = attribute.strip().lower()
            if attribute in {"", "null", "none"}:
                attribute = None
        else:
            attribute = None
        if attribute is not None and attribute not in ATTRIBUTE_TERMS:
            rejected.append({"claim_id": claim_id, "text": text, "reason": "unknown_attribute"})
            continue
        intent_attributes = intent.get("attributes") or []
        if attribute is None and len(intent_attributes) == 1:
            attribute = intent_attributes[0]
        kind = raw_claim.get("kind")
        kind = kind if isinstance(kind, str) else ("numeric" if raw_claim.get("value") is not None else "other")
        if kind not in {"numeric", "polarity", "attribute", "other"}:
            kind = "other"
        has_numeric_signal = bool(re.search(r"\d", text)) or kind == "numeric"
        if has_numeric_signal and raw_claim.get("value") is None:
            # Numeric expansion must be explicit so the numerical safety gate can check it.
            extracted_for_gate = [
                claim for claim in extract_numeric_claims(
                    text, [attribute] if attribute else []
                )
                if claim.get("family") or claim.get("attribute")
            ]
            if kind == "numeric" or extracted_for_gate or attribute in ATTRIBUTE_FIELD:
                rejected.append({"claim_id": claim_id, "text": text, "reason": "numeric_value_missing"})
                continue
        if kind == "numeric" and raw_claim.get("value") is None:
            rejected.append({"claim_id": claim_id, "text": text, "reason": "numeric_value_missing"})
            continue
        evidence_ids_raw = raw_claim.get("evidence_doc_ids")
        if not isinstance(evidence_ids_raw, list):
            issues.append("evidence_doc_ids_not_list")
            evidence_ids = []
        else:
            evidence_ids = []
            for item in evidence_ids_raw:
                if isinstance(item, str) and item.strip():
                    doc_id = item.strip()
                    if doc_id not in evidence_ids:
                        evidence_ids.append(doc_id)
        entity_label, entity_group, entity_error = _resolve_entity(
            raw_claim.get("entity"), entities, allowed
        )
        if entity_error:
            rejected.append({"claim_id": claim_id, "text": text, "reason": entity_error})
            continue
        if verdict in {"SUPPORTED", "CONTRADICTED"} and not evidence_ids:
            issues.append("missing_evidence")
        if any(doc_id not in allowed for doc_id in evidence_ids):
            issues.append("evidence_not_allowed")
        if any(doc_id not in doc_by_id for doc_id in evidence_ids):
            issues.append("evidence_doc_missing")
        if entity_group and evidence_ids:
            entity = next((e for e in entities if e.get("group") == entity_group), None)
            if entity is not None and hasattr(verifier, "_entity_evidence_ids"):
                entity_allowed = set(
                    verifier._entity_evidence_ids(entity, list(allowed))
                )
                if not any(doc_id in entity_allowed for doc_id in evidence_ids):
                    issues.append("entity_evidence_mismatch")
        quote = raw_claim.get("evidence_quote")
        quote_norm = _normalise_text_for_quote(quote)
        if verdict in {"SUPPORTED", "CONTRADICTED"}:
            if not isinstance(quote, str) or len(quote_norm) < 3:
                issues.append("missing_evidence_quote")
            elif not any(
                doc_id in doc_quote_text and quote_norm in doc_quote_text[doc_id]
                for doc_id in evidence_ids
            ):
                issues.append("evidence_quote_not_verbatim")
        polarity_raw = raw_claim.get("polarity")
        polarity = ""
        if isinstance(polarity_raw, str):
            lowered = polarity_raw.strip().lower()
            if lowered in {"affirmative", "yes", "positive", "true"}:
                polarity = "affirmative"
            elif lowered in {"negative", "no", "not", "false"}:
                polarity = "negative"
            elif lowered in {"neutral", "none", ""}:
                polarity = "neutral"
            else:
                issues.append("invalid_polarity")
        else:
            polarity = "neutral"
        temporal_raw = raw_claim.get("temporal")
        temporal = temporal_raw if isinstance(temporal_raw, str) else "none"
        if temporal not in {"duration", "deadline", "none"}:
            temporal = "none"
        numeric_info: dict[str, Any] | None = None
        numeric_verdict: str | None = None
        numeric_reason: str | None = None
        if kind == "numeric" or raw_claim.get("value") is not None:
            numeric_verdict, numeric_info, numeric_reason = _validate_numeric_claim(
                verifier,
                raw_claim.get("value"),
                raw_claim.get("unit"),
                text,
                entity_label,
                entity_group,
                attribute,
                evidence_ids,
                entities,
            )
            if numeric_verdict == "CONTRADICTED" and verdict == "SUPPORTED":
                # Numerical safety gate: model may not declare a mismatching number supported.
                verdict = "CONTRADICTED"
            elif numeric_verdict == "INSUFFICIENT" and verdict == "SUPPORTED":
                verdict = "INSUFFICIENT"
            if numeric_info and numeric_info.get("family"):
                unit_key = numeric_info.get("unit")
                if unit_key is None:
                    unit_key = "months" if numeric_info.get("family") == "time_months" else (
                        "days" if numeric_info.get("family") == "time_days" else (
                            "inr" if numeric_info.get("family") == "money_inr" else (
                                "mah" if numeric_info.get("family") == "charge_mah" else None
                            )
                        )
                    )
                numeric_info = {
                    **numeric_info,
                    "unit": unit_key,
                    "attribute": attribute,
                }
        if issues:
            rejected.append({
                "claim_id": claim_id,
                "text": text,
                "verdict": verdict,
                "issues": issues,
            })
            continue
        accepted.append({
            "claim_id": claim_id,
            "text": text,
            "kind": kind,
            "entity": entity_label,
            "entity_group": entity_group,
            "attribute": attribute,
            "polarity": polarity,
            "temporal": temporal,
            "verdict": verdict,
            "evidence_doc_ids": evidence_ids,
            "evidence_quote": quote if isinstance(quote, str) else "",
            "numeric": {
                **numeric_info,
                "gate_verdict": numeric_verdict,
            } if numeric_info else None,
            "source": "qwen_semantic",
        })
    base["claims"] = accepted
    base["rejected_claims"] = rejected
    base["reason"] = parsed.get("reason") if isinstance(parsed.get("reason"), str) else None
    if not raw_claims:
        base["verdict"] = "INSUFFICIENT"
        base["valid"] = True
        base["usable"] = False
        base["error"] = "no_semantic_claims"
        return base
    if not accepted:
        base["verdict"] = "INSUFFICIENT"
        base["valid"] = False
        base["usable"] = False
        base["error"] = "no_valid_semantic_claims"
        return base
    verdicts = [claim["verdict"] for claim in accepted]
    if rejected:
        base["verdict"] = "INSUFFICIENT"
        base["usable"] = False
        base["valid"] = False
        base["error"] = "rejected_semantic_claims"
        return base
    if any(v == "CONTRADICTED" for v in verdicts):
        base["verdict"] = "CONTRADICTED"
    elif all(v == "SUPPORTED" for v in verdicts):
        base["verdict"] = "SUPPORTED"
    else:
        base["verdict"] = "INSUFFICIENT"
    base["valid"] = True
    base["usable"] = base["verdict"] in {"SUPPORTED", "CONTRADICTED"}
    return base


def validate_repair_proposal(
    raw_result: dict[str, Any],
    verifier: Any,
    question: str,
    answer: str,
    intent: dict[str, Any],
    citations: list[str],
    context_doc_ids: list[str],
    target_language: str | None,
    expected_language: str,
) -> dict[str, Any]:
    """Accept a model repair only if it is traceable, supported and preserving."""
    diagnostics: dict[str, Any] = {
        "accepted": False,
        "reason": None,
        "backend": raw_result.get("backend") if isinstance(raw_result, dict) else None,
        "version": SEMANTIC_VERSION,
        "raw_response": raw_result.get("raw_response", "") if isinstance(raw_result, dict) else "",
        "latency_ms": raw_result.get("latency_ms", 0.0) if isinstance(raw_result, dict) else 0.0,
        "edits": [],
        "answer": None,
    }
    if not isinstance(raw_result, dict):
        diagnostics["reason"] = "malformed_semantic_repair_result"
        return diagnostics
    if raw_result.get("error"):
        diagnostics["reason"] = str(raw_result.get("error"))
        return diagnostics
    parsed = raw_result.get("parsed")
    if not isinstance(parsed, dict):
        diagnostics["reason"] = "invalid_repair_schema"
        return diagnostics
    edits = parsed.get("edits")
    answer_raw = parsed.get("answer")
    if not isinstance(edits, list) or not edits:
        diagnostics["reason"] = "no_repair_edits"
        return diagnostics
    if not isinstance(answer_raw, str) or not answer_raw.strip():
        diagnostics["reason"] = "missing_repair_answer"
        return diagnostics
    candidate = answer_raw.strip()
    if len(candidate) > max(1000, len(answer) * 3 + 200):
        diagnostics["reason"] = "repair_answer_too_long"
        return diagnostics
    allowed = verifier._allowed_ids(citations, context_doc_ids)
    allowed_set = set(allowed)
    doc_map = {str(doc_id): verifier.docs.get(doc_id, {}) for doc_id in allowed}
    reconstructed = answer
    validated_edits: list[dict[str, Any]] = []
    for raw_edit in edits[:8]:
        if not isinstance(raw_edit, dict):
            diagnostics["reason"] = "invalid_repair_edit"
            return diagnostics
        before = raw_edit.get("from")
        after = raw_edit.get("to")
        doc_id = raw_edit.get("evidence_doc_id")
        quote = raw_edit.get("evidence_quote")
        if not isinstance(before, str) or not before or before not in reconstructed:
            diagnostics["reason"] = "repair_source_span_not_found"
            return diagnostics
        if not isinstance(after, str) or not after.strip() or len(after) > 600:
            diagnostics["reason"] = "invalid_repair_replacement"
            return diagnostics
        if not isinstance(doc_id, str) or doc_id not in allowed_set:
            diagnostics["reason"] = "repair_evidence_not_allowed"
            return diagnostics
        if not isinstance(quote, str) or not quote.strip():
            diagnostics["reason"] = "repair_evidence_quote_missing"
            return diagnostics
        doc_text = _normalise_text_for_quote(
            f"{doc_map.get(doc_id, {}).get('title') or ''} {doc_map.get(doc_id, {}).get('text') or ''}"
        )
        quote_norm = _normalise_text_for_quote(quote)
        if len(quote_norm) < 3 or quote_norm not in doc_text:
            diagnostics["reason"] = "repair_evidence_quote_not_verbatim"
            return diagnostics
        reconstructed = reconstructed.replace(before, after, 1)
        validated_edits.append({
            "from": before,
            "to": after,
            "evidence_doc_id": doc_id,
            "evidence_quote": quote,
        })
    if reconstructed.strip() != candidate:
        diagnostics["reason"] = "repair_not_preserving_original"
        return diagnostics
    if any(has_negation(edit.get("to", "")) for edit in validated_edits) and not any(
        has_negation(edit.get("evidence_quote", "")) for edit in validated_edits
    ):
        diagnostics["reason"] = "repair_negation_not_grounded"
        return diagnostics
    if expected_language:
        from .language import classify_answer_language

        status, detected = classify_answer_language(candidate, expected_language)
        if status == "mismatch":
            diagnostics["reason"] = f"repair_language_mismatch:{detected}"
            return diagnostics
    intent_attrs = [
        attr for attr in (intent.get("attributes") or []) if isinstance(attr, str)
    ]
    for claim in extract_numeric_claims(candidate, intent_attrs):
        if claim.get("value") is not None and claim.get("family") is None:
            diagnostics["reason"] = "repair_numeric_unit_unresolved"
            return diagnostics
    support = verifier.check_support(
        intent, candidate, citations, context_doc_ids, abstain=False
    )
    if support.get("status") != "supported":
        diagnostics["reason"] = f"repair_not_supported:{support.get('status')}"
        return diagnostics
    if getattr(verifier, "check_scope_enabled", False):
        scope = verifier.check_scope(
            intent, candidate, citations, context_doc_ids, abstain=False
        )
        if scope.get("status") not in {"relevant", "not_checked"}:
            diagnostics["reason"] = f"repair_scope_invalid:{scope.get('status')}"
            return diagnostics
    diagnostics["accepted"] = True
    diagnostics["answer"] = candidate
    diagnostics["edits"] = validated_edits
    diagnostics["support"] = support
    diagnostics["reason"] = "accepted"
    return diagnostics
