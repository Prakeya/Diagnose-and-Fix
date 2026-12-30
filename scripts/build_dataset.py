"""Build the controlled knowledge base and the ground-truth query set.

Run from the project root:
    python scripts/build_dataset.py

The pipeline never reads data/test_queries.jsonl: gold answers, relevant
document IDs and distractor IDs are kept here for independent evaluation.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS_PATH = ROOT / "data" / "documents.jsonl"
QUERIES_PATH = ROOT / "data" / "test_queries.jsonl"


def base_metadata(
    brand: str,
    price: int,
    return_days: int | None,
    warranty_months: int | None,
    delivery_days: int,
    cod: bool,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "brand": brand,
        "price_inr": price,
        "return_days": return_days,
        "warranty_months": warranty_months,
        "delivery_days": delivery_days,
        "cod_available": cod,
        **extra,
    }


def make_doc(
    doc_id: str,
    title: str,
    category: str,
    language: str,
    overview: str,
    returns: str,
    delivery: str,
    metadata: dict[str, Any],
    translation_of: str | None = None,
) -> dict[str, Any]:
    text = (
        f"Overview: {overview}\n\n"
        f"Returns and warranty: {returns}\n\n"
        f"Delivery and payment: {delivery}"
    )
    doc: dict[str, Any] = {
        "doc_id": doc_id,
        "title": title,
        "category": category,
        "language": language,
        "text": text,
        "metadata": metadata,
    }
    if translation_of:
        doc["translation_of"] = translation_of
    return doc


def delivery_sentence(days: int, cod: bool) -> str:
    payment = (
        "Cash on delivery is available for this item."
        if cod
        else "Cash on delivery is not available; this item ships on prepaid orders only."
    )
    return f"Standard delivery takes {days} days across serviceable PIN codes. {payment}"


DOCUMENTS: list[dict[str, Any]] = []


def add_electronics(
    doc_id: str,
    title: str,
    product_type: str,
    brand: str,
    price: int,
    warranty: int,
    delivery: int,
    cod: bool,
    specs: str,
) -> None:
    DOCUMENTS.append(
        make_doc(
            doc_id,
            title,
            "Electronics",
            "English",
            f"The {title} is a {product_type} from {brand}. {specs} The listed price is ₹{price:,}.",
            f"The {title} can be returned within 9 days of delivery for a full refund, "
            f"provided the box and all accessories are intact. The manufacturer warranty "
            f"is {warranty} months and covers manufacturing defects.",
            delivery_sentence(delivery, cod),
            base_metadata(brand, price, 9, warranty, delivery, cod),
        )
    )


add_electronics(
    "DOC-E01",
    "VoltEdge X200 Smartphone",
    "5G smartphone",
    "VoltEdge",
    18999,
    12,
    2,
    True,
    "It has a 6.7-inch AMOLED display, 8 GB RAM, 128 GB storage and a 5,000 mAh "
    "battery. It is available in Midnight Blue and Silver and weighs 186 g.",
)
add_electronics(
    "DOC-E02",
    "NimbusBook 14 Laptop",
    "ultrabook laptop",
    "Nimbus",
    54999,
    24,
    4,
    False,
    "It has a 14-inch full-HD display, 16 GB RAM, a 512 GB SSD and weighs 1.35 kg. "
    "It runs Windows 11.",
)
add_electronics(
    "DOC-E03",
    "AerPods Pro Earbuds",
    "pair of wireless earbuds",
    "Aer",
    2499,
    6,
    1,
    True,
    "They offer active noise cancellation, Bluetooth 5.3 and up to 32 hours of "
    "listening time with the charging case. They are IPX5 water resistant.",
)
add_electronics(
    "DOC-E04",
    "PixelView 32 Monitor",
    "32-inch computer monitor",
    "PixelView",
    16499,
    36,
    3,
    False,
    "It is a 32-inch 2K QHD IPS monitor with a 165 Hz refresh rate and HDMI plus "
    "DisplayPort inputs.",
)
add_electronics(
    "DOC-E05",
    "ClickCraft K87 Mechanical Keyboard",
    "mechanical keyboard",
    "ClickCraft",
    4299,
    12,
    2,
    True,
    "It is an 87-key hot-swappable mechanical keyboard with RGB backlighting and a "
    "detachable USB-C cable.",
)


def add_grocery(
    doc_id: str,
    title: str,
    brand: str,
    price: int,
    shelf_life: int,
    delivery: int,
    cod: bool,
    overview: str,
) -> None:
    DOCUMENTS.append(
        make_doc(
            doc_id,
            title,
            "Groceries",
            "English",
            f"{overview} It is sold by {brand} and priced at ₹{price:,}.",
            f"Unopened packs of the {title} can be returned within 3 days of delivery. "
            f"The shelf life is {shelf_life} months from the packing date, which is "
            f"printed on the pack. Opened food packs cannot be returned.",
            delivery_sentence(delivery, cod),
            base_metadata(brand, price, 3, None, delivery, cod, shelf_life_months=shelf_life),
        )
    )


add_grocery(
    "DOC-G01",
    "Golden Harvest Basmati Rice 5kg",
    "Golden Harvest",
    649,
    12,
    1,
    True,
    "Golden Harvest Basmati Rice is an aged long-grain basmati rice packed in a "
    "resealable 5 kg bag.",
)
add_grocery(
    "DOC-G02",
    "Kavi Cold-Pressed Coconut Oil 1L",
    "Kavi",
    399,
    9,
    1,
    True,
    "Kavi Cold-Pressed Coconut Oil is extracted in small batches and sold in a "
    "1 litre glass bottle.",
)
add_grocery(
    "DOC-G03",
    "Madhur Masala Chai Blend 250g",
    "Madhur",
    180,
    6,
    2,
    True,
    "Madhur Masala Chai Blend combines Assam CTC tea with ginger, cardamom and cloves "
    "in a 250 g tin.",
)
add_grocery(
    "DOC-G04",
    "Nilgiri Green Tea 100 bags",
    "Nilgiri",
    450,
    18,
    2,
    True,
    "Nilgiri Green Tea contains 100 pyramid tea bags of whole-leaf green tea from the "
    "Nilgiri hills.",
)


def add_clothing(
    doc_id: str,
    title: str,
    brand: str,
    price: int,
    delivery: int,
    cod: bool,
    overview: str,
    seam_warranty_months: int | None = None,
) -> None:
    warranty_text = (
        f"A {seam_warranty_months}-month seam warranty covers manufacturing defects."
        if seam_warranty_months
        else "No manufacturing warranty is offered."
    )
    DOCUMENTS.append(
        make_doc(
            doc_id,
            title,
            "Clothing",
            "English",
            f"The {title} is sold by {brand}. {overview} The listed price is ₹{price:,}.",
            f"The {title} can be returned within 7 days of delivery if the tags are "
            f"intact and the item is unworn and unwashed. {warranty_text}",
            delivery_sentence(delivery, cod),
            base_metadata(brand, price, 7, seam_warranty_months, delivery, cod),
        )
    )


add_clothing(
    "DOC-C01",
    "Kalaa Cotton Kurta",
    "Kalaa",
    1199,
    3,
    True,
    "It is a women's straight-cut kurta made of 100% cotton, available in sizes S to "
    "XXL and in four colours.",
)
add_clothing(
    "DOC-C02",
    "UrbanThread Denim Jacket",
    "UrbanThread",
    2799,
    4,
    True,
    "It is a unisex jacket made from 12 oz dark-indigo denim, available in sizes XS to XXL.",
)
add_clothing(
    "DOC-C03",
    "Mysa Silk Saree",
    "Mysa",
    4999,
    3,
    True,
    "It is a 6.3-metre art-silk saree with an unstitched 0.8-metre blouse piece; it is "
    "hand wash only.",
)
add_clothing(
    "DOC-C04",
    "TrekGear Rain Jacket",
    "TrekGear",
    3499,
    5,
    True,
    "It is a packable rain jacket with a waterproof rating of 10,000 mm and taped "
    "seams, available in sizes S to XXL.",
    seam_warranty_months=6,
)


def add_furniture(
    doc_id: str,
    title: str,
    brand: str,
    price: int,
    warranty: int,
    delivery: int,
    cod: bool,
    overview: str,
) -> None:
    DOCUMENTS.append(
        make_doc(
            doc_id,
            title,
            "Furniture",
            "English",
            f"The {title} is sold by {brand}. {overview} The listed price is ₹{price:,}.",
            f"The {title} can be returned within 12 days of delivery for a full refund, "
            f"provided it is in the original packaging. The manufacturer warranty is "
            f"{warranty} months and covers manufacturing defects.",
            delivery_sentence(delivery, cod),
            base_metadata(brand, price, 12, warranty, delivery, cod),
        )
    )


add_furniture(
    "DOC-F01",
    "OakNest Study Desk",
    "OakNest",
    8999,
    12,
    6,
    True,
    "It is a 120 cm by 60 cm study desk made of engineered oak with two drawers. "
    "Assembly is included in the price.",
)
add_furniture(
    "DOC-F02",
    "SleepWell Ortho Mattress",
    "SleepWell",
    15499,
    120,
    5,
    True,
    "It is an 8-inch orthopaedic foam mattress in queen size, measuring 60 by 78 inches.",
)
add_furniture(
    "DOC-F03",
    "WillowCane Bookshelf",
    "WillowCane",
    6499,
    24,
    7,
    True,
    "It is a five-shelf bamboo bookshelf that is 180 cm tall.",
)
add_furniture(
    "DOC-F04",
    "CloudNine Recliner",
    "CloudNine",
    21999,
    36,
    8,
    False,
    "It is a manual-recline faux-leather chair with a maximum load rating of 120 kg.",
)


def add_pharmacy(
    doc_id: str,
    title: str,
    brand: str,
    price: int,
    expiry_months: int,
    delivery: int,
    cod: bool,
    overview: str,
) -> None:
    DOCUMENTS.append(
        make_doc(
            doc_id,
            title,
            "Pharmacy",
            "English",
            f"{overview} It is sold by {brand} and priced at ₹{price:,}.",
            f"Returns are not accepted for the {title} because of hygiene and safety "
            f"regulations. If the item arrives damaged or incorrect, report it to support "
            f"within 48 hours of delivery for a replacement. The expiry period is "
            f"{expiry_months} months from the date of manufacture.",
            delivery_sentence(delivery, cod),
            base_metadata(brand, price, 0, None, delivery, cod, expiry_months=expiry_months),
        )
    )


add_pharmacy(
    "DOC-P01",
    "Sanjeevani Cough Syrup 100ml",
    "Sanjeevani",
    145,
    24,
    2,
    True,
    "Sanjeevani Cough Syrup is a sugar-free ayurvedic cough syrup in a sealed 100 ml bottle.",
)
add_pharmacy(
    "DOC-P02",
    "AloeFresh Burn Gel 50g",
    "AloeFresh",
    210,
    18,
    2,
    True,
    "AloeFresh Burn Gel is a topical aloe-vera burn gel in a 50 g tube.",
)
add_pharmacy(
    "DOC-P03",
    "DentoCare Mouthwash 500ml",
    "DentoCare",
    299,
    24,
    2,
    True,
    "DentoCare Mouthwash is an alcohol-free daily mouthwash in a 500 ml bottle.",
)


def add_sports(
    doc_id: str,
    title: str,
    brand: str,
    price: int,
    warranty: int,
    delivery: int,
    cod: bool,
    overview: str,
) -> None:
    DOCUMENTS.append(
        make_doc(
            doc_id,
            title,
            "Sports",
            "English",
            f"The {title} is sold by {brand}. {overview} The listed price is ₹{price:,}.",
            f"The {title} can be returned within 10 days of delivery if it is unused and "
            f"in its original packaging. The manufacturer warranty is {warranty} months "
            f"and covers manufacturing defects.",
            delivery_sentence(delivery, cod),
            base_metadata(brand, price, 10, warranty, delivery, cod),
        )
    )


add_sports(
    "DOC-S01",
    "StrideMax Running Shoes",
    "StrideMax",
    3999,
    12,
    3,
    True,
    "They are lightweight running shoes with a breathable mesh upper, available in UK "
    "sizes 6 to 11.",
)
add_sports(
    "DOC-S02",
    "FlexCore Yoga Mat 6mm",
    "FlexCore",
    899,
    12,
    2,
    True,
    "It is a 6 mm TPE yoga mat measuring 183 cm by 61 cm and includes a carry strap.",
)
add_sports(
    "DOC-S03",
    "AquaPro Steel Water Bottle 1L",
    "AquaPro",
    749,
    24,
    2,
    True,
    "It is a double-wall vacuum-insulated steel bottle that keeps drinks cold for 24 "
    "hours or hot for 12 hours.",
)


def add_home(
    doc_id: str,
    title: str,
    brand: str,
    price: int,
    warranty: int,
    delivery: int,
    cod: bool,
    overview: str,
) -> None:
    DOCUMENTS.append(
        make_doc(
            doc_id,
            title,
            "Home & Kitchen",
            "English",
            f"The {title} is sold by {brand}. {overview} The listed price is ₹{price:,}.",
            f"The {title} can be returned within 15 days of delivery for a full refund, "
            f"provided it is in the original packaging. The manufacturer warranty is "
            f"{warranty} months and covers manufacturing defects.",
            delivery_sentence(delivery, cod),
            base_metadata(brand, price, 15, warranty, delivery, cod),
        )
    )


add_home(
    "DOC-H01",
    "MistCool Air Cooler 45L",
    "MistCool",
    9499,
    12,
    4,
    True,
    "It has a 45-litre water tank, three fan speeds and a 120 W motor.",
)
add_home(
    "DOC-H02",
    "BrightBurn 3-Burner Gas Stove",
    "BrightBurn",
    5999,
    24,
    5,
    True,
    "It has a toughened-glass top, auto-ignition and three brass burners. Installation "
    "costs ₹499 extra.",
)
add_home(
    "DOC-H03",
    "PureFlow Water Purifier 8L",
    "PureFlow",
    12999,
    24,
    3,
    False,
    "It uses RO and UV purification, has an 8-litre storage tank and includes free installation.",
)


def add_translation(
    source_doc_id: str,
    doc_id: str,
    title: str,
    language: str,
    overview: str,
    returns: str,
    delivery: str,
) -> None:
    source = next(d for d in DOCUMENTS if d["doc_id"] == source_doc_id)
    DOCUMENTS.append(
        make_doc(
            doc_id,
            title,
            source["category"],
            language,
            overview,
            returns,
            delivery,
            dict(source["metadata"]),
            translation_of=source_doc_id,
        )
    )


add_translation(
    "DOC-E01",
    "DOC-E01-TE",
    "VoltEdge X200 Smartphone (Telugu)",
    "Telugu",
    "VoltEdge X200 అనేది VoltEdge కంపెనీ తయారు చేసిన 5G స్మార్ట్‌ఫోన్. ఇందులో 6.7 అంగుళాల "
    "AMOLED డిస్‌ప్లే, 8 GB RAM, 128 GB స్టోరేజ్ మరియు 5,000 mAh బ్యాటరీ ఉన్నాయి. ఇది "
    "Midnight Blue మరియు Silver రంగుల్లో లభిస్తుంది; బరువు 186 గ్రాములు. ధర ₹18,999.",
    "బాక్స్ మరియు యాక్సెసరీలు చెక్కుచెదరకుండా ఉంటే, డెలివరీ తర్వాత 9 రోజుల్లో ఈ ఫోన్‌ను "
    "పూర్తి రీఫండ్ కోసం తిరిగి ఇవ్వవచ్చు. తయారీ లోపాలకు 12 నెలల తయారీదారు వారంటీ ఉంటుంది.",
    "సేవా ప్రాంతాల్లో డెలివరీకి 2 రోజులు పడుతుంది. ఈ వస్తువుకు క్యాష్ ఆన్ డెలివరీ అందుబాటులో ఉంది.",
)
add_translation(
    "DOC-G01",
    "DOC-G01-HI",
    "Golden Harvest Basmati Rice 5kg (Hindi)",
    "Hindi",
    "Golden Harvest Basmati Rice 5kg एक एज्ड लॉन्ग-ग्रेन बासमती चावल है जो 5 किलो के "
    "रीसील करने योग्य बैग में आता है। इसकी कीमत ₹649 है।",
    "बंद पैक को डिलीवरी के 3 दिन के भीतर लौटाया जा सकता है। पैकिंग की तारीख से इसकी शेल्फ "
    "लाइफ 12 महीने है; पैकिंग की तारीख पैक पर छपी है। खोले गए खाद्य पैक वापस नहीं किए जा सकते।",
    "सर्विसेबल पिन कोड पर डिलीवरी में 1 दिन लगता है। इस आइटम पर कैश ऑन डिलीवरी उपलब्ध है।",
)
add_translation(
    "DOC-C01",
    "DOC-C01-TA",
    "Kalaa Cotton Kurta (Tamil)",
    "Tamil",
    "Kalaa Cotton Kurta என்பது 100% பருத்தியால் செய்யப்பட்ட பெண்களுக்கான நேரான வெட்டு "
    "குர்தா. இது S முதல் XXL வரை அளவுகளிலும் நான்கு நிறங்களிலும் கிடைக்கிறது. விலை ₹1,199.",
    "டேக் செய்யப்பட்ட நிலையில், அணியாத, அலசாத பொருளை டெலிவரியிலிருந்து 7 நாட்களுக்குள் "
    "திருப்பித் தரலாம். இந்தப் பொருளுக்கு தயாரிப்பு உத்தரவாதம் இல்லை.",
    "சேவை கிடைக்கும் பின்கோடுகளுக்கு டெலிவரி 3 நாட்கள் ஆகும். கேஷ் ஆன் டெலிவரி உள்ளது.",
)
add_translation(
    "DOC-P01",
    "DOC-P01-KN",
    "Sanjeevani Cough Syrup 100ml (Kannada)",
    "Kannada",
    "Sanjeevani Cough Syrup 100ml ಒಂದು ಸೀಲ್ ಮಾಡಿದ 100 ಮಿಲಿ ಬಾಟಲಿಯಲ್ಲಿರುವ ಸಕ್ಕರೆ-ರಹಿತ "
    "ಆಯುರ್ವೇದ ಕೆಮ್ಮಿನ ಸಿರಪ್. ಬೆಲೆ ₹145.",
    "ನೈರ್ಮಲ್ಯ ಮತ್ತು ಸುರಕ್ಷತಾ ನಿಯಮಗಳ ಕಾರಣ ಈ ಉತ್ಪನ್ನವನ್ನು ಹಿಂತಿರುಗಿಸಲು ಸ್ವೀಕರಿಸಲಾಗುವುದಿಲ್ಲ. "
    "ಹಾನಿಯಾದ ಅಥವಾ ತಪ್ಪಾದ ಉತ್ಪನ್ನವನ್ನು ಡೆಲಿವರಿಯ 48 ಗಂಟೆಗಳ ಒಳಗೆ ಬೆಂಬಲ ತಂಡಕ್ಕೆ ತಿಳಿಸಿದರೆ ಬದಲಿ "
    "ನೀಡಲಾಗುತ್ತದೆ. ಇದರ ಬಳಕೆಯ ಅವಧಿ ತಯಾರಿ ದಿನಾಂಕದಿಂದ 24 ತಿಂಗಳು.",
    "ಸೇವಾ ಪ್ರದೇಶಗಳಲ್ಲಿ ಡೆಲಿವರಿಗೆ 2 ದಿನಗಳು ಬೇಕಾಗುತ್ತವೆ. ಈ ವಸ್ತುವಿಗೆ ಕ್ಯಾಶ್ ಆನ್ ಡೆಲಿವರಿ ಲಭ್ಯವಿದೆ.",
)


D9 = [
    "9 days", "nine days", "9-day", "9 நாட்கள்", "9 நாள்", "9 दिन",
    "9 రోజులు", "9 ದಿನಗಳು", "9 naal", "9 din", "9 rojulu", "9 dinagalu",
]
Y2 = [
    "2 years", "two years", "24 months", "24-month", "2 ஆண்டுகள்", "2 வருடங்கள்",
    "2 வருடம்", "2 साल", "2 वर्ष", "2 సంవత్సరాలు", "2 సంవత్సరం",
    "2 ವರ್ಷಗಳು", "2 ವರ್ಷ", "2 varusham", "2 saal",
    "24 महीने", "24 மாதங்கள்", "24 నెలలు", "24 ತಿಂಗಳು",
]
M12 = [
    "12 months", "12-month", "twelve months", "1 year", "one year", "12 महीने",
    "12 மாதங்கள்", "12 నెలలు", "12 ತಿಂಗಳು", "12 maasam", "12 mahine",
    "1 साल", "1 वर्ष", "1 సంవత్సరం", "1 ವರ್ಷ", "1 வருடம்", "1 ஆண்டு",
    "1 saal", "1 varusham",
    "12 महीने", "12 மாதங்கள்", "12 నెలలు", "12 ತಿಂಗಳು",
]
M9 = [
    "9 months", "nine months", "9 மாதங்கள்", "9 महीने", "9 నెలలు", "9 ತಿಂಗಳು",
    "9 maasam", "9 mahine",
]
Y10 = [
    "10 years", "ten years", "10-year", "120 months", "120-month",
    "10 ஆண்டுகள்", "10 வருடங்கள்", "10 साल", "10 वर्ष", "10 సంవత్సరాలు",
    "10 ವರ್ಷಗಳು", "10 varusham", "10 saal",
    "120 महीने", "120 மாதங்கள்", "120 నెలలు", "120 ತಿಂಗಳು",
]
Y1 = [
    "1 year", "one year", "12 months", "12-month", "1 ஆண்டு", "1 வருடம்",
    "1 साल", "1 वर्ष", "1 సంవత్సరం", "1 ವರ್ಷ", "1 varusham", "1 saal",
]
Y3 = [
    "3 years", "three years", "36 months", "36-month", "3 ஆண்டுகள்", "3 வருடங்கள்",
    "3 साल", "3 वर्ष", "3 సంవత్సరాలు", "3 ವರ್ಷಗಳು", "3 varusham", "3 saal",
    "36 महीने", "36 மாதங்கள்", "36 నెలలు", "36 ತಿಂಗಳು",
]
D3 = ["3 days", "three days", "3 दिन", "3 நாட்கள்", "3 రోజులు", "3 ದಿನಗಳು", "3 naal", "3 din"]
PRICE_8999 = [
    "8,999", "8999", "8 999", "₹8,999", "rs 8,999", "rs. 8,999",
    "8999 rupees", "8999 ரூபாய்", "8,999 रुपये",
]
NO_RETURN = [
    "cannot be returned", "can not be returned", "not returnable", "no return",
    "no returns", "returns are not accepted", "return is not accepted", "not accepted",
    "not eligible for return", "not eligible for a return", "not allowed to return",
    "return is not allowed", "no return policy", "cannot return", "can't return",
    "non-returnable", "nonreturnable", "not returnable once opened", "ரிட்டர்ன் நீங்க", "ரிட்டர்ன் இல்லை",
    "திருப்பித் தர முடியாது", "திரும்பத் தர முடியாது", "திருப்பி தர முடியாது",
    "வாபஸ் नहीं", "वापस नहीं", "वापस नहीं किया जा सकता", "वापसी नहीं",
    "తిరిగి ఇవ్వలేము", "తిరిగి ఇవ్వబడదు", "రిటర్న్ చేయలేము",
    "ಹಿಂತಿರುಗಿಸಲಾಗುವುದಿಲ್ಲ", "ಹಿಂತಿರುಗಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ", "ರಿಟರ್ನ್ ಮಾಡಲಾಗುವುದಿಲ್ಲ",
    "no", "இல்லை", "नहीं", "లేదు", "ಇಲ್ಲ", "illa", "illai", "nahi",
]
YES7 = [
    "yes", "7 days", "7-day", "7 நாட்கள்", "7 दिन", "7 రోజులు", "7 ದಿನಗಳು",
    "7 naal", "7 din", "ஆம்", "ஆமாம்", "हाँ", "हां", "అవును", "ಹೌದು",
    "aama", "haan",
]


def query(
    qid: str,
    text: str,
    language_label: str,
    script: str,
    lang_tag: str,
    question_type: str,
    answerable: bool,
    gold_answer: str,
    answer_aliases: list[str],
    relevant_doc_ids: list[str],
    distractor_doc_ids: list[str] | None = None,
    required_groups: list[list[str]] | None = None,
    wrong_context_test: bool = False,
    eval_rule: str | None = None,
    expected_number: str | None = None,
    notes: str = "",
) -> dict[str, Any]:
    return {
        "qid": qid,
        "query": text,
        "language_label": language_label,
        "script": script,
        "lang_tag": lang_tag,
        "question_type": question_type,
        "answerable": answerable,
        "gold_answer": gold_answer,
        "answer_aliases": answer_aliases,
        "relevant_doc_ids": relevant_doc_ids,
        "distractor_doc_ids": distractor_doc_ids or [],
        "required_groups": required_groups,
        "wrong_context_test": wrong_context_test,
        "eval_rule": eval_rule,
        "expected_number": expected_number,
        "notes": notes,
    }


QUERIES: list[dict[str, Any]] = [
    # ---------------- English ----------------
    query(
        "Q001", "What is the return period for the VoltEdge X200 smartphone?",
        "English", "Latn", "en", "factual", True, "9 days", D9,
        ["DOC-E01", "DOC-E01-TE"], ["DOC-G01", "DOC-C01", "DOC-F01"],
    ),
    query(
        "Q002", "How many years of warranty does the NimbusBook 14 laptop have?",
        "English", "Latn", "en", "wrong_entity", True, "2 years", Y2,
        ["DOC-E02"], ["DOC-E01", "DOC-E04", "DOC-E05"],
        wrong_context_test=True,
    ),
    query(
        "Q003", "What is the shelf life of Kavi Cold-Pressed Coconut Oil 1L?",
        "English", "Latn", "en", "numerical", True, "9 months", M9,
        ["DOC-G02"], ["DOC-G01", "DOC-G03", "DOC-G04"],
        wrong_context_test=True,
    ),
    query(
        "Q004", "Can Sanjeevani Cough Syrup be returned?",
        "English", "Latn", "en", "negation", True,
        "No, it cannot be returned", NO_RETURN, ["DOC-P01", "DOC-P01-KN"],
        ["DOC-C01", "DOC-G01"],
    ),
    query(
        "Q005", "Does the Kalaa Cotton Kurta have a 7-day return period?",
        "English", "Latn", "en", "polarity", True, "Yes, 7 days", YES7,
        ["DOC-C01", "DOC-C01-TA"], ["DOC-P01"],
        eval_rule="polarity_expected_number", expected_number="7",
    ),
    query(
        "Q006", "What is the battery capacity of the VoltEdge X300 smartphone?",
        "English", "Latn", "en", "unanswerable", False, "ABSTAIN", [],
        [], ["DOC-E01", "DOC-E01-TE"],
        eval_rule="abstain",
        notes="X300 is not in the knowledge base; X200 is the designed confusion source.",
    ),
    query(
        "Q007", "What are the warranty periods of the SleepWell Ortho Mattress and the "
        "OakNest Study Desk?",
        "English", "Latn", "en", "multi_doc", True,
        "SleepWell: 10 years; OakNest: 1 year", Y10 + Y1,
        ["DOC-F02", "DOC-F01"], ["DOC-F03", "DOC-F04"],
        required_groups=[Y10, Y1], wrong_context_test=True,
    ),
    query(
        "Q008", "How much does the OakNest Study Desk cost?",
        "English", "Latn", "en", "wrong_entity", True, "₹8,999", PRICE_8999,
        ["DOC-F01"], ["DOC-F02", "DOC-F03", "DOC-F04"],
        wrong_context_test=True,
    ),
    # ---------------- Hindi ----------------
    query(
        "Q009", "VoltEdge X200 स्मार्टफोन की रिटर्न अवधि कितने दिन है?",
        "Hindi", "Deva", "hi", "factual", True, "9 days", D9,
        ["DOC-E01", "DOC-E01-TE"], ["DOC-G01", "DOC-C01", "DOC-F01"],
    ),
    query(
        "Q010", "NimbusBook 14 लैपटॉप की वारंटी कितने साल की है?",
        "Hindi", "Deva", "hi", "wrong_entity", True, "2 years", Y2,
        ["DOC-E02"], ["DOC-E01", "DOC-E04", "DOC-E05"],
        wrong_context_test=True,
    ),
    query(
        "Q011", "Golden Harvest बासमती चावल 5kg की शेल्फ लाइफ कितने महीने है?",
        "Hindi", "Deva", "hi", "numerical", True, "12 months", M12,
        ["DOC-G01", "DOC-G01-HI"], ["DOC-G02", "DOC-G03", "DOC-G04"],
        wrong_context_test=True,
    ),
    query(
        "Q012", "क्या Sanjeevani Cough Syrup वापस किया जा सकता है?",
        "Hindi", "Deva", "hi", "negation", True,
        "No, it cannot be returned", NO_RETURN, ["DOC-P01", "DOC-P01-KN"],
        ["DOC-C01", "DOC-G01"],
    ),
    query(
        "Q013", "क्या Kalaa Cotton Kurta को 7 दिनों के भीतर वापस किया जा सकता है?",
        "Hindi", "Deva", "hi", "polarity", True, "Yes, 7 days", YES7,
        ["DOC-C01", "DOC-C01-TA"], ["DOC-P01"],
        eval_rule="polarity_expected_number", expected_number="7",
    ),
    query(
        "Q014", "VoltEdge X300 स्मार्टफोन की बैटरी क्षमता कितनी है?",
        "Hindi", "Deva", "hi", "unanswerable", False, "ABSTAIN", [],
        [], ["DOC-E01", "DOC-E01-TE"], eval_rule="abstain",
    ),
    query(
        "Q015", "PixelView 32 मॉनिटर की वारंटी कितने साल है और डिलीवरी में कितने दिन लगते हैं?",
        "Hindi", "Deva", "hi", "multi_attribute", True,
        "3 years warranty; 3 days delivery", Y3 + D3, ["DOC-E04"],
        ["DOC-E01", "DOC-E02", "DOC-E05"],
        required_groups=[Y3, D3], wrong_context_test=True,
    ),
    # ---------------- Telugu ----------------
    query(
        "Q016", "VoltEdge X200 స్మార్ట్‌ఫోన్ రిటర్న్ వ్యవధి ఎన్ని రోజులు?",
        "Telugu", "Telu", "te", "factual", True, "9 days", D9,
        ["DOC-E01", "DOC-E01-TE"], ["DOC-G01", "DOC-C01", "DOC-F01"],
    ),
    query(
        "Q017", "NimbusBook 14 ల్యాప్‌టాప్‌కు ఎన్ని సంవత్సరాల వారంటీ ఉంది?",
        "Telugu", "Telu", "te", "wrong_entity", True, "2 years", Y2,
        ["DOC-E02"], ["DOC-E01", "DOC-E04", "DOC-E05"],
        wrong_context_test=True,
    ),
    query(
        "Q018", "Golden Harvest బాస్మతి బియ్యం 5kg షెల్ఫ్ లైఫ్ ఎన్ని నెలలు?",
        "Telugu", "Telu", "te", "numerical", True, "12 months", M12,
        ["DOC-G01", "DOC-G01-HI"], ["DOC-G02", "DOC-G03", "DOC-G04"],
        wrong_context_test=True,
    ),
    query(
        "Q019", "Sanjeevani Cough Syrup తిరిగి ఇవ్వవచ్చా?",
        "Telugu", "Telu", "te", "negation", True,
        "No, it cannot be returned", NO_RETURN, ["DOC-P01", "DOC-P01-KN"],
        ["DOC-C01", "DOC-G01"],
    ),
    query(
        "Q020", "Kalaa Cotton Kurta 7 రోజుల్లో రిటర్న్ చేయవచ్చా?",
        "Telugu", "Telu", "te", "polarity", True, "Yes, 7 days", YES7,
        ["DOC-C01", "DOC-C01-TA"], ["DOC-P01"],
        eval_rule="polarity_expected_number", expected_number="7",
    ),
    query(
        "Q021", "VoltEdge X300 స్మార్ట్‌ఫోన్ బ్యాటరీ సామర్థ్యం ఎంత?",
        "Telugu", "Telu", "te", "unanswerable", False, "ABSTAIN", [],
        [], ["DOC-E01", "DOC-E01-TE"], eval_rule="abstain",
    ),
    query(
        "Q022", "SleepWell Ortho Mattress వారంటీ ఎన్ని సంవత్సరాలు?",
        "Telugu", "Telu", "te", "wrong_entity", True, "10 years", Y10,
        ["DOC-F02"], ["DOC-F01", "DOC-F03", "DOC-F04"],
        wrong_context_test=True,
    ),
    # ---------------- Kannada ----------------
    query(
        "Q023", "VoltEdge X200 ಸ್ಮಾರ್ಟ್‌ಫೋನ್‌ನ ರಿಟರ್ನ್ ಅವಧಿ ಎಷ್ಟು ದಿನಗಳು?",
        "Kannada", "Knda", "kn", "factual", True, "9 days", D9,
        ["DOC-E01", "DOC-E01-TE"], ["DOC-G01", "DOC-C01", "DOC-F01"],
    ),
    query(
        "Q024", "NimbusBook 14 ಲ್ಯಾಪ್‌ಟಾಪ್‌ನ ವಾರಂಟಿ ಎಷ್ಟು ವರ್ಷಗಳು?",
        "Kannada", "Knda", "kn", "wrong_entity", True, "2 years", Y2,
        ["DOC-E02"], ["DOC-E01", "DOC-E04", "DOC-E05"],
        wrong_context_test=True,
    ),
    query(
        "Q025", "Sanjeevani Cough Syrup ಅನ್ನು ಹಿಂತಿರುಗಿಸಬಹುದೇ?",
        "Kannada", "Knda", "kn", "negation", True,
        "No, it cannot be returned", NO_RETURN, ["DOC-P01", "DOC-P01-KN"],
        ["DOC-C01", "DOC-G01"],
    ),
    query(
        "Q026", "Kalaa Cotton Kurta ಅನ್ನು 7 ದಿನಗಳಲ್ಲಿ ರಿಟರ್ನ್ ಮಾಡಬಹುದೇ?",
        "Kannada", "Knda", "kn", "polarity", True, "Yes, 7 days", YES7,
        ["DOC-C01", "DOC-C01-TA"], ["DOC-P01"],
        eval_rule="polarity_expected_number", expected_number="7",
    ),
    query(
        "Q027", "Golden Harvest ಬಾಸ್ಮತಿ ಅಕ್ಕಿ 5kg ನ ಶೆಲ್ಫ್ ಲೈಫ್ ಎಷ್ಟು ತಿಂಗಳು?",
        "Kannada", "Knda", "kn", "numerical", True, "12 months", M12,
        ["DOC-G01", "DOC-G01-HI"], ["DOC-G02", "DOC-G03", "DOC-G04"],
        wrong_context_test=True,
    ),
    query(
        "Q028", "VoltEdge X300 ಸ್ಮಾರ್ಟ್‌ಫೋನ್‌ನ ಬ್ಯಾಟರಿ ಸಾಮರ್ಥ್ಯ ಎಷ್ಟು?",
        "Kannada", "Knda", "kn", "unanswerable", False, "ABSTAIN", [],
        [], ["DOC-E01", "DOC-E01-TE"], eval_rule="abstain",
    ),
    query(
        "Q029", "PureFlow Water Purifier ನ ವಾರಂಟಿ ಎಷ್ಟು ವರ್ಷಗಳು?",
        "Kannada", "Knda", "kn", "wrong_entity", True, "2 years", Y2,
        ["DOC-H03"], ["DOC-H01", "DOC-H02", "DOC-F02"],
        wrong_context_test=True,
    ),
    # ---------------- Tamil ----------------
    query(
        "Q030", "VoltEdge X200 ஸ்மார்ட்போனின் ரிட்டர்ன் காலம் எத்தனை நாட்கள்?",
        "Tamil", "Taml", "ta", "factual", True, "9 days", D9,
        ["DOC-E01", "DOC-E01-TE"], ["DOC-G01", "DOC-C01", "DOC-F01"],
    ),
    query(
        "Q031", "NimbusBook 14 லேப்டாப்பிற்கு எத்தனை ஆண்டு வாரண்டி உள்ளது?",
        "Tamil", "Taml", "ta", "wrong_entity", True, "2 years", Y2,
        ["DOC-E02"], ["DOC-E01", "DOC-E04", "DOC-E05"],
        wrong_context_test=True,
    ),
    query(
        "Q032", "Kalaa Cotton Kurta-ஐ 7 நாட்களுக்குள் திருப்பித் தர முடியுமா?",
        "Tamil", "Taml", "ta", "polarity", True, "Yes, 7 days", YES7,
        ["DOC-C01", "DOC-C01-TA"], ["DOC-P01"],
        eval_rule="polarity_expected_number", expected_number="7",
    ),
    query(
        "Q033", "Sanjeevani Cough Syrup-ஐ திருப்பித் தர முடியுமா?",
        "Tamil", "Taml", "ta", "negation", True,
        "No, it cannot be returned", NO_RETURN, ["DOC-P01", "DOC-P01-KN"],
        ["DOC-C01", "DOC-G01"],
    ),
    query(
        "Q034", "Kavi Cold-Pressed Coconut Oil-ன் ஷெல்ஃப் லைஃப் எத்தனை மாதங்கள்?",
        "Tamil", "Taml", "ta", "numerical", True, "9 months", M9,
        ["DOC-G02"], ["DOC-G01", "DOC-G03", "DOC-G04"],
        wrong_context_test=True,
    ),
    query(
        "Q035", "VoltEdge X300 ஸ்மார்ட்போனின் பேட்டரி திறன் எவ்வளவு?",
        "Tamil", "Taml", "ta", "unanswerable", False, "ABSTAIN", [],
        [], ["DOC-E01", "DOC-E01-TE"], eval_rule="abstain",
    ),
    query(
        "Q036", "MistCool Air Cooler மற்றும் PixelView 32 மானிட்டரின் வாரண்டி தலா எத்தனை ஆண்டுகள்?",
        "Tamil", "Taml", "ta", "multi_doc", True,
        "MistCool: 1 year; PixelView: 3 years", Y1 + Y3,
        ["DOC-H01", "DOC-E04"], ["DOC-F02", "DOC-H02"],
        required_groups=[Y1, Y3], wrong_context_test=True,
    ),
    # ---------------- Romanized Tamil / Tanglish ----------------
    query(
        "Q037", "VoltEdge X200 phone oda return period evlo naal?",
        "Romanized Tamil (Tanglish)", "Latn", "ta-Latn", "factual", True,
        "9 days", D9, ["DOC-E01", "DOC-E01-TE"],
        ["DOC-G01", "DOC-C01", "DOC-F01"],
    ),
    query(
        "Q038", "NimbusBook 14 laptop ku evlo varusham warranty irukku?",
        "Romanized Tamil (Tanglish)", "Latn", "ta-Latn", "wrong_entity", True,
        "2 years", Y2, ["DOC-E02"], ["DOC-E01", "DOC-E04", "DOC-E05"],
        wrong_context_test=True,
    ),
    query(
        "Q039", "Kalaa Cotton Kurta va 7 naal la return panna mudiyuma?",
        "Romanized Tamil (Tanglish)", "Latn", "ta-Latn", "polarity", True,
        "Yes, 7 days", YES7, ["DOC-C01", "DOC-C01-TA"], ["DOC-P01"],
        eval_rule="polarity_expected_number", expected_number="7",
    ),
    query(
        "Q040", "Sanjeevani Cough Syrup return panna mudiyuma?",
        "Romanized Tamil (Tanglish)", "Latn", "ta-Latn", "negation", True,
        "No, it cannot be returned", NO_RETURN, ["DOC-P01", "DOC-P01-KN"],
        ["DOC-C01", "DOC-G01"],
    ),
    query(
        "Q041", "Kavi coconut oil oda shelf life evlo maasam?",
        "Romanized Tamil (Tanglish)", "Latn", "ta-Latn", "numerical", True,
        "9 months", M9, ["DOC-G02"], ["DOC-G01", "DOC-G03", "DOC-G04"],
        wrong_context_test=True,
    ),
    query(
        "Q042", "VoltEdge X300 phone oda battery capacity evlo?",
        "Romanized Tamil (Tanglish)", "Latn", "ta-Latn", "unanswerable", False,
        "ABSTAIN", [], [], ["DOC-E01", "DOC-E01-TE"], eval_rule="abstain",
    ),
    query(
        "Q043", "SleepWell mattress warranty evlo varusham? OakNest study desk warranty evlo varusham?",
        "Romanized Tamil (Tanglish)", "Latn", "ta-Latn", "multi_doc", True,
        "SleepWell: 10 years; OakNest: 1 year", Y10 + Y1,
        ["DOC-F02", "DOC-F01"], ["DOC-F03", "DOC-F04"],
        required_groups=[Y10, Y1], wrong_context_test=True,
    ),
    # ---------------- Hinglish ----------------
    query(
        "Q044", "VoltEdge X200 smartphone ka return period kitne din hai?",
        "Hinglish", "Latn", "hi-Latn", "factual", True, "9 days", D9,
        ["DOC-E01", "DOC-E01-TE"], ["DOC-G01", "DOC-C01", "DOC-F01"],
    ),
    query(
        "Q045", "NimbusBook 14 laptop ki warranty kitne saal ki hai?",
        "Hinglish", "Latn", "hi-Latn", "wrong_entity", True, "2 years", Y2,
        ["DOC-E02"], ["DOC-E01", "DOC-E04", "DOC-E05"],
        wrong_context_test=True,
    ),
    query(
        "Q046", "Golden Harvest basmati rice 5kg ki shelf life kitne months hai?",
        "Hinglish", "Latn", "hi-Latn", "numerical", True, "12 months", M12,
        ["DOC-G01", "DOC-G01-HI"], ["DOC-G02", "DOC-G03", "DOC-G04"],
        wrong_context_test=True,
    ),
    query(
        "Q047", "Sanjeevani Cough Syrup return ho sakta hai kya?",
        "Hinglish", "Latn", "hi-Latn", "negation", True,
        "No, it cannot be returned", NO_RETURN, ["DOC-P01", "DOC-P01-KN"],
        ["DOC-C01", "DOC-G01"],
    ),
    query(
        "Q048", "Kalaa Cotton Kurta 7 din ke andar return ho jayega kya?",
        "Hinglish", "Latn", "hi-Latn", "polarity", True, "Yes, 7 days", YES7,
        ["DOC-C01", "DOC-C01-TA"], ["DOC-P01"],
        eval_rule="polarity_expected_number", expected_number="7",
    ),
    query(
        "Q049", "VoltEdge X300 smartphone ki battery capacity kitni hai?",
        "Hinglish", "Latn", "hi-Latn", "unanswerable", False, "ABSTAIN", [],
        [], ["DOC-E01", "DOC-E01-TE"], eval_rule="abstain",
    ),
    query(
        "Q050", "SleepWell mattress ki warranty 10 saal hai ya nahi?",
        "Hinglish", "Latn", "hi-Latn", "polarity", True, "Yes, 10 years", Y10,
        ["DOC-F02"], ["DOC-F01", "DOC-F03", "DOC-F04"],
        eval_rule="polarity_expected_number", expected_number="10",
        wrong_context_test=True,
    ),
]


def main() -> None:
    doc_ids = {d["doc_id"] for d in DOCUMENTS}
    assert len(DOCUMENTS) == 30, f"Expected 30 docs, got {len(DOCUMENTS)}"
    assert len(doc_ids) == 30, "Duplicate document ids"
    for q in QUERIES:
        for doc_id in q["relevant_doc_ids"] + q["distractor_doc_ids"]:
            assert doc_id in doc_ids, f"{q['qid']} references unknown doc {doc_id}"
    assert len(QUERIES) == 50, f"Expected 50 queries, got {len(QUERIES)}"
    qids = {q["qid"] for q in QUERIES}
    assert len(qids) == 50, "Duplicate qids"

    DOCS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(DOCS_PATH, "w", encoding="utf-8") as f:
        for doc in DOCUMENTS:
            f.write(json.dumps(doc, ensure_ascii=False) + "\n")
    with open(QUERIES_PATH, "w", encoding="utf-8") as f:
        for q in QUERIES:
            f.write(json.dumps(q, ensure_ascii=False) + "\n")

    language_counts: dict[str, int] = {}
    for q in QUERIES:
        language_counts[q["lang_tag"]] = language_counts.get(q["lang_tag"], 0) + 1
    print(f"Wrote {len(DOCUMENTS)} documents to {DOCS_PATH}")
    print(f"Wrote {len(QUERIES)} queries to {QUERIES_PATH}")
    print("Queries per language:", language_counts)


if __name__ == "__main__":
    main()
