"""Verification engine for generated RAG answers.

Two deterministic verifier profiles are provided:

- ``SupportOnlyVerifier`` (arm B): checks support of numeric claims against
  retrieved context and flags contradictions, while treating every citation as
  relevant (no question-evidence scope check).
- ``ContextAwareVerifier`` (arms C/D): additionally checks that cited evidence
  is about the entity/attribute asked about, uses entity-scoped parameter
  variants (product names, capacities), and recognizes unnecessary abstention.

Both share the public ``verify`` API and emit the documented dictionary
schema with additive keys (``claim_results``, ``detail``, ``evidence_exists``)
so downstream repair and scoring code can inspect why a verdict was reached.
"""

from __future__ import annotations

import json
import re
from typing import Any

from rag.config import DOCUMENTS_PATH
from rag.utils import read_jsonl

from .claims import (
    ATTRIBUTE_FIELD,
    ATTRIBUTE_TERMS,
    CATEGORY_TERMS,
    UNIT_FAMILY,
    UNIT_TERMS,
    _find_unit,
    detect_abstention,
    detect_polarity,
    extract_numeric_claims,
    find_attributes,
    find_categories,
    has_both_marker,
    has_polarity_intent,
    has_quantity_intent,
    question_expected_value,
)
from .language import (
    classify_answer_language,
    detect_language,
)
from .semantic import (
    DEFAULT_SEMANTIC_POLICY,
    SEMANTIC_VERSION,
    complexity_signals,
    decompose_claims,
    semantic_evidence_docs,
    validate_semantic_analysis,
)

VERIFIER_VERSION = "part_b_v3"
HYBRID_VERIFIER_VERSION = "part_b_v4_hybrid"

_ABSENT_PRODUCT_TERMS = [
    "drone", "printer", "microwave oven", "microwave", "treadmill",
    "gaming console", "tablet", "office chair", "dishwasher", "air fryer",
    "solar inverter", "camera", "smartwatch", "television", "tv", "refrigerator",
    "washing machine", "ceiling fan", "blender", "toaster", "kettle",
    "प्रिंटर", "माइक्रोवेव", "ट्रेडमिल", "टैबलेट", "ऑफिस चेयर", "डिशवॉशर",
    "एयर फ्रायर", "कैमरा", "स्मार्टवॉच",
]


def parse_question_intent(question: str) -> dict[str, Any]:
    q = question if isinstance(question, str) else ("" if question is None else str(question))
    attributes = find_attributes(q)
    categories = find_categories(q)
    normalized = " ".join(re.findall(r"[^\W_]+", q.lower(), flags=re.UNICODE))
    absent_category = None
    if not categories:
        for term in _ABSENT_PRODUCT_TERMS:
            term_norm = " ".join(re.findall(r"[^\W_]+", term.lower(), flags=re.UNICODE))
            if term_norm and f" {term_norm} " in f" {normalized} ":
                absent_category = term
                break
    return {
        "question": q,
        "attributes": attributes,
        "categories": categories,
        "absent_category": absent_category,
        "polarity_question": has_polarity_intent(q),
        "quantity_question": has_quantity_intent(q),
        "off_domain_question": False,
    }

MODEL_CODE_RE = re.compile(
    r"[A-Za-z][A-Za-z0-9]*(?:[\s-]?[0-9X][A-Za-z0-9]*){1,}", re.I
)
GENERIC_CAPACITY_WORDS = {
    "gb", "tb", "mb", "mah", "watt", "watts", "w", "kg", "g", "ml", "litre",
    "liter", "monitor", "laptop", "phone", "smartphone", "tablet", "camera",
    "watch", "speaker", "headphone", "headphones", "earbuds", "charger",
    "power", "bank", "air", "fryer", "mixer", "grinder", "processor", "ram",
    "storage", "battery", "inch",
}
CAPACITY_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(gb|tb|mah|kg|g|ml|l|ltr|litre|liter|w|watt|watts)\b",
    re.I,
)
MODEL_TOKEN_RE = re.compile(r"(?<![a-z0-9])([a-z]{1,3}\d{2,4}[a-z]{0,2})(?![a-z0-9])", re.I)


def _model_tokens_in(text: Any) -> set[str]:
    if not isinstance(text, str) or not text:
        return set()
    normalized = " ".join(re.findall(r"[a-z0-9]+", text.lower()))
    return {match.group(1) for match in MODEL_TOKEN_RE.finditer(normalized)}
RELATED_GROUPS = [
    {"return", "delivery", "price"},
    {"warranty", "battery"},
    {"delivery", "return", "price"},
]


def _as_id_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value]
    return []


def _normalise_answer_input(answer: Any) -> tuple[str, bool]:
    if isinstance(answer, str):
        return answer, False
    if answer is None:
        return "", True
    if isinstance(answer, bytes):
        return answer.decode("utf-8", errors="replace"), False
    if isinstance(answer, dict):
        for key in ("answer", "response", "text"):
            value = answer.get(key)
            if isinstance(value, str):
                return value, False
        return "", True
    if isinstance(answer, (list, tuple, set)):
        return "", True
    if isinstance(answer, (int, float, bool)):
        return str(answer), True
    return str(answer), True


def recover_answer(answer: str, parse_ok: bool) -> tuple[str, bool]:
    """Recover a usable answer from malformed JSON/text output.

    A plain non-JSON response is treated as usable recovered text whereas an
    unparseable JSON fragment is only usable when an ``"answer"`` value can be
    extracted. ``parse_ok=False`` never pretends the response parsed cleanly.
    """
    text = answer if isinstance(answer, str) else ("" if answer is None else str(answer))
    if parse_ok:
        return text, False
    cleaned = text.strip()
    if not cleaned:
        return "", False
    if '"answer"' not in cleaned:
        return cleaned, True
    match = re.search(r'"answer"\s*:\s*"((?:\\.|[^"\\])*)"', cleaned)
    if not match:
        return cleaned, True
    try:
        recovered = json.loads(f'"{match.group(1)}"')
    except json.JSONDecodeError:
        recovered = match.group(1).replace('\\"', '"')
    return recovered, bool(recovered.strip())


