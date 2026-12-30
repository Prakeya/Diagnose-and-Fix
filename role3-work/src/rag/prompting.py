"""Prompt construction and response parsing."""

from __future__ import annotations

import json
import re
from typing import Any

SYSTEM_PROMPT = """You are a grounded question-answering assistant for a retail product knowledge base.
You must answer strictly from the CONTEXT supplied by the user. You have no other knowledge.

Return ONLY a JSON object with exactly these keys:
{"answer": "<string>", "abstain": <true|false>, "citations": ["<doc_id>", ...], "reason": "<string>"}

Rules:
1. Use only facts stated in the CONTEXT. Never use outside or parametric knowledge.
2. If the CONTEXT does not contain enough evidence to answer, set "abstain" to true,
   set "answer" to "{abstain_phrase}", use an empty citations list, and briefly explain why in "reason".
3. Answer in the same language as the QUESTION. Keep product names, numbers, units and
   document IDs exactly as they appear in the CONTEXT.
4. Cite one to three document IDs that directly support the answer. Cite only IDs that
   appear in the CONTEXT.
5. Be concise: one or two sentences. Do not add markdown or information outside the JSON object.
""".replace("{abstain_phrase}", "I don't have enough information in the provided documents.")

USER_TEMPLATE = """CONTEXT:
{context}

QUESTION: {question}

JSON:"""

ABSTAIN_PHRASE = "I don't have enough information in the provided documents."

_ABSTAIN_MARKERS = [
    "don't have enough information",
    "do not have enough information",
    "not enough information",
    "insufficient information",
    "insufficient evidence",
    "cannot determine",
    "can't determine",
    "context does not contain",
    "context doesn't contain",
    "not mentioned in the context",
    "no information in the context",
    "தகவல் இல்லை",
    "पर्याप्त जानकारी नहीं",
    "सूचना नहीं",
    "సమాచారం లేదు",
    "సరిపోతుంది లేదు",
    "ಮಾಹಿತಿ ಇಲ್ಲ",
    "ಸಾಕಷ್ಟು ಮಾಹಿತಿ ಇಲ್ಲ",
]

_CITATION_RE = re.compile(r"\bDOC-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\b")


def build_context(context_docs: list[dict[str, Any]]) -> str:
    """Render deduplicated retrieved documents for the generation prompt."""
    blocks: list[str] = []
    for doc in context_docs:
        blocks.append(
            f"--- DOCUMENT {doc['doc_id']} | retrieval_score={doc['score']:.4f} ---\n"
            f"{doc['text']}"
        )
    return "\n\n".join(blocks)


_LANGUAGE_ALIASES = {
    "english": "English",
    "en": "English",
    "hindi": "Hindi in Devanagari script",
    "hi": "Hindi in Devanagari script",
    "telugu": "Telugu in Telugu script",
    "te": "Telugu in Telugu script",
    "kannada": "Kannada in Kannada script",
    "kn": "Kannada in Kannada script",
    "tamil": "Tamil in Tamil script",
    "ta": "Tamil in Tamil script",
    "tanglish": "Tanglish (Tamil written in Roman letters)",
    "romanized tamil": "Tanglish (Tamil written in Roman letters)",
    "romanized tamil (tanglish)": "Tanglish (Tamil written in Roman letters)",
    "romanized tamil tanglish": "Tanglish (Tamil written in Roman letters)",
    "romanised tamil": "Tanglish (Tamil written in Roman letters)",
    "romanised tamil (tanglish)": "Tanglish (Tamil written in Roman letters)",
    "hinglish": "Hinglish (Hindi written in Roman letters)",
    "romanized hindi": "Hinglish (Hindi written in Roman letters)",
    "romanised hindi": "Hinglish (Hindi written in Roman letters)",
}


def _language_directive(language_label: Any) -> str | None:
    if not isinstance(language_label, str) or not language_label.strip():
        return None
    key = re.sub(r"\s+", " ", language_label.strip().lower())
    return _LANGUAGE_ALIASES.get(key)


def build_messages(
    query: str,
    context_docs: list[dict[str, Any]],
    language_label: Any = None,
) -> tuple[str, str]:
    """Render system/user prompts, optionally enforcing the target language.

    When ``language_label`` is omitted/unknown the frozen prompt pair is
    returned byte-for-byte unchanged.  Recognized language labels append an
    explicit answer-language rule so generation preserves the requested
    language rather than relying only on the generic system rule.
    """
    system = SYSTEM_PROMPT
    language_name = _language_directive(language_label)
    if language_name:
        system = (
            SYSTEM_PROMPT.rstrip()
            + "\n6. Write the \"answer\" in "
            + language_name
            + ", matching the QUESTION language. Keep product names, numbers, "
            + "units and document IDs exactly as they appear in the CONTEXT."
        )
    user = USER_TEMPLATE.format(context=build_context(context_docs), question=query)
    return system, user


def _extract_json_object(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    candidate = cleaned[start : end + 1]
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _detect_abstention(text: str) -> bool:
    lowered = text.lower()
    return any(marker.lower() in lowered for marker in _ABSTAIN_MARKERS)


def parse_response(raw_text: str) -> dict[str, Any]:
    """Parse the LLM response into a normalised structure.

    JSON is requested, but a transparent text fallback is logged when parsing
    fails so that failures are visible rather than hidden.
    """
    payload = _extract_json_object(raw_text)
    parse_ok = payload is not None
    if payload is None:
        answer = raw_text.strip()
        abstain = _detect_abstention(answer) or not answer
        citations = _CITATION_RE.findall(answer)
        reason = "JSON parse failed; text fallback used."
    else:
        answer = str(payload.get("answer", "")).strip()
        abstain_value = payload.get("abstain", False)
        if isinstance(abstain_value, str):
            abstain = abstain_value.strip().lower() in {"true", "yes", "1"}
        else:
            abstain = bool(abstain_value)
        citations = payload.get("citations", [])
        if isinstance(citations, str):
            citations = _CITATION_RE.findall(citations)
        elif not isinstance(citations, list):
            citations = []
        citations = [str(c).strip() for c in citations if str(c).strip()]
        reason = str(payload.get("reason", "")).strip()
        if not answer:
            abstain = True

    if abstain and not answer:
        answer = ABSTAIN_PHRASE

    return {
        "raw_response": raw_text,
        "parse_ok": parse_ok,
        "answer": answer,
        "abstain": abstain,
        "citations": citations,
        "reason": reason,
    }
