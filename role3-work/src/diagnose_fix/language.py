"""Deterministic language detection and repair localization helpers.

The benchmark supports English, Hindi, Telugu, Kannada, Tamil, Tanglish
(Romanized Tamil) and Hinglish.  Repair output is localized using these
tables so that a repaired answer preserves the language of the question
without any model call.
"""

from __future__ import annotations

import re
from typing import Any

ENGLISH = "English"
HINDI = "Hindi"
TELUGU = "Telugu"
KANNADA = "Kannada"
TAMIL = "Tamil"
TANGLISH = "Romanized Tamil (Tanglish)"
HINGLISH = "Hinglish"

SUPPORTED_LANGUAGES = (
    ENGLISH,
    HINDI,
    TELUGU,
    KANNADA,
    TAMIL,
    TANGLISH,
    HINGLISH,
)

_LANGUAGE_ALIASES = {
    "english": ENGLISH,
    "en": ENGLISH,
    "hindi": HINDI,
    "hi": HINDI,
    "telugu": TELUGU,
    "te": TELUGU,
    "kannada": KANNADA,
    "kn": KANNADA,
    "tamil": TAMIL,
    "ta": TAMIL,
    "tanglish": TANGLISH,
    "romanized tamil": TANGLISH,
    "romanized tamil (tanglish)": TANGLISH,
    "romanized tamil tanglish": TANGLISH,
    "romanised tamil": TANGLISH,
    "romanised tamil (tanglish)": TANGLISH,
    "romanized_tamil": TANGLISH,
    "hinglish": HINGLISH,
    "romanized hindi": HINGLISH,
    "romanised hindi": HINGLISH,
}

_SCRIPT_RANGES = {
    TAMIL: ((0x0B80, 0x0BFF),),
    HINDI: ((0x0900, 0x097F),),
    TELUGU: ((0x0C00, 0x0C7F),),
    KANNADA: ((0x0C80, 0x0CFF),),
}

_TANGLISH_MARKERS = {
    "evlo", "evvalavu", "ethanai", "enna", "naal", "naalgal", "naatkal",
    "maasam", "maasangal", "maadham", "varusham", "varudam", "varusam",
    "irukku", "iruku", "mudiyuma", "mudiyum", "panna", "pannu", "venum",
    "vendum", "vendam", "kku", "ku", "oru", "ondru", "innaikku", "innum",
    "aama", "aamaa", "illai", "illa", "sari", "podhum", "thaan", "intha",
    "andha", "vanga", "kudunga", "evvalavu",
}

_HINGLISH_MARKERS = {
    "kitne", "kitni", "kitna", "kya", "kyun", "kyu", "hai", "hain", "hin",
    "ki", "ka", "ke", "ko", "mein", "se", "aur", "ek", "ho", "sakta",
    "sakti", "sakte", "nahi", "nahin", "kaise", "kab", "kahan", "wala",
    "wali", "liye", "batao", "chahiye", "hoga", "hogi", "tha", "thi",
    "bhi", "sirf", "karna", "karo", "kijiye",
    "haan", "saal", "mahina", "mahine", "din", "ghante", "rupaye",
    "rupay",
}

_WORD_RE = re.compile(r"[a-zA-Z]+")
_NEUTRAL_LATIN_TOKENS = {
    "mah", "gb", "tb", "mb", "kg", "ml", "l", "mm", "cm",
}


def _canonical_hint(language_hint: str | None) -> str | None:
    if not language_hint or not isinstance(language_hint, str):
        return None
    key = re.sub(r"\s+", " ", language_hint.strip().lower())
    return _LANGUAGE_ALIASES.get(key)


def _script_scores(text: str) -> dict[str, int]:
    scores = {language: 0 for language in _SCRIPT_RANGES}
    for char in text:
        code = ord(char)
        for language, ranges in _SCRIPT_RANGES.items():
            for low, high in ranges:
                if low <= code <= high:
                    scores[language] += 1
                    break
    return scores


def _romanized_language(text: str) -> str:
    tokens = [token.lower() for token in _WORD_RE.findall(text)]
    if not tokens:
        return ENGLISH
    token_set = set(tokens)
    tanglish = len(token_set & _TANGLISH_MARKERS)
    hinglish = len(token_set & _HINGLISH_MARKERS)
    if tanglish and tanglish >= hinglish:
        return TANGLISH
    if hinglish and hinglish > tanglish:
        return HINGLISH
    return ENGLISH