class _DocumentIndex:
    """Entity alias index and entity-scoped span helper."""

    def __init__(self, documents: list[dict[str, Any]]):
        self.documents = [
            doc for doc in (documents or []) if isinstance(doc, dict) and doc.get("doc_id")
        ]
        self.by_id: dict[str, dict[str, Any]] = {
            str(doc["doc_id"]): doc for doc in self.documents
        }
        self.aliases: list[tuple[str, str]] = []
        self.group_docs: dict[str, list[str]] = {}
        self.group_of: dict[str, str] = {}
        self.group_model_tokens: dict[str, set[str]] = {}
        seen: set[tuple[str, str]] = set()

        for doc in self.documents:
            doc_id = str(doc["doc_id"])
            base_doc_id = str(doc.get("translation_of") or doc_id)
            self.group_docs.setdefault(base_doc_id, [])
            if doc_id not in self.group_docs[base_doc_id]:
                self.group_docs[base_doc_id].append(doc_id)
            self.group_of[doc_id] = base_doc_id
            title = str(doc.get("title") or doc_id).strip()
            title_norm = " ".join(re.findall(r"[a-z0-9]+", title.lower()))
            if not title_norm:
                continue
            words = title_norm.split()
            if base_doc_id not in self.group_model_tokens:
                self.group_model_tokens[base_doc_id] = set(words)
            else:
                self.group_model_tokens[base_doc_id].update(words)
            prefix_tokens: list[str] = []
            for word in words:
                if any(char.isdigit() for char in word):
                    break
                prefix_tokens.append(word)
            candidates = {title_norm}
            if len(words) >= 2:
                candidates.add(" ".join(words[:2]))
            if prefix_tokens:
                candidates.add(" ".join(prefix_tokens))
                candidates.add(prefix_tokens[0])
            metadata = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
            if metadata.get("brand"):
                brand_norm = " ".join(
                    re.findall(r"[a-z0-9]+", str(metadata["brand"]).lower())
                )
                if brand_norm:
                    candidates.add(brand_norm)
            for alias in sorted(candidates):
                key = (alias, doc_id)
                if key not in seen and alias:
                    seen.add(key)
                    self.aliases.append((alias, doc_id))

        self.aliases.sort(key=lambda item: (-len(item[0]), item[0], item[1]))

    def _owners_for_span(self, span: tuple[int, int], alias_spans: list[tuple[int, int, str]]) -> set[str]:
        """Return only entities explicitly overlapped or immediately adjacent to a token.

        A global-nearest fallback would let an unowned/other-entity variant token
        contaminate an unrelated entity in multi-entity questions.
        """
        start, end = span
        owners = {
            group
            for a_start, a_end, group in alias_spans
            if a_start < end and start < a_end
        }
        if owners:
            return owners
        preceding = {
            group
            for _a_start, a_end, group in alias_spans
            if 0 <= start - a_end <= 1
        }
        if preceding:
            return preceding
        following = {
            group
            for a_start, _a_end, group in alias_spans
            if 0 <= a_start - end <= 1
        }
        return following

    def _variant_token_spans(self, question_norm: str, known_names: set[str]) -> list[tuple[str, tuple[int, int]]]:
        tokens: list[tuple[str, tuple[int, int]]] = []
        seen_spans: set[tuple[int, int]] = set()
        patterns = [
            r"\b([a-z]{4,})\s+(\d{1,4})([a-z]{0,4})\b",
            r"\b([a-z]{4,})\s*(x\d+[a-z]*)\b",
            r"\b(x\d+[a-z]*)\b",
            r"\b([a-z]{1,4}\d{2,4}[a-z]*)\b",
            r"\b(\d+(?:\.\d+)?(?:ml|kg|mm|cm|gb|tb|mah|l|g))\b",
            r"\b(\d{1,4}\s*(?:bags|pcs|pieces|pack|tablets|capsules|sheets))\b",
        ]
        variant_unit_re = re.compile(r"^\d+(?:\.\d+)?(?:ml|kg|mm|cm|gb|tb|mah)$", re.I)
        for pattern in patterns:
            for match in re.finditer(pattern, question_norm, flags=re.I):
                token_text = match.group(0).lower()
                if pattern == patterns[0]:
                    first_word = match.group(1).lower()
                    number_part = match.group(2)
                    suffix = (match.group(3) or "").lower()
                    if first_word in GENERIC_CAPACITY_WORDS and suffix:
                        continue
                    if not suffix and first_word not in known_names:
                        continue
                if pattern == patterns[3] and variant_unit_re.match(token_text):
                    continue
                if pattern == patterns[4]:
                    pass
                start, end = match.span()
                if (start, end) in seen_spans:
                    continue
                seen_spans.add((start, end))
                tokens.append((token_text, (start, end)))
        token_texts = {token for token, _span in tokens}
        filtered: list[tuple[str, tuple[int, int]]] = []
        for token, span in tokens:
            parts = set(token.split())
            has_shorter = any(
                other != token
                and len(other.split()) < len(parts)
                and set(other.split()).issubset(parts)
                for other in token_texts
            )
            if not has_shorter:
                filtered.append((token, span))
        return filtered

    def match_entities(self, question: str) -> list[dict[str, Any]]:
        if not isinstance(question, str) or not question.strip():
            return []
        question_norm = " ".join(re.findall(r"[a-z0-9]+", question.lower()))
        matched: dict[str, dict[str, Any]] = {}
        alias_spans: list[tuple[int, int, str]] = []
        first_positions: dict[str, int] = {}
        for alias, doc_id in self.aliases:
            if not alias:
                continue
            pattern = re.compile(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])")
            for match in pattern.finditer(question_norm):
                group = self.group_of.get(doc_id)
                if group not in self.group_docs:
                    continue
                alias_spans.append((match.start(), match.end(), group))
                first_positions[group] = min(
                    first_positions.get(group, match.start()), match.start()
                )
                entry = matched.setdefault(
                    group,
                    {
                        "group": group,
                        "doc_ids": list(self.group_docs[group]),
                        "label": str(self.by_id[doc_id].get("title") or group),
                        "aliases": [],
                        "requested_tokens": [],
                        "variant_conflict": False,
                    },
                )
                if alias not in entry["aliases"]:
                    entry["aliases"].append(alias)
                if not entry.get("label") or entry["label"] == group:
                    entry["label"] = str(self.by_id[doc_id].get("title") or group)

        known_names: set[str] = set()
        for group, entry in matched.items():
            for doc_id in entry["doc_ids"]:
                doc = self.by_id.get(doc_id, {})
                title_words = re.findall(r"[a-z0-9]+", str(doc.get("title") or "").lower())
                if title_words:
                    known_names.add(title_words[0])
                metadata = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
                for token in re.findall(r"[a-z0-9]+", str(metadata.get("brand") or "").lower()):
                    known_names.add(token)

        token_spans = self._variant_token_spans(question_norm, known_names)
        for group, entry in matched.items():
            known_tokens = self.group_model_tokens.get(group, set())
            owned_conflicts: list[str] = []
            for token, span in token_spans:
                token_text = re.sub(r"\s+", " ", token.strip().lower())
                if token_text in known_tokens:
                    continue
                token_parts = re.findall(r"[a-z]+\d+[a-z]*|\d+[a-z]+|\d+", token_text)
                variant_parts = [
                    part for part in token_parts if any(char.isdigit() for char in part)
                ]
                if variant_parts and all(part in known_tokens for part in variant_parts):
                    continue
                owners = self._owners_for_span(span, alias_spans)
                if group not in owners:
                    continue
                if token_text not in owned_conflicts:
                    owned_conflicts.append(token_text)
            entry["requested_tokens"] = sorted(owned_conflicts)
            entry["variant_conflict"] = bool(owned_conflicts)

        return sorted(matched.values(), key=lambda e: (first_positions.get(e["group"], 10**9), e["group"]))

    def entity_groups_in(self, text: Any) -> set[str]:
        if not isinstance(text, str) or not text.strip():
            return set()
        normed = " ".join(re.findall(r"[a-z0-9]+", text.lower()))
        padded = f" {normed} "
        groups: set[str] = set()
        for alias, doc_id in self.aliases:
            if alias and f" {alias} " in padded:
                group = self.group_of.get(doc_id)
                if group:
                    groups.add(group)
        return groups

    def alias_spans_for_entities(
        self, normed_answer: str, entities: list[dict[str, Any]]
    ) -> list[tuple[int, int, str]]:
        spans: list[tuple[int, int, str]] = []
        for entity in entities:
            aliases = set(entity.get("aliases") or [])
            for doc_id in entity.get("doc_ids") or []:
                for alias, alias_doc_id in self.aliases:
                    if alias_doc_id == doc_id:
                        aliases.add(alias)
            for alias in aliases:
                if not alias:
                    continue
                pattern = re.compile(
                    r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])"
                )
                for match in pattern.finditer(normed_answer):
                    spans.append((match.start(), match.end(), entity["group"]))
        return sorted(set(spans))

    def _known_names_for_entities(self, entities: list[dict[str, Any]]) -> set[str]:
        known_names: set[str] = set()
        for entity in entities or []:
            for doc_id in entity.get("doc_ids") or []:
                doc = self.by_id.get(str(doc_id), {})
                title_words = re.findall(
                    r"[a-z0-9]+", str(doc.get("title") or "").lower()
                )
                if title_words:
                    known_names.add(title_words[0])
                metadata = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
                for token in re.findall(
                    r"[a-z0-9]+", str(metadata.get("brand") or "").lower()
                ):
                    known_names.add(token)
        return known_names

    def _entity_variant_conflicts(
        self,
        text: str,
        entities: list[dict[str, Any]],
    ) -> dict[str, list[str]]:
        if not isinstance(text, str) or not text.strip() or not entities:
            return {}
        normed = " ".join(re.findall(r"[a-z0-9]+", text.lower()))
        alias_spans = self.alias_spans_for_entities(normed, entities)
        if not alias_spans:
            return {}
        known_names = self._known_names_for_entities(entities)
        tokens = self._variant_token_spans(normed, known_names)
        by_group = {entity["group"]: entity for entity in entities}
        conflicts: dict[str, set[str]] = {}
        for token, span in tokens:
            token_text = re.sub(r"\s+", " ", token.strip().lower())
            owners = self._owners_for_span(span, alias_spans)
            for group in owners:
                entity = by_group.get(group)
                if entity is None:
                    continue
                known_tokens = self.group_model_tokens.get(group, set())
                if token_text in known_tokens:
                    continue
                parts = re.findall(
                    r"[a-z]+\d+[a-z]*|\d+[a-z]+|\d+", token_text
                )
                variant_parts = [
                    part for part in parts if any(char.isdigit() for char in part)
                ]
                if variant_parts and all(part in known_tokens for part in variant_parts):
                    continue
                conflicts.setdefault(group, set()).add(token_text)
        return {
            group: sorted(values)
            for group, values in conflicts.items()
        }

    def variant_conflicts_in_answer(
        self,
        answer: str,
        entities: list[dict[str, Any]],
    ) -> dict[str, list[str]]:
        return self._entity_variant_conflicts(answer, entities)

    def unknown_model_tokens_in(self, text: str) -> list[str]:
        tokens = _model_tokens_in(text)
        if not tokens:
            return []
        known = set().union(*self.group_model_tokens.values()) if self.group_model_tokens else set()
        return sorted(token for token in tokens if token not in known)


