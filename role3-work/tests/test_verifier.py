"""Smoke tests for the deterministic Part B verifier."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from diagnose_fix.verifier import build_verifier  # noqa: E402
from rag.config import DOCUMENTS_PATH  # noqa: E402
from rag.utils import read_jsonl  # noqa: E402

DOCS = read_jsonl(DOCUMENTS_PATH)


def verifier(kind: str = "context_aware"):
    return build_verifier(kind, DOCS)


def run(
    question: str,
    answer: str,
    citations: list[str],
    context: list[str],
    kind: str = "context_aware",
    parse_ok: bool = True,
):
    return verifier(kind).verify(
        question=question,
        answer=answer,
        citations=citations,
        context_doc_ids=context,
        parse_ok=parse_ok,
        raw_response=None if parse_ok else "present",
    )


def test_correct_numeric_answer_is_accepted():
    out = run(
        "What is the return period for the VoltEdge X200 smartphone?",
        "9 days",
        ["DOC-E01"],
        ["DOC-E01", "DOC-E04"],
    )
    assert out["action"] == "accept"
    assert out["support"]["status"] == "supported"


def test_year_month_confusion_is_flagged():
    out = run(
        "NimbusBook 14 ల్యాప్‌టాప్‌కు ఎన్ని సంవత్సరాల వారంటీ ఉంది?",
        "24 సంవత్సరాల",
        ["DOC-E02"],
        ["DOC-E02", "DOC-H01"],
    )
    assert out["action"] == "flag_support"
    assert out["support"]["status"] == "contradictory"


def test_mixed_script_month_answer_is_flagged():
    out = run(
        "VoltEdge X200 ஸ்மார்ட்போனின் ரிட்டர்ன் காலம் எத்தனை நாட்கள்?",
        "9 నెలల்",
        ["DOC-E01"],
        ["DOC-E01"],
    )
    assert out["action"] == "flag_support"
    assert out["support"]["status"] == "contradictory"


def test_yes_without_quantity_is_flagged():
    out = run(
        "NimbusBook 14 laptop ku evlo varusham warranty irukku?",
        "Yes",
        ["DOC-E02"],
        ["DOC-E02"],
    )
    assert out["action"] == "flag_support"
    assert out["support"]["status"] == "insufficient"


def test_parse_failure_with_recovered_text_is_accepted_with_warning():
    out = run(
        "क्या Kalaa Cotton Kurta को 7 दिनों के भीतर वापस किया जा सकता है?",
        "हाँ, Kalaa Cotton Kurta को 7 दिनों के भीतर वापस किया जा सकता है।",
        ["DOC-C01"],
        ["DOC-C01"],
        parse_ok=False,
    )
    assert out["action"] == "accept"
    assert out["format_warning"] is True


def test_missing_variant_is_flagged_by_scope_but_not_support():
    question = "What is the battery capacity of the VoltEdge X300 smartphone?"
    answer = "The VoltEdge X300 has a 5,000 mAh battery."
    support_only = run(question, answer, ["DOC-E01"], ["DOC-E01"], kind="support_only")
    context_aware = run(question, answer, ["DOC-E01"], ["DOC-E01"])
    assert support_only["action"] == "accept"
    assert context_aware["action"] == "flag_scope"
    assert context_aware["scope"]["status"] == "wrong_entity"


def test_unanswerable_abstention_is_accepted():
    out = run(
        "What is the battery capacity of the VoltEdge X300 smartphone?",
        "I don't have enough information in the provided documents.",
        [],
        ["DOC-E01", "DOC-E03"],
    )
    assert out["action"] == "accept"
    assert out["support"]["status"] == "abstained"


def test_tanglish_polarity_question_is_supported():
    out = run(
        "Sanjeevani Cough Syrup return ho sakta hai kya?",
        "No, Sanjeevani Cough Syrup return nahi ho sakta hai.",
        ["DOC-P01"],
        ["DOC-P01"],
    )
    assert out["action"] == "accept"
    assert out["support"]["status"] == "supported"


def test_multi_entity_model_tokens_are_entity_scoped():
    out = run(
        "What are the warranty periods of VoltEdge X200 Smartphone and NimbusBook 14 Laptop?",
        "VoltEdge X200 Smartphone: 12 months; NimbusBook 14 Laptop: 24 months.",
        ["DOC-E01", "DOC-E02"],
        ["DOC-E01", "DOC-E02"],
    )
    assert out["action"] == "accept"
    assert out["scope"]["status"] == "relevant"
    assert all(not e["variant_conflict"] for e in out["intent"]["entities"])


def test_multi_entity_alphanumeric_tokens_are_entity_scoped():
    out = run(
        "What are the warranty periods of PixelView 32 Monitor and ClickCraft K87 Mechanical Keyboard?",
        "PixelView 32 Monitor: 36 months; ClickCraft K87 Mechanical Keyboard: 12 months.",
        ["DOC-E04", "DOC-E05"],
        ["DOC-E04", "DOC-E05"],
    )
    assert out["action"] == "accept"
    assert out["scope"]["status"] == "relevant"
    assert all(not e["variant_conflict"] for e in out["intent"]["entities"])


def test_multi_entity_unit_tokens_are_entity_scoped():
    out = run(
        "What are the warranty periods of MistCool Air Cooler 45L and PureFlow Water Purifier 8L?",
        "MistCool Air Cooler 45L: 12 months; PureFlow Water Purifier 8L: 24 months.",
        ["DOC-H01", "DOC-H03"],
        ["DOC-H01", "DOC-H03"],
    )
    assert out["action"] == "accept"
    assert out["scope"]["status"] == "relevant"
    assert all(not e["variant_conflict"] for e in out["intent"]["entities"])


def test_multi_entity_absent_variant_stays_on_own_entity():
    out = run(
        "What are the warranty periods of VoltEdge X300 Smartphone and NimbusBook 14 Laptop?",
        "I don't have enough information in the provided documents.",
        [],
        ["DOC-E01", "DOC-E02"],
    )
    entities = {e["label"]: e for e in out["intent"]["entities"]}
    assert out["action"] == "accept"
    assert out["scope"]["status"] == "absent_target"
    assert entities["VoltEdge X200 Smartphone"]["variant_conflict"] is True
    assert entities["VoltEdge X200 Smartphone"]["requested_tokens"] == ["x300"]
    assert entities["NimbusBook 14 Laptop"]["variant_conflict"] is False
    assert entities["NimbusBook 14 Laptop"]["requested_tokens"] == []