def detect_language(question: str, language_hint: str | None = None) -> str:
    """Return a canonical supported language label for a question.

    An explicit recognized hint is trusted.  Otherwise native scripts are
    detected first, followed by romanized markers for Tanglish and Hinglish.
    Unknown inputs default to English.
    """
    canonical = _canonical_hint(language_hint)
    if canonical:
        return canonical

    text = question if isinstance(question, str) else ""
    if not text.strip():
        return ENGLISH

    scores = _script_scores(text)
    best_language, best_count = max(scores.items(), key=lambda item: item[1])
    if best_count > 0:
        return best_language

    return _romanized_language(text)


def _is_neutral_answer(text: str) -> bool:
    """Return True for numeric/unit-only answers that carry no prose language."""
    if not isinstance(text, str) or not text.strip():
        return False
    letters = re.findall(r"[^\W\d_]", text, flags=re.UNICODE)
    if not letters:
        return True
    if any(ord(letter) > 127 for letter in letters):
        return False
    latin_tokens = {token.lower() for token in _WORD_RE.findall(text)}
    return bool(latin_tokens) and latin_tokens <= _NEUTRAL_LATIN_TOKENS


def classify_answer_language(
    answer: Any, target_language: str
) -> tuple[str, str]:
    """Classify an answer against a canonical target language.

    Returns ``(status, detected_language)`` where status is one of
    ``matched``, ``neutral``, ``mismatch`` or ``not_checked``.  Native-script
    targets require at least one character in the target script and no rival
    native script; romanized targets require target markers (or a neutral
    numeric/unit-only answer); English rejects other scripts/romanized forms.
    """
    text = answer if isinstance(answer, str) else ("" if answer is None else str(answer))
    if not text.strip():
        return "not_checked", ""

    canonical = _canonical_hint(target_language)
    if canonical is None:
        canonical = detect_language(str(target_language or ""))

    scores = _script_scores(text)
    best_script = max(scores, key=scores.get)
    best_count = scores[best_script]

    if canonical in _SCRIPT_RANGES:
        target_count = scores.get(canonical, 0)
        if target_count > 0 and target_count == best_count:
            return "matched", canonical
        detected = best_script if best_count > 0 else _romanized_language(text)
        if target_count == 0 and _is_neutral_answer(text):
            return "neutral", detected
        return "mismatch", detected

    if best_count > 0:
        return "mismatch", best_script

    detected = _romanized_language(text)
    if _is_neutral_answer(text):
        return "neutral", detected

    if canonical in {TANGLISH, HINGLISH}:
        return ("matched" if detected == canonical else "mismatch"), detected
    if canonical == ENGLISH:
        return ("matched" if detected == ENGLISH else "mismatch"), detected
    return "mismatch", detected


def answer_matches_language(
    answer: Any, target_language: str
) -> bool:
    status, _detected = classify_answer_language(answer, target_language)
    return status in {"matched", "neutral", "not_checked"}


_UNIT_LABELS: dict[str, dict[str, str]] = {
    ENGLISH: {
        "time_days": "days",
        "time_months": "months",
        "time_hours": "hours",
        "money_inr": "INR",
        "charge_mah": "mAh",
        "storage_gb": "GB",
        "mass_kg": "kg",
        "volume_litre": "litres",
    },
    HINDI: {
        "time_days": "दिन",
        "time_months": "महीने",
        "time_hours": "घंटे",
        "money_inr": "रुपये",
        "charge_mah": "mAh",
        "storage_gb": "GB",
        "mass_kg": "किलो",
        "volume_litre": "लीटर",
    },
    TELUGU: {
        "time_days": "రోజులు",
        "time_months": "నెలలు",
        "time_hours": "గంటలు",
        "money_inr": "రూపాయలు",
        "charge_mah": "mAh",
        "storage_gb": "GB",
        "mass_kg": "కిలో",
        "volume_litre": "లీటర్",
    },
    KANNADA: {
        "time_days": "ದಿನಗಳು",
        "time_months": "ತಿಂಗಳು",
        "time_hours": "ಗಂಟೆ",
        "money_inr": "ರೂಪಾಯಿ",
        "charge_mah": "mAh",
        "storage_gb": "GB",
        "mass_kg": "ಕಿಲೋ",
        "volume_litre": "ಲೀಟರ್",
    },
    TAMIL: {
        "time_days": "நாட்கள்",
        "time_months": "மாதங்கள்",
        "time_hours": "மணி நேரம்",
        "money_inr": "ரூபாய்",
        "charge_mah": "mAh",
        "storage_gb": "GB",
        "mass_kg": "கிலோ",
        "volume_litre": "லிட்டர்",
    },
    TANGLISH: {
        "time_days": "naal",
        "time_months": "maasam",
        "time_hours": "mani neram",
        "money_inr": "rupaai",
        "charge_mah": "mAh",
        "storage_gb": "GB",
        "mass_kg": "kilo",
        "volume_litre": "litre",
    },
    HINGLISH: {
        "time_days": "din",
        "time_months": "mahine",
        "time_hours": "ghante",
        "money_inr": "rupaye",
        "charge_mah": "mAh",
        "storage_gb": "GB",
        "mass_kg": "kilo",
        "volume_litre": "litre",
    },
}