class ContractCompatibleVerifier:
    """Shared support verification, public API, and safe action policy."""

    verifier_type = "base"
    check_scope_enabled = False
    check_language_enabled = False
    allow_question_expected_polarity = True

    def __init__(self, documents: list[dict[str, Any]] | None = None):
        if documents is None:
            documents = read_jsonl(DOCUMENTS_PATH)
        self.documents = [
            doc for doc in (documents or []) if isinstance(doc, dict) and doc.get("doc_id")
        ]
        self.docs = {str(doc["doc_id"]): doc for doc in self.documents}
        self.index = _DocumentIndex(self.documents)

    def parse_intent(self, question: str) -> dict[str, Any]:
        intent = parse_question_intent(question)
        question_text = question if isinstance(question, str) else ""
        intent["entities"] = self.index.match_entities(question_text)
        intent["unknown_model_tokens"] = self.index.unknown_model_tokens_in(
            question_text
        )
        return intent

    @staticmethod
    def _ask_needs_evidence(intent: dict[str, Any]) -> bool:
        return bool(
            intent.get("entities")
            or intent.get("attributes")
            or intent.get("polarity_question")
            or intent.get("categories")
        )

    @staticmethod
    def _mask_model_mentions(answer: str, entities: list[dict[str, Any]]) -> str:
        masked = answer if isinstance(answer, str) else ""
        for entity in entities or []:
            for doc_id in entity.get("doc_ids") or []:
                masked = re.sub(
                    re.escape(str(doc_id)), lambda _m: " " * len(_m.group(0)), masked, flags=re.I
                )
        return masked

    def _allowed_ids(self, citations: list[str], context_ids: list[str]) -> list[str]:
        allowed: list[str] = []
        for doc_id in [*citations, *context_ids]:
            if doc_id in self.docs and doc_id not in allowed:
                allowed.append(doc_id)
        return allowed

    def _entity_evidence_ids(
        self, entity: dict[str, Any], allowed: list[str]
    ) -> list[str]:
        direct = [doc_id for doc_id in (entity.get("doc_ids") or []) if doc_id in allowed]
        if direct:
            return direct
        group_docs = set(self.index.group_docs.get(entity.get("group"), []))
        return [doc_id for doc_id in allowed if doc_id in group_docs]

    def _source_fact(self, doc_id: str, attribute: str) -> dict[str, Any] | None:
        doc = self.docs.get(str(doc_id))
        if not doc:
            return None
        if attribute == "battery":
            text = str(doc.get("text") or "")
            match = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*mAh", text, re.I)
            if match:
                value = float(match.group(1).replace(",", ""))
                raw = match.group(0)
                return {
                    "doc_id": str(doc_id),
                    "attribute": attribute,
                    "family": "charge_mah",
                    "value": value,
                    "raw": raw,
                    "field": "text",
                }
            return None
        field_info = ATTRIBUTE_FIELD.get(attribute)
        if not field_info:
            return None
        field_name, family_name = field_info
        metadata = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
        raw_value = metadata.get(field_name)
        if raw_value is None:
            return None
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            return None
        return {
            "doc_id": str(doc_id),
            "attribute": attribute,
            "family": family_name,
            "value": value,
            "raw": str(raw_value),
            "field": field_name,
        }

    def _source_facts(
        self, evidence_ids: list[str], attribute: str
    ) -> list[dict[str, Any]]:
        facts: list[dict[str, Any]] = []
        seen: set[tuple[str, float]] = set()
        for doc_id in evidence_ids:
            fact = self._source_fact(doc_id, attribute)
            if not fact:
                continue
            key = (fact["family"], fact["value"])
            if key in seen:
                continue
            seen.add(key)
            facts.append(fact)
        return facts

    @staticmethod
    def _claim_matches(
        claim: dict[str, Any], fact: dict[str, Any]
    ) -> tuple[bool | None, str | None]:
        if claim.get("unparsed"):
            return None, "unparsed_claim_value"
        claim_family = claim.get("family")
        if claim_family and claim_family != fact.get("family"):
            return False, "unit_or_family_mismatch"
        claim_family = claim_family or fact.get("family")
        source_value = float(fact.get("value"))
        claim_value = claim.get("base_value")
        if claim_value is None:
            claim_value = claim.get("value")
        if claim_value is None:
            return None, "unparsed_claim_value"
        if abs(float(claim_value) - source_value) > 1e-6:
            return False, "value_mismatch"
        if claim_family != fact.get("family"):
            return False, "unit_or_family_mismatch"
        return True, None

    def _associate_claim(
        self,
        claim: dict[str, Any],
        answer_norm: str,
        entities: list[dict[str, Any]],
        allow_shared: bool = False,
    ) -> tuple[str | None, bool]:
        if not entities:
            return None, False
        if len(entities) == 1:
            return entities[0]["group"], False
        if has_both_marker(answer_norm) or allow_shared:
            return None, False
        spans = self.index.alias_spans_for_entities(answer_norm, entities)
        if not spans:
            return None, True
        start = int(claim.get("start", 0))
        before = [span for span in spans if span[1] <= start]
        if before:
            nearest = max(before, key=lambda item: item[1])
            return nearest[2], False
        after = [span for span in spans if span[0] >= start]
        if after:
            nearest = min(after, key=lambda item: item[0])
            return nearest[2], False
        return None, True

    def _check_abstention_support(
        self,
        intent: dict[str, Any],
        allowed: list[str],
        attributes: list[str],
        entities: list[dict[str, Any]],
    ) -> dict[str, Any]:
        evidence: list[dict[str, Any]] = []
        evidence_exists = False
        if entities:
            valid = True
            for entity in entities:
                if entity.get("variant_conflict"):
                    valid = False
                    break
                evidence_ids = self._entity_evidence_ids(entity, allowed)
                if not evidence_ids:
                    valid = False
                    break
                for attribute in attributes or [None]:
                    if attribute is None:
                        continue
                    facts = self._source_facts(evidence_ids, attribute)
                    if len(facts) != 1:
                        valid = False
                        break
                    evidence.append(facts[0])
                if not valid:
                    break
            evidence_exists = valid and bool(evidence)
        elif intent.get("categories") and attributes:
            category_ids = [
                doc_id
                for doc_id in allowed
                if str(self.docs.get(doc_id, {}).get("category")) in set(intent["categories"])
            ]
            if category_ids:
                valid = True
                for attribute in attributes:
                    facts = self._source_facts(category_ids, attribute)
                    if len(facts) != 1:
                        valid = False
                        break
                    evidence.append(facts[0])
                evidence_exists = valid and bool(evidence)

        if evidence_exists:
            return {
                "status": "unnecessary_abstention",
                "detail": "Answer abstained although supporting evidence exists in the retrieved context.",
                "evidence": evidence[:8],
                "evidence_exists": True,
            }
        return {
            "status": "abstained",
            "detail": "Abstention is acceptable without ground-truth access.",
            "evidence": allowed[:5],
            "evidence_exists": evidence_exists,
        }

    def _expected_polarity(
        self,
        question: str,
        attribute: str,
        fact: dict[str, Any],
    ) -> str:
        expected = (None, None)
        if self.allow_question_expected_polarity:
            expected = question_expected_value(question, attribute)
        if expected[0] is not None and expected[1] is not None:
            source_ok = (
                expected[0] == fact.get("family")
                and abs(float(expected[1]) - float(fact.get("value", 0))) < 1e-6
            )
        else:
            source_ok = float(fact.get("value", 0)) > 0
        return "yes" if source_ok else "no"

    def _check_polarity_support(
        self,
        intent: dict[str, Any],
        answer: str,
        citations: list[str],
        context_ids: list[str],
    ) -> dict[str, Any] | None:
        attributes = intent.get("attributes") or []
        if not attributes:
            return None
        if len(attributes) != 1:
            return {
                "status": "ambiguous",
                "detail": "Polarity question mentions multiple attributes.",
                "evidence": [],
            }
        attribute = attributes[0]
        answer_polarity = detect_polarity(answer)
        if answer_polarity == "unknown":
            return {
                "status": "insufficient",
                "detail": "Answer does not express a recognizable yes/no polarity.",
                "evidence": [],
            }
        allowed = self._allowed_ids(citations, context_ids)
        entities = intent.get("entities") or []
        expected_families: list[str] = []
        expected_values: list[float] = []
        evidence_facts: list[dict[str, Any]] = []
        targets: list[dict[str, Any] | None] = entities if entities else [None]
        for entity in targets:
            evidence_ids = self._entity_evidence_ids(entity, allowed) if entity else allowed
            facts = self._source_facts(evidence_ids, attribute)
            if not facts:
                return {
                    "status": "unsupported",
                    "detail": "No source fact found to verify the answer.",
                    "evidence": [],
                }
            if len(facts) > 1:
                return {
                    "status": "conflicting",
                    "detail": "Evidence contains conflicting source facts for the yes/no attribute.",
                    "evidence": facts[:8],
                }
            fact = facts[0]
            evidence_facts.append(fact)
            expected_families.append(
                self._expected_polarity(
                    intent.get("question") or "", attribute, fact
                )
            )
            expected_values.append(float(fact["value"]))

        if len(set(expected_families)) > 1:
            return {
                "status": "ambiguous",
                "detail": "Entities in this yes/no question have different source facts.",
                "evidence": evidence_facts[:8],
            }
        expected_polarity = expected_families[0]
        if answer_polarity == expected_polarity:
            return {
                "status": "supported",
                "detail": "Answer polarity matches the source fact.",
                "evidence": evidence_facts[:8],
            }
        return {
            "status": "contradictory",
            "detail": "Answer polarity conflicts with the source fact.",
            "evidence": evidence_facts[:8],
            "expected_polarity": expected_polarity,
            "answer_polarity": answer_polarity,
        }

    def check_support(
        self,
        intent: dict[str, Any],
        answer: str,
        citations: list[str],
        context_ids: list[str],
        abstain: bool = False,
    ) -> dict[str, Any]:
        question = intent.get("question") or ""
        attributes = intent.get("attributes") or []
        entities = intent.get("entities") or []
        allowed = self._allowed_ids(citations, context_ids)

        if abstain:
            return self._check_abstention_support(intent, allowed, attributes, entities)

        if intent.get("off_domain_question"):
            return {
                "status": "abstained" if detect_abstention(answer) else "not_checked",
                "detail": "Off-domain question; only abstention is acceptable.",
                "evidence": [],
            }

        if intent.get("polarity_question"):
            polarity = self._check_polarity_support(
                intent, answer, citations, context_ids
            )
            if polarity is not None:
                return polarity

        masked_answer = self._mask_model_mentions(answer, entities)
        answer_norm = masked_answer.lower()
        claims = extract_numeric_claims(masked_answer, attributes)
        if entities:
            alias_spans = self.index.alias_spans_for_entities(answer_norm, entities)
            claims = [
                claim
                for claim in claims
                if not any(
                    start <= int(claim.get("start", 0))
                    and int(claim.get("end", 0)) <= end
                    for start, end, _group in alias_spans
                )
            ]

        if not attributes:
            if claims:
                return {
                    "status": "not_checked",
                    "detail": "Question does not name a checkable numeric attribute.",
                    "evidence": [claim.get("raw", "") for claim in claims[:5]],
                    "claim_results": [],
                }
            return {
                "status": "uncertain",
                "detail": "No numeric attribute identified; manual review required.",
                "evidence": [],
                "claim_results": [],
            }

        if not claims:
            return {
                "status": "insufficient",
                "detail": "No numeric/attribute claim found in the answer.",
                "evidence": [],
                "claim_results": [],
            }

        if entities:
            pairs: list[tuple[dict[str, Any] | None, str]] = [
                (entity, attribute) for entity in entities for attribute in attributes
            ]
        else:
            pairs = [(None, attribute) for attribute in attributes]

        contradictions: list[dict[str, Any]] = []
        conflicting: list[dict[str, Any]] = []
        unsupported: list[dict[str, Any]] = []
        missing: list[dict[str, Any]] = []
        ambiguous: list[dict[str, Any]] = []
        claim_results: list[dict[str, Any]] = []
        consumed: set[int] = set()
        allow_shared = len(claims) == 1
        sequence_groups: dict[int, str] = {}
        if (
            entities
            and len(entities) > 1
            and len(attributes) == 1
            and not allow_shared
            and len(claims) == len(entities)
        ):
            spans = self.index.alias_spans_for_entities(answer_norm, entities)
            if spans:
                last_alias_end = max(span[1] for span in spans)
                ordered_claims = sorted(
                    enumerate(claims),
                    key=lambda item: int(item[1].get("start", 0)),
                )
                all_after_aliases = all(
                    int(claim.get("start", 0)) >= last_alias_end
                    for _index, claim in ordered_claims
                )
                if all_after_aliases:
                    first_start: dict[str, int] = {}
                    for start, _end, group in spans:
                        first_start[group] = min(
                            start, first_start.get(group, start)
                        )
                    ordered_groups = [
                        group
                        for group, _start in sorted(
                            first_start.items(), key=lambda item: item[1]
                        )
                    ]
                    if len(ordered_groups) == len(entities):
                        sequence_groups = {
                            index: ordered_groups[position]
                            for position, (index, _claim) in enumerate(
                                ordered_claims
                            )
                        }

        for entity, attribute in pairs:
            entity_label = entity["label"] if entity else None
            evidence_ids = self._entity_evidence_ids(entity, allowed) if entity else allowed
            facts = self._source_facts(evidence_ids, attribute)
            relevant: list[tuple[int, dict[str, Any]]] = []
            pair_ambiguous: list[dict[str, Any]] = []
            for index, claim in enumerate(claims):
                claim_attribute = claim.get("attribute")
                if claim_attribute is not None and claim_attribute != attribute:
                    continue
                if claim_attribute is None and len(attributes) != 1:
                    pair_ambiguous.append(
                        {
                            "claim": claim.get("raw"),
                            "attribute": attribute,
                            "reason": "ambiguous_attribute",
                        }
                    )
                    continue
                if entity is not None:
                    if index in sequence_groups:
                        if sequence_groups[index] != entity["group"]:
                            continue
                    else:
                        group, is_ambiguous = self._associate_claim(
                            claim, answer_norm, entities, allow_shared
                        )
                        if is_ambiguous:
                            pair_ambiguous.append(
                                {
                                    "claim": claim.get("raw"),
                                    "entity": entity_label,
                                    "attribute": attribute,
                                    "reason": "ambiguous_entity",
                                }
                            )
                            continue
                        if group is not None and group != entity["group"]:
                            continue
                relevant.append((index, claim))

            if len(facts) > 1:
                consumed.update(index for index, _ in relevant)
                conflicting.append(
                    {
                        "entity": entity_label,
                        "attribute": attribute,
                        "reason": "conflicting_source_facts",
                        "sources": [
                            {key: fact.get(key) for key in ("doc_id", "family", "value", "raw")}
                            for fact in facts
                        ],
                        "evidence_ids": evidence_ids[:8],
                    }
                )
                continue
            if not facts:
                consumed.update(index for index, _ in relevant)
                missing.append(
                    {"entity": entity_label, "attribute": attribute, "reason": "no_source_fact"}
                )
                continue

            source_fact = facts[0]
            if not relevant:
                if pair_ambiguous:
                    ambiguous.extend(pair_ambiguous)
                else:
                    missing.append(
                        {
                            "entity": entity_label,
                            "attribute": attribute,
                            "reason": "no_claim_for_attribute",
                        }
                    )
                continue

            for index, claim in relevant:
                consumed.add(index)
                matched, reason = self._claim_matches(claim, source_fact)
                claim_results.append(
                    {
                        "claim": claim.get("raw"),
                        "entity": entity_label,
                        "attribute": attribute,
                        "claim_value": claim.get("value"),
                        "claim_base_value": claim.get("base_value"),
                        "claim_family": claim.get("family"),
                        "source_value": source_fact.get("value"),
                        "source_family": source_fact.get("family"),
                        "source_doc": source_fact.get("doc_id"),
                        "matched": matched,
                        "reason": reason,
                    }
                )
                if matched is True:
                    continue
                contradictions.append(
                    {
                        "entity": entity_label,
                        "attribute": attribute,
                        "claim": claim.get("raw"),
                        "claim_value": claim.get("value"),
                        "claim_base_value": claim.get("base_value"),
                        "claim_family": claim.get("family"),
                        "source": source_fact.get("raw"),
                        "source_value": source_fact.get("value"),
                        "source_family": source_fact.get("family"),
                        "source_doc": source_fact.get("doc_id"),
                        "reason": reason or "value_mismatch",
                    }
                )

        extra_claims: list[tuple[int, dict[str, Any]]] = [
            (index, claim)
            for index, claim in enumerate(claims)
            if index not in consumed
        ]
        for index, claim in extra_claims:
            attribute = claim.get("attribute")
            if attribute in (None, *attributes):
                continue
            if entities:
                if len(entities) == 1:
                    target_entities: list[dict[str, Any] | None] = [entities[0]]
                else:
                    group, is_ambiguous = self._associate_claim(
                        claim, answer_norm, entities, False
                    )
                    if is_ambiguous or group is None:
                        ambiguous.append(
                            {
                                "claim": claim.get("raw"),
                                "attribute": attribute,
                                "reason": "ambiguous_entity",
                            }
                        )
                        continue
                    target_entities = [e for e in entities if e["group"] == group]
            else:
                target_entities = [None]

            for entity in target_entities:
                evidence_ids = (
                    self._entity_evidence_ids(entity, allowed) if entity else allowed
                )
                facts = self._source_facts(evidence_ids, attribute)
                entity_label = entity["label"] if entity else None
                if len(facts) > 1:
                    conflicting.append(
                        {
                            "entity": entity_label,
                            "attribute": attribute,
                            "claim": claim.get("raw"),
                            "reason": "conflicting_source_facts",
                            "sources": [
                                {key: fact.get(key) for key in ("doc_id", "family", "value", "raw")}
                                for fact in facts
                            ],
                        }
                    )
                    break
                if not facts:
                    unsupported.append(
                        {
                            "entity": entity_label,
                            "attribute": attribute,
                            "claim": claim.get("raw"),
                            "reason": "no_source_fact_for_claim",
                        }
                    )
                    break
                source_fact = facts[0]
                matched, reason = self._claim_matches(claim, source_fact)
                claim_results.append(
                    {
                        "claim": claim.get("raw"),
                        "entity": entity_label,
                        "attribute": attribute,
                        "claim_value": claim.get("value"),
                        "claim_base_value": claim.get("base_value"),
                        "claim_family": claim.get("family"),
                        "source_value": source_fact.get("value"),
                        "source_family": source_fact.get("family"),
                        "source_doc": source_fact.get("doc_id"),
                        "matched": matched,
                        "reason": reason,
                    }
                )
                if matched is False:
                    contradictions.append(
                        {
                            "entity": entity_label,
                            "attribute": attribute,
                            "claim": claim.get("raw"),
                            "claim_value": claim.get("value"),
                            "claim_base_value": claim.get("base_value"),
                            "claim_family": claim.get("family"),
                            "source": source_fact.get("raw"),
                            "source_value": source_fact.get("value"),
                            "source_family": source_fact.get("family"),
                            "source_doc": source_fact.get("doc_id"),
                            "reason": reason or "value_mismatch",
                        }
                    )
                    break

        if conflicting:
            doc_ids = sorted(
                {
                    source.get("doc_id")
                    for item in conflicting
                    for source in (item.get("sources") or [])
                    if source.get("doc_id")
                }
            )
            return {
                "status": "conflicting",
                "detail": "Retrieved sources disagree about the requested attribute; safe abstention required.",
                "evidence": conflicting[:8],
                "evidence_ids": doc_ids,
                "claim_results": claim_results,
            }
        if contradictions:
            return {
                "status": "contradictory",
                "detail": "One or more answer claims contradict the cited evidence.",
                "evidence": contradictions[:8],
                "claim_results": claim_results,
            }
        if unsupported:
            return {
                "status": "unsupported",
                "detail": "One or more answer claims are not supported by the cited evidence.",
                "evidence": unsupported[:8],
                "claim_results": claim_results,
            }
        if ambiguous:
            return {
                "status": "ambiguous",
                "detail": "Claims could not be matched to a single entity/attribute.",
                "evidence": ambiguous[:8],
                "claim_results": claim_results,
            }
        if missing:
            return {
                "status": "insufficient",
                "detail": "No grounded evidence fact was found for a requested attribute/entity.",
                "evidence": missing[:8],
                "claim_results": claim_results,
            }
        return {
            "status": "supported",
            "detail": "All answer claims match the cited evidence.",
            "evidence": [claim_result for claim_result in claim_results],
            "claim_results": claim_results,
        }

    def check_scope(
        self,
        intent: dict[str, Any],
        answer: str,
        citations: list[str],
        context_ids: list[str],
        abstain: bool = False,
    ) -> dict[str, Any]:
        return {
            "status": "not_checked",
            "detail": "Scope check is disabled for this verifier profile.",
            "evidence": [],
        }

    def check_language(
        self,
        question: str,
        answer: str,
        intent: dict[str, Any],
        target_language: str | None = None,
        abstain: bool = False,
        available: bool = True,
    ) -> dict[str, Any]:
        question_text = question if isinstance(question, str) else ""
        resolved = detect_language(question_text, target_language)
        if not self.check_language_enabled:
            return {
                "status": "not_checked",
                "detail": "Language check is disabled for this verifier profile.",
                "target_language": resolved,
                "answer_language": None,
            }
        if abstain:
            return {
                "status": "not_checked",
                "detail": "Language check is not applied to canonical abstentions.",
                "target_language": resolved,
                "answer_language": None,
            }
        if not available:
            return {
                "status": "not_checked",
                "detail": "Language check is not applied to unavailable/malformed answers.",
                "target_language": resolved,
                "answer_language": None,
            }
        attributes = intent.get("attributes") or []
        if not attributes:
            return {
                "status": "not_checked",
                "detail": "No deterministic attribute target is available for language matching.",
                "target_language": resolved,
                "answer_language": None,
            }
        status, detected = classify_answer_language(answer, resolved)
        if status == "matched":
            detail = "Answer language matches the requested language."
        elif status == "neutral":
            detail = "Answer is language-neutral (numeric/unit only) and acceptable."
        elif status == "mismatch":
            detail = (
                "Answer language does not match the requested language "
                f"({resolved}); detected {detected}."
            )
        else:
            detail = "Language match could not be evaluated."
        return {
            "status": status,
            "detail": detail,
            "target_language": resolved,
            "answer_language": detected or None,
        }

    @staticmethod
    def _decide_action(
        parse_failed: bool,
        abstain: bool,
        support: dict[str, Any],
        scope: dict[str, Any],
        language_check: dict[str, Any] | None = None,
    ) -> str:
        if parse_failed:
            return "review"
        support_status = str(support.get("status") or "")
        scope_status = str(scope.get("status") or "")
        language_status = str((language_check or {}).get("status") or "not_checked")
        if abstain:
            if scope_status == "absent_target":
                return "accept"
            if support_status == "unnecessary_abstention":
                return "flag_support"
            if support_status == "abstained":
                return "accept"
            return "review"
        if scope_status in {
            "wrong_entity",
            "wrong_category",
            "wrong_attribute",
            "absent_target",
        }:
            return "flag_scope"
        if support_status in {
            "conflicting",
            "contradictory",
            "unsupported",
            "insufficient",
            "unnecessary_abstention",
        }:
            return "flag_support"
        if support_status == "ambiguous":
            return "review"
        if support_status == "supported":
            if scope_status in {"relevant", "not_checked"}:
                if language_status == "mismatch":
                    return "flag_language"
                return "accept"
            return "review"
        if support_status == "not_checked":
            if scope_status in {"relevant", "not_checked"}:
                if language_status == "mismatch":
                    return "flag_language"
                return "accept"
            if language_status == "mismatch":
                return "flag_language"
            return "accept"
        return "review"

    def _verify(
        self,
        question: str,
        answer: Any,
        citations: Any = None,
        context_doc_ids: Any = None,
        parse_ok: bool = True,
        raw_response: Any = None,
        qid: str | None = None,
        language: str | None = None,
    ) -> dict[str, Any]:
        question_text = question if isinstance(question, str) else ("" if question is None else str(question))
        raw_answer, input_malformed = _normalise_answer_input(answer)
        parse_ok_bool = bool(parse_ok) if parse_ok is not None else False
        effective_parse_ok = parse_ok_bool and not input_malformed
        recovered_answer, did_recover = recover_answer(raw_answer, effective_parse_ok)
        format_warning = bool((not parse_ok_bool and raw_response is not None) or input_malformed)
        if not effective_parse_ok and not raw_answer.strip():
            available = False
        else:
            available = effective_parse_ok or did_recover

        intent = self.parse_intent(question_text)
        abstain = detect_abstention(recovered_answer)
        citation_list = _as_id_list(citations)
        context_list = _as_id_list(context_doc_ids)
        support = self.check_support(
            intent, recovered_answer, citation_list, context_list, abstain=abstain
        )
        if self.check_scope_enabled:
            scope = self.check_scope(
                intent, recovered_answer, citation_list, context_list, abstain=abstain
            )
        else:
            scope = {
                "status": "not_checked",
                "detail": "Support-only baseline does not check question-evidence scope.",
                "evidence": [],
            }
        language_check = self.check_language(
            question=question_text,
            answer=recovered_answer,
            intent=intent,
            target_language=language,
            abstain=abstain,
            available=available,
        )
        action = self._decide_action(
            not available, abstain, support, scope, language_check
        )
        flagged = action != "accept"
        language_result = language_check.get("target_language") or detect_language(
            question_text, language
        )
        return {
            "verifier_version": VERIFIER_VERSION,
            "verifier_type": self.verifier_type,
            "qid": qid,
            "question_id": qid,
            "question": question_text,
            "language": language_result,
            "question_attributes": intent.get("attributes", []),
            "intent": intent,
            "parse_ok": parse_ok_bool,
            "response_parse_ok": parse_ok_bool,
            "format_warning": format_warning,
            "response_format_warning": format_warning,
            "answer_available": available,
            "answered_after_recovery": did_recover,
            "answer": recovered_answer,
            "abstains": abstain,
            "support": support,
            "scope": scope,
            "language_check": language_check,
            "support_check": support,
            "scope_check": scope,
            "action": action,
            "flagged": flagged,
            "used_ground_truth": False,
        }

    def verify(
        self,
        question: str,
        answer: Any,
        citations: Any = None,
        context_doc_ids: Any = None,
        parse_ok: bool = True,
        raw_response: Any = None,
        qid: str | None = None,
        language: str | None = None,
    ) -> dict[str, Any]:
        return self._verify(
            question=question,
            answer=answer,
            citations=citations,
            context_doc_ids=context_doc_ids,
            parse_ok=parse_ok,
            raw_response=raw_response,
            qid=qid,
            language=language,
        )


