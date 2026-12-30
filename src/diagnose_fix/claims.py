"""Multilingual, deterministic claim and intent extraction.

No language model is used here. The goal is an auditable verifier for the
controlled benchmark: numbers, units, attribute terms, entities and polarity.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from rag.utils import contains_normalized, normalize_text

DOC_ID_RE = re.compile(r"\bDOC-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*\b")
NUMBER_RE = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(?![\w.])")

ATTRIBUTE_TERMS: dict[str, list[str]] = {
    "return": [
        "return", "returned", "refund", "वापस", "रिटर्न", "తిరిగి", "రిటర్న్",
        "திருப்பி", "திருப்பித்", "திரும்ப", "திரும்பத்", "ரிட்டர்ன்",
        "ಹಿಂತಿರುಗ", "ಹಿಂತಿರುಗಿಸ", "ಹಿಂತಿರುಗಿಸಬಹುದೇ", "ರಿಟರ್ನ್", "ವಾಪಸ್",
    ],
    "warranty": [
        "warranty", "guarantee", "वारंटी", "वारंटि", "వారంటీ", "వారంటి",
        "வாரண்டி", "உத்தரவாதம்", "ವಾರಂಟಿ", "ವಾರಂಟ್",
    ],
    "delivery": [
        "delivery", "shipping", "डिलीवरी", "డెలివరీ", "டெலிவரி", "ಡೆಲಿವರಿ",
    ],
    "shelf_life": [
        "shelf life", "shelf", "शेल्फ", "शेल्फ लाइफ", "షెల్ఫ్", "షెల్ఫ్ లైఫ్",
        "ஷெல்ஃப்", "ಶೆಲ್ಫ್", "ಶೆಲ್ಫ್ ಲೈಫ್",
    ],
    "price": [
        "price", "cost", "कीमत", "दाम", "कितने में", "ధర", "விலை", "ಬೆಲೆ",
    ],
    "expiry": [
        "expiry", "expire", "expiration", "एक्सपायरी", "समाप्ति", "గడువు",
        "காலாவதி", "ಎಕ್ಸ್ಪೈರಿ",
    ],
    "battery": [
        "battery", "बैटरी", "బ్యాటరీ", "பேட்டரி", "ಬ್ಯಾಟರಿ",
    ],
    "cod": [
        "cash on delivery", "cod", "कैश ऑन डिलीवरी", "క్యాష్ ఆన్ డెలివరీ",
        "கேஷ் ஆன் டெலிவரி", "ಕ್ಯಾಶ್ ಆನ್ ಡೆಲಿವರಿ",
    ],
}

CATEGORY_TERMS: dict[str, list[str]] = {
    "Electronics": [
        "electronics", "electronic", "इलेक्ट्रॉनिक्स", "इलेक्ट्रॉनिक",
        "ఎలక్ట్రానిక్స్", "எலக்ட்ரானிக்ஸ்", "ಎಲೆಕ್ಟ್ರಾನಿಕ್ಸ್",
    ],
    "Groceries": [
        "groceries", "grocery", "food", "किराना", "किराने",
        "గ్రోసరీ", "மளிகை", "ದಿನಸಿ",
    ],
    "Clothing": [
        "clothing", "clothes", "apparel", "कपड़े", "कपड़ा",
        "దుస్తులు", "ஆடை", "ஆடைகள்", "ಬಟ್ಟೆ", "ಬಟ್ಟೆಗಳು",
    ],
    "Furniture": [
        "furniture", "फर्नीचर", "ఫర్నిచర్", "தளவாடம்", "ಫರ್ನಿಚರ್",
    ],
    "Pharmacy": [
        "pharmacy", "medicine", "दवा", "दवाइयाँ", "फार्मेसी",
        "ఫార్మసీ", "மருந்து", "மருந்துகள்", "ಔಷಧಿ", "ಫಾರ್ಮೆಸಿ",
    ],
    "Sports": [
        "sports", "खेल", "క్రీడలు", "விளையாட்டு", "ಕ್ರೀಡೆ",
    ],
    "Home & Kitchen": [
        "home and kitchen", "home & kitchen", "kitchen",
        "रसोई", "होम और किचन", "వంటగది", "சமையலறை", "ಅಡುಗೆಮನೆ",
    ],
}

UNIT_TERMS: dict[str, list[str]] = {
    "days": [
        "day", "days", "din", "naal", "naatkal", "naalgal",
        "दिन", "रोज", "రోజు", "రోజులు", "రోజుల", "రోజుల్లో",
        "நாள்", "நாட்கள்", "நாட்களுக்கு", "நாட்களுக்குள்",
        "ದಿನ", "ದಿನಗಳು", "ದಿನಗಳಲ್ಲಿ",
    ],
    "months": [
        "month", "months", "mahina", "mahine", "maasam", "maasangal",
        "maadham", "महीना", "महीने", "महीनों",
        "నెల", "నెలలు", "నెలల", "నెలల్",
        "మాసం", "మాసాల", "మాసాలకు", "మాసాల్లో",
        "மாதம்", "மாதங்கள்", "மாதங்களுக்கு",
        "ತಿಂಗಳು", "ತಿಂಗಳ", "ತಿಂಗಳುಗಳು",
    ],
    "years": [
        "year", "years", "saal", "sal", "varusham", "varudam", "varusam",
        "साल", "वर्ष", "సంవత్సరం", "సంవత్సరాలు", "సంవత్సరాల",
        "ஆண்டு", "ஆண்டுகள்", "வருடம்", "வருடங்கள்",
        "ವರ್ಷ", "ವರ್ಷಗಳು", "ವರ್ಷಗಳ", "ವರ್ಷದ", "ವರ್ಷಗಳಲ್ಲಿ",
    ],
    "inr": [
        "₹", "rs", "inr", "rupee", "rupees", "rupaai", "rubai", "rupaye", "rupay",
        "रुपये", "रुपया", "రూపాయలు", "ரூபாய்", "ರೂಪಾಯಿ",
    ],
    "mah": ["mah"],
    "gb": ["gb"],
    "hours": ["hour", "hours", "mani neram", "घंटे", "గంటలు", "மணி", "ಗಂಟೆ"],
    "kg": ["kg", "kilo", "किलो", "కిలో", "கிலோ", "ಕಿಲೋ"],
    "litre": ["litre", "liter", "l", "लीटर", "లీటర్", "லிட்டர்", "ಲೀಟರ್"],
}

UNIT_FAMILY = {
    "days": ("time_days", 1),
    "months": ("time_months", 1),
    "years": ("time_months", 12),
    "inr": ("money_inr", 1),
    "mah": ("charge_mah", 1),
    "gb": ("storage_gb", 1),
    "hours": ("time_hours", 1),
    "kg": ("mass_kg", 1),
    "litre": ("volume_litre", 1),
}

ATTRIBUTE_FIELD: dict[str, tuple[str, str]] = {
    "return": ("return_days", "time_days"),
    "warranty": ("warranty_months", "time_months"),
    "delivery": ("delivery_days", "time_days"),
    "shelf_life": ("shelf_life_months", "time_months"),
    "expiry": ("expiry_months", "time_months"),
    "price": ("price_inr", "money_inr"),
}

YES_MARKERS = [
    "yes", "true", "correct", "haan", "haan ji", "aama", "aamaa", "sari",
    "हाँ", "हां", "అవును", "ஆம்", "ஆமாம்", "ಹೌದು", "houdu", "avunu",
]
NO_MARKERS = [
    "no", "not", "false", "incorrect", "nahi", "nahin", "नहीं", "இல்லை",
    "లేదు", "ಇಲ್ಲ", "illa", "illai", "na",
]
EN_POLARITY_STARTERS = {
    "does", "do", "is", "are", "can", "could", "will", "would", "should",
    "has", "have", "did",
}
POLARITY_QUESTION_MARKERS = [
    "क्या", "कि", "ఉందా", "ఉన్నాయా", "అవచ్చా", "ఇవ్వవచ్చా", "చేయవచ్చా",
    "முடியுமா", "உள்ளதா", "இருக்கிறதா", "ಬಹುದೇ", "ಇದೆಯೇ", "ಇದೆಯಾ",
    "ಮಾಡಬಹುದೇ", "ಹಿಂತಿರುಗಿಸಬಹುದೇ", "mudiyuma", "avacha", "unda", "undha",
    "kya",
]
QUANTITY_QUESTION_MARKERS = [
    "how many", "how much", "what is the number", "kitne", "kitni", "kitna",
    "कितने", "कितनी", "कितना", "ఎన్ని", "ఎంత", "எத்தனை", "எவ்வளவு",
    "ಎಷ್ಟು", "ಎಷ್ಟು",
]
NEGATIVE_SUPPORT_PHRASES = [
    "cannot be returned", "can not be returned", "not returnable",
    "returns are not accepted", "return is not accepted", "no return",
    "not eligible for return", "वापस नहीं", "वापसी नहीं", "नहीं किया जा सकता",
    "திருப்பித் தர முடியாது", "திரும்பத் தர முடியாது", "திருப்பி தர முடியாது",
    "తిరిగి ఇవ్వలేము", "రిటర్న్ చేయలేము", "తిరిగి ఇవ్వబడదు",
    "ಹಿಂತಿರುಗಿಸಲಾಗುವುದಿಲ್ಲ", "ರಿಟರ್ನ್ ಮಾಡಲಾಗುವುದಿಲ್ಲ",
]
POSITIVE_SUPPORT_PHRASES = [
    "can be returned", "can return", "return is allowed", "return is available",
    "eligible for return", "returnable", "वापस किया जा सकता है",
    "திருப்பித் தரலாம்", "திரும்பத் தரலாம்", "తిరిగి ఇవ్వవచ్చు",
    "ಹಿಂತಿರುಗಿಸಬಹುದು",
]


def norm(text: str) -> str:
    return normalize_text(text or "")


def has_any(text: str, terms: list[str]) -> bool:
    return any(contains_normalized(text, term) for term in terms)


def find_attributes(question: str) -> list[str]:
    found = [name for name, terms in ATTRIBUTE_TERMS.items() if has_any(question, terms)]
    if not found and has_any(question, ["how much", "कितना", "ఎంత", "எவ்வளவு", "ಎಷ್ಟು"]):
        found.append("price")
    return sorted(set(found))


def find_categories(question: str) -> list[str]:
    return sorted(
        name for name, terms in CATEGORY_TERMS.items() if has_any(question, terms)
    )


def has_polarity_intent(question: str) -> bool:
    if has_any(question, QUANTITY_QUESTION_MARKERS):
        return False
    normalized = norm(question)
    if "क्या है" in normalized or "kya hai" in normalized:
        return False
    first = normalized.split()[0].strip(".,!?;:\"'") if normalized.split() else ""
    if first in EN_POLARITY_STARTERS:
        return True
    return has_any(question, POLARITY_QUESTION_MARKERS)


def has_quantity_intent(question: str) -> bool:
    if has_any(question, QUANTITY_QUESTION_MARKERS):
        return True
    return bool(find_attributes(question)) and not has_polarity_intent(question)


def detect_polarity(answer: str) -> str:
    text = answer.strip()
    normalized = norm(text)
    if not normalized:
        return "unknown"
    padded = f" {normalized} "
    for phrase in NEGATIVE_SUPPORT_PHRASES:
        if contains_normalized(text, phrase):
            return "no"
    for phrase in POSITIVE_SUPPORT_PHRASES:
        if contains_normalized(text, phrase):
            return "yes"
    first = normalized.split()[0].strip(".,!?;:\"'")
    if first in {norm(m) for m in YES_MARKERS}:
        return "yes"
    if first in {norm(m) for m in NO_MARKERS}:
        return "no"
    if any(contains_normalized(text, marker) for marker in YES_MARKERS[:6]):
        return "yes"
    return "unknown"


def detect_abstention(answer: str) -> bool:
    if not isinstance(answer, str):
        answer = "" if answer is None else str(answer)
    normalized = norm(answer)
    return any(
        marker in normalized
        for marker in [
            "don't have enough information", "don t have enough information",
            "do not have enough information", "not enough information",
            "insufficient information", "insufficient evidence",
            "cannot determine", "can't determine", "context does not contain",
            "context doesn't contain", "not mentioned in the context",
            "no information in the context", "தகவல் இல்லை",
            "தெரியவில்லை", "पर्याप्त जानकारी नहीं", "जानकारी नहीं",
            "సమాచారం లేదు", "సరిపోదు", "ಮಾಹಿತಿ ಇಲ್ಲ",
            "ಸಾಕಷ್ಟು ಮಾಹಿತಿ ಇಲ್ಲ",
            "theriyala", "theriyavillai", "jaankari nahi", "jaankari nahin",
            "paryapt jankari nahi", "paryapt jaankari nahi",
            "not mentioned", "not specified", "not provided", "not stated",
            "not found in the documents", "not available in the documents",
            "mentioned in the documents", "cannot be determined",
            "does not mention", "does not contain", "do not mention",
            "do not contain", "doesn't mention", "doesn't contain",
            "insufficient data", "not enough data",
            "போதுமான தகவல் இல்லை", "தகவல் போதவில்லை", "தெரியவில்லை",
            "पर्याप्त जानकारी नहीं", "जानकारी उपलब्ध नहीं", "पता नहीं",
            "సమాచారం లేదు", "తగిన సమాచారం లేదు", "తెలియదు",
            "ಮಾಹಿತಿ ಇಲ್ಲ", "ಸಾಕಷ್ಟು ಮಾಹಿತಿ ಇಲ್ಲ", "ಗೊತ್ತಿಲ್ಲ",
            "info illa", "info illai", "podhumana info illa",
            "jaankari nahi", "jaankari nahin", "nahi pata",
        ]
    )


_VIRAMA_RE = re.compile("[\u094d\u0c4d\u0bcd\u0ccd]")


def _unit_norm(text: str) -> str:
    return _VIRAMA_RE.sub("", norm(text))


def _find_unit(window: str, anchor: int | None = None) -> str | None:
    if "₹" in window:
        return "inr"
    normalized = _unit_norm(window)
    best: tuple[float, int, str] | None = None
    for unit, terms in UNIT_TERMS.items():
        for term in terms:
            needle = _unit_norm(term)
            if not needle:
                continue
            pattern = re.compile(r"(?<!\w)" + re.escape(needle) + r"(?!\w)")
            for match in pattern.finditer(normalized):
                center = (match.start() + match.end()) / 2
                distance = abs(center - (anchor if anchor is not None else 0))
                score = (distance, -len(needle), unit)
                if best is None or score < best:
                    best = score
    return best[2] if best else None


def _clean_number(raw: str) -> int | float | None:
    cleaned = raw.replace(",", "").strip()
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return int(value) if value.is_integer() else value


def _attribute_from_window(
    window: str, question_attributes: list[str], unit: str | None
) -> str | None:
    matches = [
        name for name, terms in ATTRIBUTE_TERMS.items() if has_any(window, terms)
    ]
    matches = [name for name in matches if name in question_attributes] or matches
    if len(matches) == 1:
        return matches[0]
    if len(question_attributes) == 1:
        return question_attributes[0]
    if unit == "inr":
        return "price"
    if unit == "days":
        for name in ("delivery", "return"):
            if name in question_attributes:
                return name
    if unit == "months":
        for name in ("warranty", "shelf_life", "expiry", "return", "delivery"):
            if name in question_attributes:
                return name
    return matches[0] if matches else None


def extract_numeric_claims(
    answer: str, question_attributes: list[str]
) -> list[dict[str, Any]]:
    """Extract numeric claims with a unit and an attribute when possible."""
    if not isinstance(answer, str):
        answer = "" if answer is None else str(answer)
    question_attributes = list(question_attributes or [])
    cleaned = DOC_ID_RE.sub(" ", answer or "")
    claims: list[dict[str, Any]] = []
    for match in NUMBER_RE.finditer(cleaned):
        number = _clean_number(match.group(1))
        if number is None:
            continue
        start, end = match.span()
        window_start = max(0, start - 45)
        window = cleaned[window_start : min(len(cleaned), end + 45)]
        unit = _find_unit(window, anchor=(start + end) / 2 - window_start)
        if unit is None:
            # A bare number may inherit the single quantitative unit in the question.
            unit = None
        family, multiplier = UNIT_FAMILY.get(unit or "", (None, 1))
        base_value = number * multiplier if family else None
        attribute = _attribute_from_window(window, question_attributes, unit)
        claims.append(
            {
                "raw": match.group(0),
                "value": number,
                "unit": unit,
                "family": family,
                "base_value": base_value,
                "attribute": attribute,
                "start": start,
                "end": end,
                "window": window,
            }
        )
    return claims


def canonical_value(field: str, value: Any) -> tuple[str | None, float | None]:
    if value is None:
        return None, None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None, None
    if field in {"return_days", "delivery_days"}:
        return "time_days", numeric
    if field in {"warranty_months", "shelf_life_months", "expiry_months"}:
        return "time_months", numeric
    if field == "price_inr":
        return "money_inr", numeric
    return None, None


def expected_attribute_unit(attribute: str) -> str | None:
    return {
        "return": "time_days",
        "warranty": "time_months",
        "delivery": "time_days",
        "shelf_life": "time_months",
        "expiry": "time_months",
        "price": "money_inr",
    }.get(attribute)


def question_expected_value(question: str, attribute: str) -> tuple[str | None, float | None]:
    expected_unit = expected_attribute_unit(attribute)
    if expected_unit is None:
        return None, None
    cleaned = DOC_ID_RE.sub(" ", question or "")
    for match in NUMBER_RE.finditer(cleaned):
        value = _clean_number(match.group(1))
        if value is None:
            continue
        start, end = match.span()
        window_start = max(0, start - 30)
        window = cleaned[window_start : min(len(cleaned), end + 30)]
        unit = _find_unit(window, anchor=(start + end) / 2 - window_start)
        family, multiplier = UNIT_FAMILY.get(unit or "", (None, 1))
        if family == expected_unit:
            return family, value * multiplier
    return None, None


def question_single_unit(question: str, attributes: list[str]) -> str | None:
    if len(attributes) != 1:
        return None
    return expected_attribute_unit(attributes[0])


def has_both_marker(answer: str) -> bool:
    normalized = norm(answer)
    return " both " in f" {normalized} " or " both the " in f" {normalized} "