_ATTRIBUTE_LABELS: dict[str, dict[str, str]] = {
    ENGLISH: {
        "return": "return",
        "warranty": "warranty",
        "delivery": "delivery",
        "shelf_life": "shelf life",
        "price": "price",
        "expiry": "expiry",
        "battery": "battery",
    },
    HINDI: {
        "return": "रिटर्न",
        "warranty": "वारंटी",
        "delivery": "डिलीवरी",
        "shelf_life": "शेल्फ लाइफ",
        "price": "कीमत",
        "expiry": "एक्सपायरी",
        "battery": "बैटरी",
    },
    TELUGU: {
        "return": "రిటర్న్",
        "warranty": "వారంటీ",
        "delivery": "డెలివరీ",
        "shelf_life": "షెల్ఫ్ లైఫ్",
        "price": "ధర",
        "expiry": "ఎక్స్పైరీ",
        "battery": "బ్యాటరీ",
    },
    KANNADA: {
        "return": "ರಿಟರ್ನ್",
        "warranty": "ವಾರಂಟಿ",
        "delivery": "ಡೆಲಿವರಿ",
        "shelf_life": "ಶೆಲ್ಫ್ ಲೈಫ್",
        "price": "ಬೆಲೆ",
        "expiry": "ಎಕ್ಸ್ಪೈರಿ",
        "battery": "ಬ್ಯಾಟರಿ",
    },
    TAMIL: {
        "return": "ரிட்டர்ன்",
        "warranty": "வாரண்டி",
        "delivery": "டெலிவரி",
        "shelf_life": "ஷெல்ஃப் லைஃப்",
        "price": "விலை",
        "expiry": "காலாவதி",
        "battery": "பேட்டரி",
    },
    TANGLISH: {
        "return": "return",
        "warranty": "warranty",
        "delivery": "delivery",
        "shelf_life": "shelf life",
        "price": "price",
        "expiry": "expiry",
        "battery": "battery",
    },
    HINGLISH: {
        "return": "return",
        "warranty": "warranty",
        "delivery": "delivery",
        "shelf_life": "shelf life",
        "price": "price",
        "expiry": "expiry",
        "battery": "battery",
    },
}

_POLARITY_LABELS: dict[str, tuple[str, str]] = {
    ENGLISH: ("Yes.", "No."),
    HINDI: ("हाँ.", "नहीं."),
    TELUGU: ("అవును.", "లేదు."),
    KANNADA: ("ಹೌದು.", "ಇಲ್ಲ."),
    TAMIL: ("ஆம்.", "இல்லை."),
    TANGLISH: ("Aama.", "Illai."),
    HINGLISH: ("Haan.", "Nahi."),
}


def format_number(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(number - round(number)) < 1e-9:
        return str(int(round(number)))
    return f"{number:g}"


def format_amount(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(number - round(number)) < 1e-9:
        return f"{int(round(number)):,}"
    return f"{number:,.2f}"


def localized_unit(family: str, language: str) -> str:
    table = _UNIT_LABELS.get(language) or _UNIT_LABELS[ENGLISH]
    return table.get(family) or _UNIT_LABELS[ENGLISH].get(family) or family


def localized_attribute(attribute: str, language: str) -> str:
    table = _ATTRIBUTE_LABELS.get(language) or _ATTRIBUTE_LABELS[ENGLISH]
    return table.get(attribute) or _ATTRIBUTE_LABELS[ENGLISH].get(attribute) or attribute


def localized_polarity(polarity: str, language: str) -> str:
    table = _POLARITY_LABELS.get(language) or _POLARITY_LABELS[ENGLISH]
    yes, no = table
    return yes if polarity == "yes" else no


def format_fact(fact: dict[str, Any], language: str) -> str:
    """Localize a single source fact (family + numeric value)."""
    family = str(fact.get("family") or "")
    value = fact.get("value")
    if family == "money_inr":
        return f"₹{format_amount(value)}"
    return f"{format_number(value)} {localized_unit(family, language)}"
