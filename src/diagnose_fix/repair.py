"""Deterministic, extractive repair for verifier-flagged answers.

No gold answers and no model calls are used. The repair reads only the question,
the candidate answer, citations/context and the product metadata already present
in the retrieved context documents. Output facts are localized to the question's
language when that language is one of the supported benchmark languages.
"""

from __future__ import annotations

import re
from typing import Any

from rag.prompting import ABSTAIN_PHRASE

from .claims import detect_abstention
from .language import detect_language, format_fact, localized_polarity
from .semantic import (
    DEFAULT_SEMANTIC_POLICY,
    SEMANTIC_VERSION,
    semantic_evidence_docs,
    validate_repair_proposal,
)
from .verifier import ContextAwareVerifier

REPAIR_VERSION = "part_b_v4_polarity_guard"

_VALID_FLAG_ACTIONS = {
    "flag_scope",
    "flag_support",
    "flag_language",
}

# Conditions, negations, and exclusions that make a simple metadata-based Yes/No
# repair unsafe (e.g., "returned without the box?", "warranty not cover water damage?").
_LATIN_CONDITION_RE = re.compile(
    r"\b(?:"
    # English negation & conditions
    r"not|no|never|cannot|can't|cant|don't|dont|doesn't|doesnt|isn't|isnt|aren't|arent|"
    r"won't|wont|wouldn't|wouldnt|without|after|before|within|unless|except|if|only|when|"
    r"once|even|still|already|neither|nor|non|"
    # English packaging / damage / coverage qualifiers
    r"box|packaging|package|opened|open|used|broken|damaged|damage|water|liquid|cracked|"
    r"receipt|invoice|bill|seal|tag|tags|accessories|missing|cover|covers|covered|"
    r"include|includes|included|free|partial|exchange|refund|defect|defective|"
    r"accident|accidental|physical|scratch|scratched|"
    # Tanglish negation & conditions
    r"illamal|illama|illadha|illatha|illa|illai|illaiya|illaya|"
    r"mudiyadha|mudiyatha|koodadha|pannaatha|pannatha|varaatha|"
    r"apram|apparam|appuram|piragu|munbu|munnadi|ulla|kulla|aana|aanal|mattum|"
    r"petti|thanni|tanni|odanja|udainja|"
    # Hinglish negation & conditions
    r"bina|baad|pehle|agar|nahi|nahin|mat|toota|khula|paani|dabba"
    r")\b",
    re.IGNORECASE,
)

_INDIC_CONDITION_TERMS = (
    # Tamil
    "இல்லாமல்", "இல்லாம", "இல்லை", "இல்லையா", "முடியாதா", "கூடாதா", "செய்யாதா", "வராதா",
    "பிறகு", "அப்புறம்", "அப்பறம்", "முன்பு", "உள்ளே", "ஆனால்", "என்றால்", "மட்டும்",
    "பாக்ஸ்", "பெட்டி", "தண்ணீர்", "நீர்", "சேதம்", "உடைந்த", "பயன்படுத்திய", "திறந்த",
    "ரசீது", "பில்", "கவர்",
    # Hindi
    "बिना", "बाद", "पहले", "अगर", "नहीं", "टूटा", "खुला", "पानी", "डब्बा",
    # Telugu
    "లేకుండా", "తర్వాత", "ముందు", "కాదా", "లేదా", "కాదు", "లేదు",
    # Kannada
    "ಇಲ್ಲದೆ", "ನಂತರ", "ಮುಂಚೆ", "ಅಲ್ಲವಾ", "ಇಲ್ಲವಾ", "ಬೇಡ",
)


def _strip_entity_mentions(question: str, entities: list[dict[str, Any]]) -> str:
    """Remove matched product names/aliases so model digits (e.g. X200, 100ml) don't trigger number guards."""
    remainder = question
    candidates: list[str] = []
    for entity in entities:
        label = entity.get("label")
        if isinstance(label, str) and label.strip():
            candidates.append(label.strip())
        for alias in entity.get("aliases") or []:
            if isinstance(alias, str) and alias.strip():
                candidates.append(alias.strip())
    for term in sorted(set(candidates), key=len, reverse=True):
        remainder = re.sub(re.escape(term), " ", remainder, flags=re.IGNORECASE)
    return remainder


