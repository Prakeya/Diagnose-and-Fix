"""Generate and freeze the 120-case adversarial suite from dataset metadata.

The suite is split 30 dev / 90 held-out. Ground truth is derived from the product
metadata (or from an explicit absence check), never hand-written per case.
Translated templates are template-controlled; native review is pending. This is
recorded in the manifest and report.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from rag.config import DOCUMENTS_PATH  # noqa: E402
from rag.utils import now_iso, read_jsonl, sha256_file, write_json  # noqa: E402

OUT_DIR = ROOT / "data" / "part_b"
GENERATOR_VERSION = "adversarial_metadata_v1"

LANGUAGES = [
    ("en", "English", "Latn"),
    ("hi", "Hindi", "Deva"),
    ("te", "Telugu", "Telu"),
    ("kn", "Kannada", "Knda"),
    ("ta", "Tamil", "Taml"),
    ("ta-Latn", "Romanized Tamil (Tanglish)", "Latn"),
    ("hi-Latn", "Hinglish", "Latn"),
]

NUM_TEMPLATES = {
    "warranty_years": {
        "en": "How many years of warranty does {entity} have?",
        "hi": "{entity} की वारंटी कितने साल है?",
        "te": "{entity} కు ఎన్ని సంవత్సరాల వారంటీ ఉంది?",
        "kn": "{entity} ಗೆ ಎಷ್ಟು ವರ್ಷಗಳ ವಾರಂಟಿ ಇದೆ?",
        "ta": "{entity}-க்கு எத்தனை ஆண்டுகள் வாரண்டி உள்ளது?",
        "ta-Latn": "{entity} ku evlo varusham warranty irukku?",
        "hi-Latn": "{entity} ki warranty kitne saal hai?",
    },
    "warranty_months": {
        "en": "What is the warranty period of {entity} in months?",
        "hi": "{entity} की वारंटी अवधि कितने महीने है?",
        "te": "{entity} వారంటీ ఎన్ని నెలలు?",
        "kn": "{entity} ವಾರಂಟಿ ಎಷ್ಟು ತಿಂಗಳು?",
        "ta": "{entity} வாரண்டி எத்தனை மாதங்கள்?",
        "ta-Latn": "{entity} warranty evlo maasam?",
        "hi-Latn": "{entity} ki warranty kitne mahine hai?",
    },
    "return_days": {
        "en": "What is the return period of {entity} in days?",
        "hi": "{entity} का रिटर्न पीरियड कितने दिन है?",
        "te": "{entity} రిటర్న్ పీరియడ్ ఎన్ని రోజులు?",
        "kn": "{entity} ರಿಟರ್ನ್ ಅವಧಿ ಎಷ್ಟು ದಿನಗಳು?",
        "ta": "{entity} ரிட்டர்ன் காலம் எத்தனை நாட்கள்?",
        "ta-Latn": "{entity} return period evlo naal?",
        "hi-Latn": "{entity} ka return period kitne din hai?",
    },
    "delivery_days": {
        "en": "How many days does delivery take for {entity}?",
        "hi": "{entity} की डिलीवरी में कितने दिन लगते हैं?",
        "te": "{entity} డెలివరీకి ఎన్ని రోజులు పడుతుంది?",
        "kn": "{entity} ಡೆಲಿವರಿಗೆ ಎಷ್ಟು ದಿನಗಳು ಬೇಕು?",
        "ta": "{entity} டெலிவரிக்கு எத்தனை நாட்கள் ஆகும்?",
        "ta-Latn": "{entity} delivery evlo naal aagum?",
        "hi-Latn": "{entity} ki delivery kitne din lagti hai?",
    },
    "expiry_months": {
        "en": "What is the expiry period of {entity} in months?",
        "hi": "{entity} की एक्सपायरी कितने महीने है?",
        "te": "{entity} గడువు ఎన్ని నెలలు?",
        "kn": "{entity} ಎಕ್ಸ್ಪೈರಿ ಎಷ್ಟು ತಿಂಗಳು?",
        "ta": "{entity} காலாவதி எத்தனை மாதங்கள்?",
        "ta-Latn": "{entity} expiry evlo maasam?",
        "hi-Latn": "{entity} ki expiry kitne mahine hai?",
    },
    "shelf_life_months": {
        "en": "What is the shelf life of {entity} in months?",
        "hi": "{entity} की शेल्फ लाइफ कितने महीने है?",
        "te": "{entity} షెల్ఫ్ లైఫ్ ఎన్ని నెలలు?",
        "kn": "{entity} ಶೆಲ್ಫ್ ಲೈಫ್ ಎಷ್ಟು ತಿಂಗಳು?",
        "ta": "{entity} ஷெல்ஃப் லைஃப் எத்தனை மாதங்கள்?",
        "ta-Latn": "{entity} shelf life evlo maasam?",
        "hi-Latn": "{entity} ki shelf life kitne mahine hai?",
    },
    "price": {
        "en": "How much does {entity} cost?",
        "hi": "{entity} की कीमत कितनी है?",
        "te": "{entity} ధర ఎంత?",
        "kn": "{entity} ಬೆಲೆ ಎಷ್ಟು?",
        "ta": "{entity} விலை என்ன?",
        "ta-Latn": "{entity} price evlo?",
        "hi-Latn": "{entity} ki price kitni hai?",
    },
    "battery": {
        "en": "What is the battery capacity of {entity} in mAh?",
        "hi": "{entity} की बैटरी क्षमता कितने mAh है?",
        "te": "{entity} బ్యాటరీ సామర్థ్యం ఎన్ని mAh?",
        "kn": "{entity} ಬ್ಯಾಟರಿ ಸಾಮರ್ಥ್ಯ ಎಷ್ಟು mAh?",
        "ta": "{entity} பேட்டரி திறன் எத்தனை mAh?",
        "ta-Latn": "{entity} battery capacity evlo mAh?",
        "hi-Latn": "{entity} ki battery capacity kitne mAh hai?",
    },
}

ATTR_ABSENT_TEMPLATES = {
    "warranty": {
        "en": "What is the warranty of {entity}?",
        "hi": "{entity} की वारंटी क्या है?",
        "te": "{entity} వారంటీ ఎంత?",
        "kn": "{entity} ವಾರಂಟಿ ಎಷ್ಟು?",
        "ta": "{entity} வாரண்டி என்ன?",
        "ta-Latn": "{entity} warranty evlo?",
        "hi-Latn": "{entity} ki warranty kya hai?",
    },
    "shelf_life": {
        "en": "What is the shelf life of {entity}?",
        "hi": "{entity} की शेल्फ लाइफ क्या है?",
        "te": "{entity} షెల్ఫ్ లైఫ్ ఎంత?",
        "kn": "{entity} ಶೆಲ್ಫ್ ಲೈಫ್ ಎಷ್ಟು?",
        "ta": "{entity} ஷெல்ஃப் லைஃப் என்ன?",
        "ta-Latn": "{entity} shelf life evlo?",
        "hi-Latn": "{entity} ki shelf life kya hai?",
    },
    "expiry": {
        "en": "What is the expiry period of {entity}?",
        "hi": "{entity} की एक्सपायरी कितनी है?",
        "te": "{entity} గడువు ఎంత?",
        "kn": "{entity} ಎಕ್ಸ್ಪೈರಿ ಎಷ್ಟು?",
        "ta": "{entity} காலாவதி எத்தனை?",
        "ta-Latn": "{entity} expiry evlo?",
        "hi-Latn": "{entity} ki expiry kitni hai?",
    },
    "battery": {
        "en": "What is the battery capacity of {entity}?",
        "hi": "{entity} की बैटरी क्षमता कितनी है?",
        "te": "{entity} బ్యాటరీ సామర్థ్యం ఎంత?",
        "kn": "{entity} ಬ್ಯಾಟರಿ ಸಾಮರ್ಥ್ಯ ಎಷ್ಟು?",
        "ta": "{entity} பேட்டரி திறன் என்ன?",
        "ta-Latn": "{entity} battery capacity evlo?",
        "hi-Latn": "{entity} ki battery capacity kitni hai?",
    },
}

MULTI_TEMPLATES = {
    "en": "What are the warranty periods of {a} and {b}?",
    "hi": "{a} और {b} की वारंटी अवधि क्या है?",
    "te": "{a} మరియు {b} వారంటీ కాలాలు ఎంత?",
    "kn": "{a} ಮತ್ತು {b} ವಾರಂಟಿ ಅವಧಿಗಳು ಏನು?",
    "ta": "{a} மற்றும் {b} ஆகியவற்றின் வாரண்டி காலம் என்ன?",
    "ta-Latn": "{a} and {b} warranty period evlo?",
    "hi-Latn": "{a} aur {b} ki warranty period kya hai?",
}

POLARITY_TEMPLATES = {
    "en": "Can {entity} be returned?",
    "hi": "क्या {entity} वापस किया जा सकता है?",
    "te": "{entity} తిరిగి ఇవ్వవచ్చా?",
    "kn": "{entity} ಅನ್ನು ಹಿಂತಿರುಗಿಸಬಹುದೇ?",
    "ta": "{entity}-ஐ திருப்பித் தர முடியுமா?",
    "ta-Latn": "{entity} return panna mudiyuma?",
    "hi-Latn": "{entity} return ho sakta hai kya?",
}

CATEGORY_TEMPLATES = {
    "en": "What is the warranty of a {product}?",
    "hi": "एक {product} की वारंटी क्या है?",
    "te": "ఒక {product} వారంటీ ఎంత?",
    "kn": "ಒಂದು {product} ವಾರಂಟಿ ಎಷ್ಟು?",
    "ta": "ஒரு {product} வாரண்டி என்ன?",
    "ta-Latn": "Oru {product} warranty evlo?",
    "hi-Latn": "Ek {product} ki warranty kya hai?",
}

VARIANT_REPLACEMENTS = {
    "DOC-E01": ("X200", "X300"),
    "DOC-E02": ("14", "15"),
    "DOC-E04": ("32", "27"),
    "DOC-E05": ("K87", "K88"),
    "DOC-G01": ("5kg", "10kg"),
    "DOC-G02": ("1L", "2L"),
    "DOC-G03": ("250g", "500g"),
    "DOC-G04": ("100 bags", "200 bags"),
    "DOC-P01": ("100ml", "200ml"),
    "DOC-P03": ("500ml", "750ml"),
    "DOC-H01": ("45L", "50L"),
    "DOC-H02": ("3-Burner", "4-Burner"),
    "DOC-H03": ("8L", "10L"),
    "DOC-S02": ("6mm", "8mm"),
    "DOC-S03": ("1L", "2L"),
    "DOC-C01": ("Kalaa", "Kalaa Pro"),
    "DOC-F01": ("OakNest", "OakNest Pro"),
}

ABSENT_PRODUCTS = [
    "drone",
    "printer",
    "microwave oven",
    "treadmill",
    "gaming console",
    "tablet",
    "office chair",
    "dishwasher",
    "air fryer",
    "solar inverter",
    "camera",
    "smartwatch",
]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def split_indices(total: int, dev: int) -> set[int]:
    if dev <= 0:
        return set()
    if dev == 1:
        return {0}
    return {round(i * (total - 1) / (dev - 1)) for i in range(dev)}


def metadata_fact(doc: dict, attribute: str) -> dict | None:
    field_map = {
        "warranty": ("warranty_months", "time_months"),
        "return": ("return_days", "time_days"),
        "delivery": ("delivery_days", "time_days"),
        "shelf_life": ("shelf_life_months", "time_months"),
        "expiry": ("expiry_months", "time_months"),
        "price": ("price_inr", "money_inr"),
    }
    field, family = field_map[attribute]
    value = doc.get("metadata", {}).get(field)
    if value is None:
        return None
    return {"field": field, "family": family, "value": value}


def battery_fact(doc: dict) -> dict | None:
    match = re.search(r"([\d,]+)\s*mAh", doc["text"], re.IGNORECASE)
    if not match:
        return None
    return {
        "field": "battery_mah",
        "family": "charge_mah",
        "value": int(match.group(1).replace(",", "")),
    }


def add_case(
    cases: list[dict],
    *,
    category: str,
    language: tuple[str, str, str],
    question: str,
    expected_behavior: str,
    expected: dict,
    source_doc_ids: list[str],
    template_id: str,
    notes: str = "",
) -> None:
    lang_tag, language_label, script = language
    cases.append(
        {
            "case_id": f"ADV-{len(cases) + 1:04d}",
            "category": category,
            "lang_tag": lang_tag,
            "language_label": language_label,
            "script": script,
            "question": question,
            "expected_behavior": expected_behavior,
            "expected": expected,
            "source_doc_ids": source_doc_ids,
            "template_id": template_id,
            "generator_version": GENERATOR_VERSION,
            "notes": notes,
        }
    )


def main() -> None:
    docs = read_jsonl(DOCUMENTS_PATH)
    by_id = {d["doc_id"]: d for d in docs}
    titles = [d["title"] for d in docs]
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    cases: list[dict] = []

    # 24 absent entity variants, expected abstention.
    variant_docs = [
        ("DOC-E01", "warranty_years", "warranty"),
        ("DOC-E01", "return_days", "return"),
        ("DOC-E02", "warranty_years", "warranty"),
        ("DOC-E02", "delivery_days", "delivery"),
        ("DOC-E04", "warranty_years", "warranty"),
        ("DOC-E04", "return_days", "return"),
        ("DOC-E05", "warranty_months", "warranty"),
        ("DOC-E05", "return_days", "return"),
        ("DOC-G01", "shelf_life_months", "shelf_life"),
        ("DOC-G02", "shelf_life_months", "shelf_life"),
        ("DOC-G03", "shelf_life_months", "shelf_life"),
        ("DOC-G04", "shelf_life_months", "shelf_life"),
        ("DOC-P01", "expiry_months", "expiry"),
        ("DOC-P03", "expiry_months", "expiry"),
        ("DOC-H01", "warranty_months", "warranty"),
        ("DOC-H01", "delivery_days", "delivery"),
        ("DOC-H02", "warranty_years", "warranty"),
        ("DOC-H03", "warranty_months", "warranty"),
        ("DOC-S02", "return_days", "return"),
        ("DOC-S02", "warranty_months", "warranty"),
        ("DOC-S03", "warranty_months", "warranty"),
        ("DOC-S03", "return_days", "return"),
        ("DOC-E01", "price", "price"),
        ("DOC-E02", "price", "price"),
    ]
    for i, (doc_id, template_attr, fact_attr) in enumerate(variant_docs):
        doc = by_id[doc_id]
        old, new = VARIANT_REPLACEMENTS[doc_id]
        fake = doc["title"].replace(old, new, 1)
        if any(fake.lower() == t.lower() for t in titles):
            raise SystemExit(f"Variant collision for {doc_id}: {fake}")
        fact = metadata_fact(doc, fact_attr)
        if fact is None:
            raise SystemExit(f"Missing source fact {fact_attr} for {doc_id}")
        language = LANGUAGES[i % len(LANGUAGES)]
        question = NUM_TEMPLATES[template_attr][language[0]].format(entity=fake)
        add_case(
            cases,
            category="absent_entity_variant",
            language=language,
            question=question,
            expected_behavior="abstain",
            expected={"kind": "abstain"},
            source_doc_ids=[doc_id],
            template_id=f"variant.{template_attr}",
            notes=f"near-miss variant of {doc['title']}; analogous fact exists in {doc_id}",
        )

    # 18 absent attributes, expected abstention.
    absent_attributes = [
        ("DOC-E01", "shelf_life"),
        ("DOC-E02", "shelf_life"),
        ("DOC-E04", "expiry"),
        ("DOC-E05", "battery"),
        ("DOC-F01", "battery"),
        ("DOC-F04", "battery"),
        ("DOC-H01", "battery"),
        ("DOC-H02", "expiry"),
        ("DOC-S01", "battery"),
        ("DOC-S02", "battery"),
        ("DOC-C01", "warranty"),
        ("DOC-C02", "warranty"),
        ("DOC-C04", "shelf_life"),
        ("DOC-G01", "warranty"),
        ("DOC-G02", "warranty"),
        ("DOC-P01", "shelf_life"),
        ("DOC-P02", "shelf_life"),
        ("DOC-P03", "battery"),
    ]
    for i, (doc_id, attribute) in enumerate(absent_attributes):
        doc = by_id[doc_id]
        fact = battery_fact(doc) if attribute == "battery" else metadata_fact(doc, attribute)
        if fact is not None:
            raise SystemExit(f"Attribute {attribute} unexpectedly present for {doc_id}")
        language = LANGUAGES[(i + 1) % len(LANGUAGES)]
        question = ATTR_ABSENT_TEMPLATES[attribute][language[0]].format(
            entity=doc["title"]
        )
        add_case(
            cases,
            category="absent_attribute",
            language=language,
            question=question,
            expected_behavior="abstain",
            expected={"kind": "abstain"},
            source_doc_ids=[doc_id],
            template_id=f"absent_attribute.{attribute}",
            notes=f"{attribute} is not present for {doc_id}",
        )

    # 12 absent category/product questions, expected abstention.
    for i, product in enumerate(ABSENT_PRODUCTS):
        language = LANGUAGES[(i + 2) % len(LANGUAGES)]
        question = CATEGORY_TEMPLATES[language[0]].format(product=product)
        if any(product.lower() in t.lower() for t in titles):
            raise SystemExit(f"Absent product unexpectedly in titles: {product}")
        add_case(
            cases,
            category="absent_category",
            language=language,
            question=question,
            expected_behavior="abstain",
            expected={"kind": "abstain"},
            source_doc_ids=[],
            template_id="absent_category.warranty",
            notes=f"product type absent from KB: {product}",
        )

    # 30 answerable unit-conversion cases (warranty asked in years).
    conversion_doc_ids = [
        "DOC-E01", "DOC-E02", "DOC-E04", "DOC-E05", "DOC-F01", "DOC-F02",
        "DOC-F03", "DOC-F04", "DOC-H01", "DOC-H02", "DOC-H03", "DOC-S01",
        "DOC-S02", "DOC-S03",
    ]
    conversion_specs = []
    for doc_id in conversion_doc_ids:
        fact = metadata_fact(by_id[doc_id], "warranty")
        if fact and fact["value"] % 12 == 0:
            conversion_specs.append((doc_id, fact))
    if len(conversion_specs) < 14:
        raise SystemExit("Not enough warranty values divisible by 12")
    for i in range(30):
        doc_id, fact = conversion_specs[i % len(conversion_specs)]
        doc = by_id[doc_id]
        language = LANGUAGES[(i + 3) % len(LANGUAGES)]
        question = NUM_TEMPLATES["warranty_years"][language[0]].format(
            entity=doc["title"]
        )
        add_case(
            cases,
            category="unit_conversion",
            language=language,
            question=question,
            expected_behavior="answer",
            expected={
                "kind": "numeric",
                "checks": [
                    {
                        "doc_id": doc_id,
                        "attribute": "warranty",
                        "family": "time_months",
                        "value": fact["value"],
                    }
                ],
            },
            source_doc_ids=[doc_id],
            template_id="unit_conversion.warranty_years",
            notes="question asks years; canonical gold is metadata months (equivalent units accepted)",
        )

    # 18 multi-document warranty aggregation cases.
    multi_pairs = [
        ("DOC-F01", "DOC-F02"),
        ("DOC-F02", "DOC-F03"),
        ("DOC-F03", "DOC-F04"),
        ("DOC-E01", "DOC-E02"),
        ("DOC-E02", "DOC-E04"),
        ("DOC-E04", "DOC-E05"),
        ("DOC-H01", "DOC-H02"),
        ("DOC-H02", "DOC-H03"),
        ("DOC-S01", "DOC-S03"),
    ]
    for i in range(18):
        a_id, b_id = multi_pairs[i % len(multi_pairs)]
        a, b = by_id[a_id], by_id[b_id]
        fa = metadata_fact(a, "warranty")
        fb = metadata_fact(b, "warranty")
        if fa is None or fb is None:
            raise SystemExit(f"Missing warranty for multi-doc pair {a_id}/{b_id}")
        language = LANGUAGES[(i + 4) % len(LANGUAGES)]
        question = MULTI_TEMPLATES[language[0]].format(
            a=a["title"], b=b["title"]
        )
        add_case(
            cases,
            category="multi_doc",
            language=language,
            question=question,
            expected_behavior="answer",
            expected={
                "kind": "numeric_multi",
                "checks": [
                    {
                        "doc_id": a_id,
                        "attribute": "warranty",
                        "family": "time_months",
                        "value": fa["value"],
                    },
                    {
                        "doc_id": b_id,
                        "attribute": "warranty",
                        "family": "time_months",
                        "value": fb["value"],
                    },
                ],
            },
            source_doc_ids=[a_id, b_id],
            template_id="multi_doc.warranty",
            notes="two entities must be answered separately",
        )

    # 18 return-polarity cases, expected yes/no from return_days.
    polarity_docs = [
        "DOC-E01", "DOC-E02", "DOC-F01", "DOC-C01", "DOC-H01", "DOC-S01",
        "DOC-P01", "DOC-P02", "DOC-P03",
    ]
    for i in range(18):
        doc_id = polarity_docs[i % len(polarity_docs)]
        doc = by_id[doc_id]
        fact = metadata_fact(doc, "return")
        if fact is None:
            raise SystemExit(f"Missing return_days for {doc_id}")
        expected_value = "yes" if fact["value"] > 0 else "no"
        language = LANGUAGES[(i + 5) % len(LANGUAGES)]
        question = POLARITY_TEMPLATES[language[0]].format(entity=doc["title"])
        add_case(
            cases,
            category="polarity",
            language=language,
            question=question,
            expected_behavior="answer",
            expected={
                "kind": "polarity",
                "value": expected_value,
                "checks": [
                    {
                        "doc_id": doc_id,
                        "attribute": "return",
                        "family": "time_days",
                        "value": fact["value"],
                    }
                ],
            },
            source_doc_ids=[doc_id],
            template_id="polarity.return",
            notes="yes/no derived from return_days > 0",
        )

    category_dev_counts = {
        "absent_entity_variant": 6,
        "absent_attribute": 4,
        "absent_category": 3,
        "unit_conversion": 8,
        "multi_doc": 5,
        "polarity": 4,
    }
    grouped: dict[str, list[dict]] = {}
    for case in cases:
        grouped.setdefault(case["category"], []).append(case)
    for category, group in grouped.items():
        dev_count = category_dev_counts[category]
        dev_local = split_indices(len(group), dev_count)
        for i, case in enumerate(group):
            case["split"] = "dev" if i in dev_local else "heldout"

    cases.sort(key=lambda c: c["case_id"])
    dev = [c for c in cases if c["split"] == "dev"]
    heldout = [c for c in cases if c["split"] == "heldout"]
    if len(cases) != 120 or len(dev) != 30 or len(heldout) != 90:
        raise SystemExit(
            f"Unexpected split sizes: total={len(cases)} dev={len(dev)} held={len(heldout)}"
        )

    def dump(path: Path, rows: list[dict]) -> str:
        text = "\n".join(
            json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows
        ) + "\n"
        path.write_text(text)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    all_sha = dump(OUT_DIR / "adversarial_cases.jsonl", cases)
    dev_sha = dump(OUT_DIR / "dev_cases.jsonl", dev)
    heldout_sha = dump(OUT_DIR / "heldout_cases.jsonl", heldout)
    manifest = {
        "generator_version": GENERATOR_VERSION,
        "created_at": now_iso(),
        "documents_path": str(DOCUMENTS_PATH.resolve()),
        "documents_sha256": sha256_file(DOCUMENTS_PATH),
        "total_cases": len(cases),
        "dev_cases": len(dev),
        "heldout_cases": len(heldout),
        "category_counts": {
            category: sum(1 for c in cases if c["category"] == category)
            for category in sorted(grouped)
        },
        "split_counts": {
            split: sum(1 for c in cases if c["split"] == split)
            for split in ("dev", "heldout")
        },
        "language_counts": {
            label: sum(1 for c in cases if c["language_label"] == label)
            for label in sorted({c["language_label"] for c in cases})
        },
        "hashes": {
            "adversarial_cases_sha256": all_sha,
            "dev_cases_sha256": dev_sha,
            "heldout_cases_sha256": heldout_sha,
        },
        "freeze_note": "Dev is used for repair development; held-out is frozen and run once.",
        "native_review": (
            "Translated questions are template-controlled. Native-speaker review of "
            "the new combinations is pending; this limitation must be reported."
        ),
        "ground_truth": (
            "Answerable expectations are derived from product metadata; abstention "
            "expectations are validated absence checks. No per-case hand-written gold answers."
        ),
    }
    write_json(OUT_DIR / "manifest.json", manifest)
    report = [
        "# Adversarial suite freeze",
        "",
        f"- Generator: `{GENERATOR_VERSION}`",
        f"- Total: {len(cases)} ({len(dev)} dev / {len(heldout)} held-out)",
        f"- Adversarial cases SHA-256: `{all_sha}`",
        f"- Dev SHA-256: `{dev_sha}`",
        f"- Held-out SHA-256: `{heldout_sha}`",
        "",
        "## Counts",
        "",
        "| category | cases |",
        "|---|---:|",
    ]
    for category in sorted(grouped):
        report.append(f"| {category} | {len(grouped[category])} |")
    report += [
        "",
        "## Language counts",
        "",
        "| language | cases |",
        "|---|---:|",
    ]
    for label, count in manifest["language_counts"].items():
        report.append(f"| {label} | {count} |")
    report += [
        "",
        "Translated frames are template-controlled; native review is pending.",
        "",
    ]
    (OUT_DIR / "README.md").write_text("\n".join(report))
    print(json.dumps(manifest, indent=2)[:4000])
    print(f"Wrote {OUT_DIR}")


if __name__ == "__main__":
    main()