class SupportOnlyVerifier(ContractCompatibleVerifier):
    """Arm B verifier: support-only checks, no question-evidence scope check."""

    verifier_type = "support_only_v1"
    check_scope_enabled = False


class ContextAwareVerifier(ContractCompatibleVerifier):
    """Arms C/D verifier: support plus entity/attribute evidence scope."""

    verifier_type = "context_aware"
    check_scope_enabled = True
    check_language_enabled = True

    def check_scope(
        self,
        intent: dict[str, Any],
        answer: str,
        citations: list[str],
        context_ids: list[str],
        abstain: bool = False,
    ) -> dict[str, Any]:
        if abstain:
            attributes = intent.get("attributes") or []
            entities = intent.get("entities") or []
            if entities:
                for entity in entities:
                    if entity.get("variant_conflict"):
                        return {
                            "status": "absent_target",
                            "detail": "Question asks about a parameter variant of a known entity that is not present in the indexed evidence.",
                            "evidence": entity.get("requested_tokens") or [],
                        }
                return {
                    "status": "not_applicable",
                    "detail": "Abstention is allowed by support verification.",
                    "evidence": [],
                }
            if intent.get("absent_category"):
                return {
                    "status": "absent_target",
                    "detail": "Question asks about a category not present in the documents.",
                    "evidence": [intent["absent_category"]],
                }
            return {
                "status": "not_applicable",
                "detail": "Abstention is allowed by support verification.",
                "evidence": [],
            }

        attributes = intent.get("attributes") or []
        entities = intent.get("entities") or []
        allowed = self._allowed_ids(citations, context_ids)

        if intent.get("absent_category") and not entities:
            return {
                "status": "absent_target",
                "detail": "Question asks about a category not present in the documents.",
                "evidence": [intent["absent_category"]],
            }

        if intent.get("unknown_model_tokens"):
            return {
                "status": "wrong_entity",
                "detail": "Question names a model variant that is not present in the indexed evidence.",
                "evidence": list(intent["unknown_model_tokens"]),
            }

        for attribute in attributes:
            question_values: list[tuple[float, str]] = []
            for match in re.finditer(
                r"(\d+(?:\.\d+)?)\s*("
                + "|".join(
                    re.escape(term)
                    for family in UNIT_TERMS.values()
                    for term in sorted(family, key=len, reverse=True)
                    if term
                )
                + ")",
                intent.get("question") or "",
                flags=re.I,
            ):
                try:
                    value = float(match.group(1))
                except ValueError:
                    continue
                unit = _find_unit(match.group(2).lower())
                if not unit:
                    continue
                canonical_family, multiplier = UNIT_FAMILY.get(unit, (None, 1))
                if canonical_family:
                    question_values.append((value * multiplier, canonical_family))
            expected = question_expected_value(intent.get("question") or "", attribute)
            if not question_values and expected[0] is not None:
                question_values.append((float(expected[1]), expected[0]))
            attribute_family = ATTRIBUTE_FIELD.get(attribute, (None, None))[1]
            for value, family in question_values:
                if attribute_family and family != attribute_family:
                    continue
                if not allowed:
                    continue
                if any(
                    fact["family"] == family
                    and abs(float(fact["value"]) - value) < 1e-6
                    for doc_id in allowed
                    for fact in self._source_facts([doc_id], attribute)
                ):
                    continue
                for doc_id in allowed:
                    doc = self.docs.get(doc_id, {})
                    doc_text = str(doc.get("text") or "")
                    doc_tokens = str(doc_text).split()
                    if doc_tokens and doc_tokens[0].lower() != doc_id.lower():
                        doc_text = f"{doc_id} {doc_text}"
                    if not self._text_mentions_param(doc_text, value, family):
                        continue
                    text_entities = self.index.entity_groups_in(doc_text)
                    if entities and (text_entities - {e["group"] for e in entities}):
                        continue
                    if attributes and not any(
                        any(term in doc_text.lower() for term in ATTRIBUTE_TERMS.get(attr, []))
                        for attr in attributes
                    ):
                        continue
                    return {
                        "status": "wrong_attribute",
                        "detail": "Cited evidence discusses a different parameter value (capacity/price/duration) than the one asked about.",
                        "evidence": [
                            {"doc_id": doc_id, "parameter_value": value, "family": family}
                        ],
                    }

        if entities:
            allowed_groups = {entity["group"] for entity in entities}
            cited_groups: set[str] = set()
            for doc_id in allowed:
                cited_groups |= self.index.entity_groups_in(doc_id)
                doc = self.docs.get(doc_id, {})
                doc_text = str(doc.get("text") or "")
                doc_tokens = str(doc_text).split()
                if doc_tokens and doc_tokens[0].lower() != doc_id.lower():
                    doc_text = f"{doc_id} {doc_text}"
                cited_groups |= self.index.entity_groups_in(doc_text)
            for doc_id in citations:
                doc = self.docs.get(doc_id, {})
                title = str(doc.get("title") or "")
                if title:
                    cited_groups |= self.index.entity_groups_in(title)

            if not (cited_groups & allowed_groups):
                if not allowed:
                    return {
                        "status": "unverified",
                        "detail": "No retrieved document IDs were available to verify entity scope.",
                        "evidence": [],
                    }
                return {
                    "status": "wrong_entity",
                    "detail": "Cited evidence is about a different entity than the one asked about.",
                    "evidence": [
                        {
                            "requested_entities": [entity["label"] for entity in entities],
                            "cited_doc_ids": list(citations),
                            "context_doc_ids": list(context_ids),
                        }
                    ],
                }

        for entity in entities:
            if entity.get("variant_conflict"):
                return {
                    "status": "wrong_entity",
                    "detail": "Question asks about a parameter variant of a known entity that is not present in the indexed evidence.",
                    "evidence": entity.get("requested_tokens") or [],
                }

        answer_text = answer if isinstance(answer, str) else ""
        if entities and answer_text:
            answer_unknown_tokens = self.index.unknown_model_tokens_in(answer_text)
            if answer_unknown_tokens:
                return {
                    "status": "wrong_entity",
                    "detail": "Answer names a model variant that is not present in the indexed evidence.",
                    "evidence": answer_unknown_tokens,
                }
            answer_variant_conflicts = self.index.variant_conflicts_in_answer(
                answer_text, entities
            )
            if answer_variant_conflicts:
                return {
                    "status": "wrong_entity",
                    "detail": "Answer names a parameter variant of the requested entity that is not present in the indexed evidence.",
                    "evidence": [
                        {"entity": group, "conflicting_tokens": tokens}
                        for group, tokens in sorted(answer_variant_conflicts.items())
                    ],
                }

        if intent.get("absent_category"):
            return {
                "status": "absent_target",
                "detail": "Question asks about a category not present in the documents.",
                "evidence": [intent["absent_category"]],
            }

        if intent.get("categories"):
            if not allowed:
                return {
                    "status": "unverified",
                    "detail": "No retrieved document IDs were available to verify category scope.",
                    "evidence": [],
                }
            requested_categories = set(intent["categories"])
            evidence_categories = {
                str(self.docs.get(doc_id, {}).get("category"))
                for doc_id in allowed
                if doc_id in self.docs
            }
            if not (requested_categories & evidence_categories):
                answer_norm = " ".join(re.findall(r"[a-z0-9]+", (answer or "").lower())) if isinstance(answer, str) else ""
                answer_category = self._answer_category(answer_norm, requested_categories)
                if answer_category and answer_category not in requested_categories:
                    return {
                        "status": "wrong_category",
                        "detail": "Answer names a category other than the one requested.",
                        "evidence": [{"answer_category": answer_category, "requested": sorted(requested_categories)}],
                    }
                return {
                    "status": "wrong_category",
                    "detail": "Cited evidence is from a category other than the one requested.",
                    "evidence": [{"evidence_categories": sorted(c for c in evidence_categories if c), "requested": sorted(requested_categories)}],
                }

        if entities:
            answer_norm = " ".join(re.findall(r"[a-z0-9]+", (answer or "").lower())) if isinstance(answer, str) else ""
            answer_groups = self.index.entity_groups_in(answer_norm)
            if answer_groups and not (answer_groups & allowed_groups):
                return {
                    "status": "wrong_entity",
                    "detail": "Answer names an entity whose documents were not cited or retrieved.",
                    "evidence": [{"answer_entities": sorted(answer_groups), "requested_entities": sorted(allowed_groups)}],
                }
        if intent.get("polarity_question") and not allowed:
            return {
                "status": "unverified",
                "detail": "No retrieved document IDs were available to verify scope.",
                "evidence": [],
            }

        return {
            "status": "relevant",
            "detail": "Cited evidence is about the requested entity, attribute and category.",
            "evidence": allowed[:5],
        }

    @staticmethod
    def _answer_category(answer_norm: str, requested_categories: set[str]) -> str | None:
        padded = f" {answer_norm} "
        for category, terms in CATEGORY_TERMS.items():
            if category in requested_categories:
                continue
            for term in terms:
                normalized_term = " ".join(
                    re.findall(r"[a-z0-9]+", str(term).lower())
                )
                if normalized_term and f" {normalized_term} " in padded:
                    return category
        return None

    @staticmethod
    def _text_mentions_param(doc_text: str, value: float, family: str) -> bool:
        unit_keys = [
            key
            for key, (canonical_family, _multiplier) in UNIT_FAMILY.items()
            if canonical_family == family
        ]
        terms: list[str] = []
        for key in unit_keys:
            terms.extend(UNIT_TERMS.get(key, []))
        symbols = ["₹", "rs", "inr", "rs."] if family == "money_inr" else []
        for candidate in [*terms, *symbols]:
            if not candidate:
                continue
            escaped = re.escape(candidate)
            if re.search(
                r"(?<![\w])" + re.escape(str(int(value) if float(value).is_integer() else value))
                + r"(?:\.0+)?\s*" + escaped,
                doc_text,
                flags=re.I,
            ):
                return True
            if family == "money_inr" and candidate in symbols:
                for number in re.finditer(r"(?:₹|rs\.?|inr)\s*(\d+(?:,\d+)*(?:\.\d+)?)", doc_text, re.I):
                    parsed = float(number.group(1).replace(",", ""))
                    if abs(parsed - value) < 1e-6:
                        return True
        return False

    def _group_claims(self, answer_norm: str, entity: dict[str, Any]) -> list[dict[str, Any]]:
        spans = self.index.alias_spans_for_entities(answer_norm, [entity])
        if not spans:
            return []
        claims = [
            claim
            for claim in extract_numeric_claims(answer_norm, [])
            if not any(
                start <= int(claim.get("start", 0)) and int(claim.get("end", 0)) <= end
                for start, end, _group in spans
            )
        ]
        result = []
        for claim in claims:
            start = int(claim.get("start", 0))
            before = [span for span in spans if span[1] <= start]
            if before:
                nearest = max(before, key=lambda item: item[1])
                if nearest[2] == entity["group"]:
                    result.append(claim)
            else:
                after = [span for span in spans if span[0] >= start]
                if after:
                    nearest = min(after, key=lambda item: item[0])
                    if nearest[2] == entity["group"]:
                        result.append(claim)
        return result