def _polarity_repair_safe(
    question: str,
    entities: list[dict[str, Any]],
    attributes: list[str],
) -> tuple[bool, str | None]:
    """Allow extractive Yes/No repair only for plain returnability questions.

    Why: product metadata only records numeric return_days (e.g. 9 days) and
    cannot verify conditions like "without the box", "after 30 days", or
    "water damage". Abstaining prevents flipping a correct "No" into "Yes."
    """
    if attributes != ["return"]:
        return False, "polarity_condition_abstain"
    if not isinstance(question, str) or not question.strip():
        return False, "polarity_condition_abstain"

    remainder = _strip_entity_mentions(question, entities)
    if re.search(r"\d", remainder):
        return False, "polarity_condition_abstain"
    if _LATIN_CONDITION_RE.search(remainder):
        return False, "polarity_condition_abstain"
    for term in _INDIC_CONDITION_TERMS:
        if term in remainder:
            return False, "polarity_condition_abstain"
    return True, None


class ExtractiveRepair:
    def __init__(
        self,
        verifier: ContextAwareVerifier,
        semantic_engine: Any | None = None,
        semantic_policy: str = DEFAULT_SEMANTIC_POLICY,
    ):
        self.verifier = verifier
        self.semantic_engine = semantic_engine
        self.semantic_policy = (semantic_policy or DEFAULT_SEMANTIC_POLICY).lower()
        self.last_repair_details: dict[str, Any] = {}

    def _semantic_available(self) -> bool:
        return (
            self.semantic_engine is not None
            and callable(getattr(self.semantic_engine, "propose_repair", None))
            and bool(getattr(self.semantic_engine, "available", True))
        )

    def _try_semantic_repair(
        self,
        question: str,
        answer: str,
        citations: list[str],
        context_doc_ids: list[str],
        verifier_out: dict[str, Any],
        intent: dict[str, Any],
        language: str | None,
    ) -> tuple[str | None, dict[str, Any]]:
        details: dict[str, Any] = {
            "considered": False,
            "accepted": False,
            "version": SEMANTIC_VERSION,
            "reason": None,
        }
        support = verifier_out.get("support") if isinstance(verifier_out.get("support"), dict) else {}
        support_status = support.get("status")
        action = verifier_out.get("action")
        if (
            not self._semantic_available()
            or self.semantic_policy == "off"
            or action != "flag_support"
            or support_status not in {"contradictory", "unsupported", "insufficient"}
            or not isinstance(answer, str)
            or not answer.strip()
            or detect_abstention(answer)
        ):
            details["reason"] = "not_eligible"
            return None, details
        allowed = self._allowed(citations, context_doc_ids, self.verifier.docs)
        evidence_docs = semantic_evidence_docs(self.verifier, allowed)
        details["considered"] = True
        try:
            raw_result = self.semantic_engine.propose_repair(
                question=question,
                answer=answer,
                intent=intent,
                verifier_out=verifier_out,
                evidence_docs=evidence_docs,
                language=language,
            )
            validated = validate_repair_proposal(
                raw_result,
                self.verifier,
                question,
                answer,
                intent,
                citations,
                context_doc_ids,
                language,
                language or detect_language(question),
            )
        except Exception as exc:
            validated = {
                "accepted": False,
                "reason": f"semantic_repair_error:{type(exc).__name__}: {exc}",
                "edits": [],
                "answer": None,
            }
        details.update(validated)
        details["version"] = SEMANTIC_VERSION
        if validated.get("accepted") and isinstance(validated.get("answer"), str):
            return validated["answer"], details
        return None, details

    @staticmethod
    def _id_list(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            raw_items: list[Any] = [value]
        elif isinstance(value, (list, tuple, set)):
            raw_items = list(value)
        else:
            return []
        return [str(item) for item in raw_items if item is not None]

    @classmethod
    def _allowed(
        cls, citations: Any, context_doc_ids: Any, docs: dict[str, Any]
    ) -> list[str]:
        return [
            doc_id
            for doc_id in dict.fromkeys(
                [*cls._id_list(citations), *cls._id_list(context_doc_ids)]
            )
            if doc_id in docs
        ]

    def _facts_for_ids(
        self,
        evidence_ids: list[str],
        attributes: list[str],
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        if not evidence_ids:
            return None, "source_fact_unavailable"
        collected: list[dict[str, Any]] = []
        for attribute in attributes:
            facts = self.verifier._source_facts(evidence_ids, attribute)
            if len(facts) > 1:
                return None, "conflicting_evidence"
            if not facts:
                return None, "source_fact_unavailable"
            collected.append({**facts[0], "attribute": attribute})
        return collected, None

    @staticmethod
    def _clean_entities(raw_entities: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_entities, (list, tuple)):
            return []
        cleaned: list[dict[str, Any]] = []
        for raw in raw_entities:
            if not isinstance(raw, dict):
                continue
            doc_ids = raw.get("doc_ids")
            if isinstance(doc_ids, (list, tuple, set)):
                safe_doc_ids = [str(item) for item in doc_ids if item is not None]
            else:
                safe_doc_ids = []
            entity = dict(raw)
            entity["doc_ids"] = safe_doc_ids
            if not isinstance(entity.get("group"), str):
                entity["group"] = str(entity.get("group") or "")
            if not isinstance(entity.get("label"), str) or not entity.get("label"):
                entity["label"] = str(
                    entity.get("group") or (safe_doc_ids[0] if safe_doc_ids else "")
                )
            cleaned.append(entity)
        return cleaned

    @staticmethod
    def _clean_strings(value: Any) -> list[str]:
        if not isinstance(value, (list, tuple)):
            return []
        return [item for item in value if isinstance(item, str) and item]

    def repair(
        self,
        question: str,
        answer: str,
        citations: list[str],
        context_doc_ids: list[str],
        verifier_out: dict[str, Any],
    ) -> tuple[str, bool, str]:
        self.last_repair_details = {"considered": False, "accepted": False}
        answer_text = (
            answer if isinstance(answer, str) else ("" if answer is None else str(answer))
        )
        if not isinstance(verifier_out, dict):
            return ABSTAIN_PHRASE, True, "malformed_verifier_output"

        raw_action = verifier_out.get("action", "accept")
        if raw_action is None:
            raw_action = "accept"
        if not isinstance(raw_action, str):
            return ABSTAIN_PHRASE, True, "malformed_verifier_output"
        action = raw_action
        if action not in {"accept", "review", *_VALID_FLAG_ACTIONS}:
            return ABSTAIN_PHRASE, True, "malformed_verifier_output"

        raw_flagged = verifier_out.get("flagged")
        if isinstance(raw_flagged, bool):
            flagged = raw_flagged
        else:
            flagged = action != "accept"
        if not flagged and action == "accept":
            return answer, False, "not_flagged"
        if action == "accept" and flagged:
            return ABSTAIN_PHRASE, True, "malformed_verifier_output"
        if not flagged and action != "accept":
            flagged = True

        support_raw = verifier_out.get("support")
        support = support_raw if isinstance(support_raw, dict) else {}
        support_status = support.get("status")
        if action == "review":
            if detect_abstention(answer_text):
                return answer, False, "review_not_repaired"
            if verifier_out.get("parse_ok") is False and not verifier_out.get(
                "answered_after_recovery", False
            ):
                return ABSTAIN_PHRASE, True, "malformed_verifier_output"
            if support_status == "ambiguous":
                return ABSTAIN_PHRASE, True, "ambiguous_question"
            return ABSTAIN_PHRASE, True, "review_abstained"

        intent_raw = verifier_out.get("intent")
        if not isinstance(intent_raw, dict):
            return ABSTAIN_PHRASE, True, "malformed_verifier_output"
        intent = intent_raw
        entities = self._clean_entities(intent.get("entities"))
        attributes = self._clean_strings(intent.get("attributes"))
        categories = self._clean_strings(intent.get("categories"))
        scope_raw = verifier_out.get("scope")
        scope = scope_raw if isinstance(scope_raw, dict) else {}
        scope_status = scope.get("status")
        if not isinstance(scope_status, str):
            scope_status = None

        language_hint = verifier_out.get("language")
        language = detect_language(
            question if isinstance(question, str) else "",
            language_hint if isinstance(language_hint, str) else None,
        )
        is_polarity_question = bool(intent.get("polarity_question"))
        is_non_quantity_conditional_return = (
            not bool(intent.get("quantity_question"))
            and attributes == ["return"]
            and not _polarity_repair_safe(
                question if isinstance(question, str) else "",
                entities,
                attributes,
            )[0]
        )
        polarity_safe, polarity_block_reason = (
            _polarity_repair_safe(
                question if isinstance(question, str) else "",
                entities,
                attributes,
            )
            if (is_polarity_question or is_non_quantity_conditional_return)
            else (True, None)
        )

        # Do not invoke semantic repair on conditional/negated yes-no questions;
        # deterministic scope/condition guards must safely abstain instead.
        if not ((is_polarity_question or is_non_quantity_conditional_return) and not polarity_safe):
            semantic_answer, semantic_details = self._try_semantic_repair(
                question if isinstance(question, str) else "",
                answer_text,
                citations,
                context_doc_ids,
                verifier_out,
                intent,
                language,
            )
            self.last_repair_details = semantic_details
            if semantic_answer is not None:
                return semantic_answer, True, "semantic_evidence_repair"

        if any(bool(entity.get("variant_conflict")) for entity in entities):
            return ABSTAIN_PHRASE, True, "scope_guard:absent_variant"
        if scope_status in {
            "wrong_entity",
            "wrong_category",
            "wrong_attribute",
            "absent_target",
        }:
            return ABSTAIN_PHRASE, True, f"scope_guard:{scope_status}"
        if support_status == "conflicting":
            return ABSTAIN_PHRASE, True, "conflicting_evidence"
        if not attributes:
            return ABSTAIN_PHRASE, True, "no_mapped_entity_or_attribute"

        allowed = self._allowed(citations, context_doc_ids, self.verifier.docs)

        targets: list[tuple[dict[str, Any] | None, list[str]]] = []
        if entities:
            for entity in entities:
                evidence_ids = self.verifier._entity_evidence_ids(entity, allowed)
                targets.append((entity, evidence_ids))
        elif categories:
            requested = set(categories)
            category_ids = [
                doc_id
                for doc_id in allowed
                if str(self.verifier.docs.get(doc_id, {}).get("category")) in requested
            ]
            if not category_ids:
                return ABSTAIN_PHRASE, True, "source_fact_unavailable"
            targets.append((None, category_ids))
        else:
            return ABSTAIN_PHRASE, True, "no_mapped_entity_or_attribute"

        all_facts: list[tuple[dict[str, Any] | None, list[dict[str, Any]]]] = []
        for entity, evidence_ids in targets:
            facts, failure = self._facts_for_ids(evidence_ids, attributes)
            if failure == "conflicting_evidence":
                return ABSTAIN_PHRASE, True, "conflicting_evidence"
            if failure or not facts:
                return ABSTAIN_PHRASE, True, failure or "source_fact_unavailable"
            all_facts.append((entity, facts))

        if (is_polarity_question or is_non_quantity_conditional_return) and len(attributes) == 1:
            if not polarity_safe:
                return ABSTAIN_PHRASE, True, polarity_block_reason or "polarity_condition_abstain"
            polarities = [
                self.verifier._expected_polarity(
                    question if isinstance(question, str) else "",
                    attributes[0],
                    facts[0],
                )
                for _entity, facts in all_facts
            ]
            if len(set(polarities)) > 1:
                return ABSTAIN_PHRASE, True, "conflicting_evidence"
            return (
                localized_polarity(polarities[0], language),
                True,
                "polarity_repair",
            )

        parts: list[str] = []
        for entity, facts in all_facts:
            fragments = [format_fact(fact, language) for fact in facts]
            if len(all_facts) == 1 and len(attributes) == 1:
                parts.append(fragments[0])
            elif entity is not None:
                parts.append(f"{entity['label']}: {', '.join(fragments)}")
            else:
                parts.append(", ".join(fragments))
        return "; ".join(parts) + ".", True, "extractive_repair"