class VerifierV2(ContextAwareVerifier):
    """Backward-compatible alias for the upgraded context-aware verifier."""

    verifier_type = "part_b_v2"


class HybridSemanticMixin:
    """Optional Qwen-assisted semantic layer over the deterministic verifier.

    Deterministic checks remain authoritative.  Validated semantic output can
    rescue a non-numeric/complex answer that deterministic extraction could
    not align, or report a grounded contradiction; numerical contradictions
    and scope guards are never overridden.
    """

    verifier_version = HYBRID_VERIFIER_VERSION

    def __init__(
        self,
        documents: list[dict[str, Any]] | None = None,
        semantic_engine: Any | None = None,
        semantic_policy: str = DEFAULT_SEMANTIC_POLICY,
    ):
        super().__init__(documents)
        self.semantic_engine = semantic_engine
        self.semantic_policy = (semantic_policy or DEFAULT_SEMANTIC_POLICY).lower()

    def _semantic_available(self) -> bool:
        return (
            self.semantic_engine is not None
            and callable(getattr(self.semantic_engine, "analyze", None))
            and bool(getattr(self.semantic_engine, "available", True))
        )

    def _should_analyze(
        self,
        out: dict[str, Any],
        claims: list[dict[str, Any]],
        signals: dict[str, Any],
    ) -> bool:
        if not self._semantic_available() or self.semantic_policy == "off":
            return False
        if out.get("abstains") or not out.get("answer_available", True):
            return False
        if self.semantic_policy == "always":
            return True
        intent = out.get("intent") or {}
        if intent.get("off_domain_question"):
            return False
        scope_status = str((out.get("scope") or {}).get("status") or "")
        if scope_status in {
            "wrong_entity",
            "wrong_category",
            "wrong_attribute",
            "absent_target",
        }:
            return False
        support_status = str((out.get("support") or {}).get("status") or "")
        if support_status in {
            "unsupported",
            "insufficient",
            "ambiguous",
            "uncertain",
            "not_checked",
        }:
            return True
        if support_status in {"contradictory", "conflicting"}:
            return False
        if signals.get("has_negation") or signals.get("mixed_script"):
            return True
        if support_status == "supported" and any(
            claim.get("kind") != "numeric" for claim in claims
        ):
            return True
        return False

    def _merge_semantic(
        self,
        out: dict[str, Any],
        analysis: dict[str, Any],
    ) -> dict[str, Any]:
        verdict = analysis.get("verdict")
        if not analysis.get("usable") or verdict not in {"SUPPORTED", "CONTRADICTED"}:
            out["semantic_effect"] = "none"
            return out
        support = dict(out.get("support") or {})
        base_status = str(support.get("status") or "")
        scope_status = str((out.get("scope") or {}).get("status") or "")
        if base_status in {"supported", "contradictory", "conflicting"}:
            out["semantic_effect"] = "none"
            return out
        if out.get("abstains") or scope_status in {
            "wrong_entity",
            "wrong_category",
            "wrong_attribute",
            "absent_target",
        }:
            out["semantic_effect"] = "none"
            return out
        if verdict == "SUPPORTED":
            support["status"] = "supported"
            support["detail"] = (
                "Semantic evidence verification: every extracted answer claim is "
                "entailed by a verbatim cited-evidence quote."
            )
            support["evidence"] = analysis.get("claims", [])[:8]
            support["evidence_ids"] = sorted({
                doc_id
                for claim in analysis.get("claims", [])
                for doc_id in claim.get("evidence_doc_ids", [])
            })
            support["semantic_verdict"] = "SUPPORTED"
            out["semantic_effect"] = "rescued_supported"
        else:
            support["status"] = "contradictory"
            support["detail"] = (
                "Semantic evidence verification: at least one answer claim is "
                "contradicted by a grounded evidence quote."
            )
            support["evidence"] = [
                claim
                for claim in analysis.get("claims", [])
                if claim.get("verdict") == "CONTRADICTED"
            ][:8]
            support["semantic_verdict"] = "CONTRADICTED"
            out["semantic_effect"] = "detected_contradiction"
        out["support"] = support
        out["support_check"] = support
        action = self._decide_action(
            not bool(out.get("answer_available", True)),
            bool(out.get("abstains", False)),
            support,
            out.get("scope") or {},
            out.get("language_check") or {},
        )
        out["action"] = action
        out["flagged"] = action != "accept"
        return out

    def _verify(
        self,
        question: str,
        answer: Any,
        citations: Any = None,
        context_doc_ids: Any = None,
        parse_ok: bool = True,
        raw_response: Any = None,
        qid: str | None = None,
        language: str | None = None,
    ) -> dict[str, Any]:
        out = super()._verify(
            question=question,
            answer=answer,
            citations=citations,
            context_doc_ids=context_doc_ids,
            parse_ok=parse_ok,
            raw_response=raw_response,
            qid=qid,
            language=language,
        )
        out["verifier_version"] = HYBRID_VERIFIER_VERSION
        out["verifier_mode"] = "hybrid_semantic"
        out["semantic_version"] = SEMANTIC_VERSION
        out["semantic_policy"] = self.semantic_policy
        claims = decompose_claims(
            out.get("answer") or "", out.get("intent") or {}, self
        )
        out["atomic_claims"] = claims
        signals = complexity_signals(out.get("answer") or "", claims)
        out["claim_complexity"] = signals
        allowed = self._allowed_ids(
            _as_id_list(citations), _as_id_list(context_doc_ids)
        )
        if not self._should_analyze(out, claims, signals):
            out["semantic_analysis"] = {
                "backend": getattr(self.semantic_engine, "name", None),
                "version": SEMANTIC_VERSION,
                "status": "not_escalated",
                "verdict": None,
                "usable": False,
                "claims": [],
                "rejected_claims": [],
                "reason": (
                    "semantic policy disabled"
                    if self.semantic_policy == "off"
                    else "deterministic result is conclusive or semantic engine unavailable"
                ),
            }
            out["semantic_effect"] = "none"
            return out
        evidence_docs = semantic_evidence_docs(self, allowed)
        try:
            raw_result = self.semantic_engine.analyze(
                question=out.get("question") or "",
                answer=out.get("answer") or "",
                intent=out.get("intent") or {},
                deterministic_claims=claims,
                evidence_docs=evidence_docs,
                language=out.get("language"),
            )
            analysis = validate_semantic_analysis(
                raw_result,
                self,
                out.get("intent") or {},
                out.get("answer") or "",
                allowed,
                evidence_docs,
            )
        except Exception as exc:
            analysis = {
                "backend": getattr(self.semantic_engine, "name", None),
                "version": SEMANTIC_VERSION,
                "status": "error",
                "verdict": "INSUFFICIENT",
                "valid": False,
                "usable": False,
                "claims": [],
                "rejected_claims": [],
                "reason": None,
                "error": f"{type(exc).__name__}: {exc}",
            }
        analysis["status"] = "escalated"
        out["semantic_analysis"] = analysis
        return self._merge_semantic(out, analysis)


class HybridSupportOnlyVerifier(HybridSemanticMixin, SupportOnlyVerifier):
    """Arm B hybrid profile: support-only safety gates with semantic rescue."""

    verifier_type = "support_only_v1_hybrid"


class HybridContextAwareVerifier(HybridSemanticMixin, ContextAwareVerifier):
    """Arms C/D hybrid profile: context-aware gates with semantic rescue."""

    verifier_type = "context_aware_hybrid"


def build_verifier(
    profile: str = "context_aware",
    documents: list[dict[str, Any]] | None = None,
    semantic_engine: Any | None = None,
    semantic_policy: str = DEFAULT_SEMANTIC_POLICY,
) -> ContractCompatibleVerifier:
    normalized = (profile or "context_aware").lower()
    hybrid = semantic_engine is not None and callable(
        getattr(semantic_engine, "analyze", None)
    )
    if normalized in {"support_only", "support_only_v1", "part_b_v1", "v1", "b", "support"}:
        if hybrid:
            return HybridSupportOnlyVerifier(
                documents,
                semantic_engine=semantic_engine,
                semantic_policy=semantic_policy,
            )
        return SupportOnlyVerifier(documents)
    if hybrid:
        return HybridContextAwareVerifier(
            documents,
            semantic_engine=semantic_engine,
            semantic_policy=semantic_policy,
        )
    return ContextAwareVerifier(documents)
