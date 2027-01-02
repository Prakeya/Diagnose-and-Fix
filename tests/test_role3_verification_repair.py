"""Role 3 verification/repair tests: multilingual repair, conflicts and arms."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from diagnose_fix.claims import (  # noqa: E402
    detect_abstention,
    detect_polarity,
    extract_numeric_claims,
)
from diagnose_fix.language import (  # noqa: E402
    ENGLISH,
    HINDI,
    HINGLISH,
    KANNADA,
    TAMIL,
    TANGLISH,
    TELUGU,
    answer_matches_language,
    classify_answer_language,
    detect_language,
)
from diagnose_fix.repair import ExtractiveRepair  # noqa: E402
from diagnose_fix.verifier import (  # noqa: E402
    VERIFIER_VERSION,
    build_verifier,
)
from diagnose_fix.verifier_v2 import (  # noqa: E402
    EntityClaimVerifier,
    build_verifier_v2,
)
from live_pipeline import LivePipeline  # noqa: E402
from rag.config import DOCUMENTS_PATH  # noqa: E402
from rag.pipeline import RAGPipeline  # noqa: E402
from rag.prompting import ABSTAIN_PHRASE, SYSTEM_PROMPT, build_messages  # noqa: E402
from rag.utils import read_jsonl  # noqa: E402

DOCS = read_jsonl(DOCUMENTS_PATH)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What is the return period for VoltEdge X200 Smartphone?", ENGLISH),
        ("VoltEdge X300 Smartphone का रिटर्न पीरियड कितने दिन है?", HINDI),
        ("PixelView 32 Monitor కు ఎన్ని సంవత్సరాల వారంటీ ఉంది?", TELUGU),
        ("ClickCraft K87 Mechanical Keyboard ಗೆ ಎಷ್ಟು ವರ್ಷಗಳ ವಾರಂಟಿ ಇದೆ?", KANNADA),
        ("MistCool Air Cooler 45L-க்கு எத்தனை ஆண்டுகள் வாரண்டி உள்ளது?", TAMIL),
        ("StrideMax Running Shoes return panna mudiyuma?", TANGLISH),
        ("NimbusBook 14 Laptop return ho sakta hai kya?", HINGLISH),
    ],
)
def test_language_detection(question, expected):
    assert detect_language(question) == expected


def test_language_hint_overrides_detection():
    assert detect_language("What is the warranty?", "Tamil") == TAMIL
    assert detect_language("what", "unknown-label") == ENGLISH


@pytest.mark.parametrize(
    (
        "question",
        "answer",
        "citation",
        "attribute",
        "expected_family",
        "expected_value",
        "expected_fragment",
    ),
    [
        (
            "VoltEdge X200 Smartphone का रिटर्न पीरियड कितने दिन है?",
            ABSTAIN_PHRASE,
            "DOC-E01",
            "return",
            "time_days",
            9,
            "9 दिन",
        ),
        (
            "PixelView 32 Monitor కు ఎన్ని సంవత్సరాల వారంటీ ఉంది?",
            ABSTAIN_PHRASE,
            "DOC-E04",
            "warranty",
            "time_months",
            36,
            "36 నెలలు",
        ),
        (
            "ClickCraft K87 Mechanical Keyboard ಗೆ ಎಷ್ಟು ವರ್ಷಗಳ ವಾರಂಟಿ ಇದೆ?",
            ABSTAIN_PHRASE,
            "DOC-E05",
            "warranty",
            "time_months",
            12,
            "12 ತಿಂಗಳು",
        ),
        (
            "MistCool Air Cooler 45L-க்கு எத்தனை ஆண்டுகள் வாரண்டி உள்ளது?",
            ABSTAIN_PHRASE,
            "DOC-H01",
            "warranty",
            "time_months",
            12,
            "12 மாதங்கள்",
        ),
        (
            "OakNest Study Desk warranty evlo maasam?",
            ABSTAIN_PHRASE,
            "DOC-F01",
            "warranty",
            "time_months",
            12,
            "12 maasam",
        ),
        (
            "OakNest Study Desk ki warranty kitne mahine hai?",
            ABSTAIN_PHRASE,
            "DOC-F01",
            "warranty",
            "time_months",
            12,
            "12 mahine",
        ),
    ],
)
def test_extractive_repair_is_localized_and_evaluable(
    question,
    answer,
    citation,
    attribute,
    expected_family,
    expected_value,
    expected_fragment,
):
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    out = verifier.verify(
        question=question,
        answer=answer,
        citations=[citation],
        context_doc_ids=[citation],
    )
    assert out["flagged"] is True
    assert out["support"]["status"] == "unnecessary_abstention"

    repaired, changed, reason = repair.repair(
        question, answer, [citation], [citation], out
    )
    assert changed is True
    assert reason == "extractive_repair"
    assert expected_fragment in repaired
    claims = extract_numeric_claims(repaired, [attribute])
    assert any(
        claim["family"] == expected_family
        and abs(float(claim["base_value"]) - expected_value) < 1e-9
        for claim in claims
    )


@pytest.mark.parametrize(
    ("question", "citation", "expected_polarity", "expected_text"),
    [
        (
            "StrideMax Running Shoes return panna mudiyuma?",
            "DOC-S01",
            "yes",
            "Aama.",
        ),
        (
            "DentoCare Mouthwash 500ml return ho sakta hai kya?",
            "DOC-P03",
            "no",
            "Nahi.",
        ),
        (
            "Sanjeevani Cough Syrup 100ml-ஐ திருப்பித் தர முடியுமா?",
            "DOC-P01",
            "no",
            "இல்லை.",
        ),
    ],
)
def test_polarity_repair_is_localized(
    question, citation, expected_polarity, expected_text
):
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    out = verifier.verify(
        question=question,
        answer=ABSTAIN_PHRASE,
        citations=[citation],
        context_doc_ids=[citation],
    )
    assert out["flagged"] is True
    repaired, changed, reason = repair.repair(
        question, ABSTAIN_PHRASE, [citation], [citation], out
    )
    assert (changed, reason) == (True, "polarity_repair")
    assert repaired == expected_text
    assert detect_polarity(repaired) == expected_polarity


def test_conflicting_evidence_forces_safe_abstention():
    conflicting_docs = [
        {
            "doc_id": "DOC-T1",
            "title": "Test Widget X1",
            "text": "Test Widget X1 has a 5 day return period.",
            "category": "Electronics",
            "metadata": {"brand": "Test", "return_days": 5},
        },
        {
            "doc_id": "DOC-T1-TR",
            "title": "Test Widget X1",
            "translation_of": "DOC-T1",
            "text": "Test Widget X1 has a 7 day return period.",
            "category": "Electronics",
            "metadata": {"brand": "Test", "return_days": 7},
        },
    ]
    verifier = build_verifier("context_aware", conflicting_docs)
    repair = ExtractiveRepair(verifier)
    question = "What is the return period of Test Widget X1?"
    out = verifier.verify(
        question=question,
        answer="5 days",
        citations=["DOC-T1", "DOC-T1-TR"],
        context_doc_ids=["DOC-T1", "DOC-T1-TR"],
    )
    assert out["support"]["status"] == "conflicting"
    assert out["action"] == "flag_support"

    repaired, changed, reason = repair.repair(
        question,
        "5 days",
        ["DOC-T1", "DOC-T1-TR"],
        ["DOC-T1", "DOC-T1-TR"],
        out,
    )
    assert (changed, reason) == (True, "conflicting_evidence")
    assert detect_abstention(repaired) is True


def test_multi_entity_ambiguous_claims_require_review_and_safe_abstention():
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    question = (
        "PixelView 32 Monitor మరియు ClickCraft K87 Mechanical Keyboard "
        "వారంటీ కాలాలు ఎంత?"
    )
    answer = "36 months and 12 months"
    out = verifier.verify(
        question=question,
        answer=answer,
        citations=["DOC-E04", "DOC-E05"],
        context_doc_ids=["DOC-E04", "DOC-E05"],
    )
    assert out["action"] == "review"
    assert out["flagged"] is True

    repaired, changed, reason = repair.repair(
        question,
        answer,
        ["DOC-E04", "DOC-E05"],
        ["DOC-E04", "DOC-E05"],
        out,
    )
    assert (changed, reason) == (True, "ambiguous_question")
    assert detect_abstention(repaired) is True


def test_review_path_abstains_and_never_accepts_unsafe_answers():
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    question = "What is the warranty of VoltEdge X200 Smartphone?"

    already_abstaining = {
        "flagged": True,
        "action": "review",
        "parse_ok": True,
        "support": {"status": "ambiguous"},
        "intent": {"entities": [], "attributes": ["warranty"]},
        "scope": {"status": "unverified"},
    }
    assert repair.repair(
        question, ABSTAIN_PHRASE, [], [], already_abstaining
    ) == (ABSTAIN_PHRASE, False, "review_not_repaired")

    malformed_empty = {
        "flagged": True,
        "action": "review",
        "parse_ok": False,
        "answered_after_recovery": False,
        "support": {"status": "insufficient"},
        "intent": {"entities": [], "attributes": ["warranty"]},
        "scope": {"status": "unverified"},
    }
    repaired, changed, reason = repair.repair(
        question, "", [], [], malformed_empty
    )
    assert reason == "malformed_verifier_output"
    assert changed is True
    assert detect_abstention(repaired) is True

    ambiguous_answer = {
        "flagged": True,
        "action": "review",
        "parse_ok": True,
        "support": {"status": "ambiguous"},
        "intent": {"entities": [], "attributes": ["warranty"]},
        "scope": {"status": "relevant"},
    }
    repaired, changed, reason = repair.repair(
        question, "maybe 12 months", [], [], ambiguous_answer
    )
    assert reason == "ambiguous_question"
    assert changed is True
    assert detect_abstention(repaired) is True

    reviewed_answer = {
        "flagged": True,
        "action": "review",
        "parse_ok": True,
        "support": {"status": "uncertain"},
        "intent": {"entities": [], "attributes": []},
        "scope": {"status": "unverified"},
    }
    repaired, changed, reason = repair.repair(
        question, "maybe 12 months", [], [], reviewed_answer
    )
    assert reason == "review_abstained"
    assert changed is True
    assert detect_abstention(repaired) is True


def test_verifier_v2_compatibility_wrapper():
    verifier = build_verifier_v2(DOCS)
    assert isinstance(verifier, EntityClaimVerifier)
    out = verifier.verify(
        question=(
            "What are the warranty periods of VoltEdge X200 Smartphone "
            "and NimbusBook 14 Laptop?"
        ),
        answer=(
            "VoltEdge X200 Smartphone: 12 months; "
            "NimbusBook 14 Laptop: 24 months."
        ),
        citations=["DOC-E01", "DOC-E02"],
        context_doc_ids=["DOC-E01", "DOC-E02"],
    )
    assert out["verifier_version"] == VERIFIER_VERSION
    assert out["verifier_type"] == "entity_claim"
    assert out["action"] == "accept"


class _FakeRAG:
    def __init__(self, record=None, error=None):
        self.record = record
        self.error = error
        self.parent_text_by_doc = {}
        self.calls = []

    def answer(self, question, **kwargs):
        self.calls.append((question, kwargs))
        if self.error is not None:
            raise self.error
        return self.record


def _fake_record(
    question,
    answer,
    citations,
    context_ids,
    *,
    parse_ok=True,
    abstain=False,
):
    return {
        "qid": None,
        "generation": {
            "answer": answer,
            "abstain": abstain,
            "valid_citations": citations,
            "parse_ok": parse_ok,
            "raw_response": "{}" if parse_ok else "{not-json",
        },
        "retrieval": {
            "doc_hits": [{"doc_id": doc_id} for doc_id in context_ids],
            "context_doc_ids": context_ids,
        },
        "timings": {"total_ms": 100},
    }


def test_live_pipeline_arms_and_stage_callbacks_with_fake_rag():
    question = "MistCool Air Cooler 45L-க்கு எத்தனை ஆண்டுகள் வாரண்டி உள்ளது?"
    record = _fake_record(
        question,
        "24 மாதங்கள்",
        ["DOC-H01"],
        ["DOC-H01"],
    )
    rag = _FakeRAG(record)
    pipeline = LivePipeline(rag)

    stages = []
    arm_d = pipeline.run_pipeline(
        question,
        language="Tamil",
        arm="D",
        on_stage=stages.append,
    )
    assert stages == ["retrieving_generating", "verifying", "repairing", "complete"]
    assert rag.calls == [(question, {"language_label": "Tamil"})]
    assert arm_d["status"] == "ok"
    assert arm_d["answer"] == "24 மாதங்கள்"
    assert arm_d["repaired_answer"] == "12 மாதங்கள்."
    assert arm_d["abstained"] is False
    assert arm_d["repair_changed"] is True
    assert arm_d["repair_reason"] == "extractive_repair"
    assert arm_d["verifier_action"] == "flag"
    assert arm_d["verifier_details"]["verifier_version"] == VERIFIER_VERSION

    arm_a = pipeline.run_pipeline(question, language="Tamil", arm="A")
    assert arm_a["repaired_answer"] == "24 மாதங்கள்"
    assert arm_a["verifier_action"] == "not_checked"

    arm_b = pipeline.run_pipeline(question, language="Tamil", arm="B")
    arm_c = pipeline.run_pipeline(question, language="Tamil", arm="C")
    assert arm_b["repaired_answer"] == ABSTAIN_PHRASE
    assert arm_c["repaired_answer"] == ABSTAIN_PHRASE
    assert arm_b["abstained"] is True
    assert arm_c["abstained"] is True


def test_live_pipeline_repairs_unnecessary_abstention_in_tanglish():
    question = "StrideMax Running Shoes return panna mudiyuma?"
    record = _fake_record(
        question,
        ABSTAIN_PHRASE,
        ["DOC-S01"],
        ["DOC-S01"],
        abstain=True,
    )
    pipeline = LivePipeline(_FakeRAG(record))
    out = pipeline.run_pipeline(question, language=None, arm="D")
    assert out["status"] == "ok"
    assert out["answer"] == ABSTAIN_PHRASE
    assert out["repaired_answer"] == "Aama."
    assert out["abstained"] is False
    assert out["repair_reason"] == "polarity_repair"


def test_live_pipeline_validation_and_error_contract():
    pipeline = LivePipeline(_FakeRAG(_fake_record("q", "9 days", ["DOC-E01"], ["DOC-E01"])))

    with pytest.raises(ValueError):
        pipeline.run_pipeline("   ")
    with pytest.raises(ValueError):
        pipeline.run_pipeline("What is the warranty?", arm="Z")
    with pytest.raises(NotImplementedError):
        pipeline.run_pipeline("What is the warranty?", arm="D", fixes=["custom"])

    failing = LivePipeline(_FakeRAG(error=RuntimeError("model offline")))
    out = failing.run_pipeline("What is the warranty?", arm="D")
    assert out["status"] == "error"
    assert out["verifier_action"] == "error"
    assert out["repair_reason"] == "pipeline_error"
    assert out["repaired_answer"] == ""
    assert out["abstained"] is False
    assert "model offline" in out["verifier_reason"]


def test_unrecoverable_malformed_answer_is_reviewed_and_repaired_safely():
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    question = "What is the warranty of VoltEdge X200 Smartphone?"
    out = verifier.verify(
        question=question,
        answer="",
        citations=[],
        context_doc_ids=["DOC-E01"],
        parse_ok=False,
        raw_response="{invalid json",
    )
    assert out["action"] == "review"
    assert out["format_warning"] is True
    assert out["flagged"] is True
    repaired, changed, reason = repair.repair(
        question, "", [], ["DOC-E01"], out
    )
    assert (changed, reason) == (True, "malformed_verifier_output")
    assert detect_abstention(repaired) is True


def test_extra_unsupported_claim_is_flagged_and_repair_uses_requested_attribute():
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    question = "What is the warranty of NimbusBook 14 Laptop?"
    answer = "24 months warranty and 99 days return."
    out = verifier.verify(
        question=question,
        answer=answer,
        citations=["DOC-E02"],
        context_doc_ids=["DOC-E02"],
    )
    assert out["action"] == "flag_support"
    assert out["support"]["status"] == "contradictory"
    repaired, changed, reason = repair.repair(
        question, answer, ["DOC-E02"], ["DOC-E02"], out
    )
    assert (changed, reason) == (True, "extractive_repair")
    assert repaired == "24 months."


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("12 saal", HINGLISH),
        ("12 mahine", HINGLISH),
        ("12 din", HINGLISH),
        ("12 maasam", TANGLISH),
        ("12 naal", TANGLISH),
    ],
)
def test_romanized_language_markers_cover_units_and_polarity(question, expected):
    assert detect_language(question) == expected


def test_answer_language_classification_and_matching():
    assert classify_answer_language("12 மாதங்கள்", TAMIL) == ("matched", TAMIL)
    assert classify_answer_language("12 months", TAMIL) == ("mismatch", ENGLISH)
    assert classify_answer_language("5000 mAh", TAMIL) == ("neutral", ENGLISH)
    assert classify_answer_language("Yes", TAMIL) == ("mismatch", ENGLISH)
    assert classify_answer_language("12 maasam", TANGLISH)[0] == "matched"
    assert classify_answer_language("12 mahine", HINGLISH)[0] == "matched"
    assert classify_answer_language("12 months", ENGLISH)[0] == "matched"
    assert classify_answer_language("", TAMIL)[0] == "not_checked"
    assert answer_matches_language("₹18,999", HINDI) is True
    assert answer_matches_language("12 months", HINDI) is False


def test_build_messages_language_directive_is_additive():
    baseline_system, _baseline_user = build_messages("What is the warranty?", [])
    assert baseline_system == SYSTEM_PROMPT
    unknown_system, _ = build_messages(
        "What is the warranty?", [], language_label="not-a-language"
    )
    assert unknown_system == SYSTEM_PROMPT
    tamil_system, _ = build_messages(
        "What is the warranty?", [], language_label="Tamil"
    )
    assert tamil_system != SYSTEM_PROMPT
    assert "Tamil in Tamil script" in tamil_system
    assert 'Write the "answer"' in tamil_system
    hinglish_system, _ = build_messages(
        "What is the warranty?", [], language_label="Hinglish"
    )
    assert "Hinglish (Hindi written in Roman letters)" in hinglish_system


def test_rag_pipeline_propagates_language_label_into_prompt():
    class _FakeLLM:
        def __init__(self):
            self.calls = []

        def generate(self, system, user):
            self.calls.append((system, user))
            raw = (
                '{"answer": "12 months", "abstain": false, '
                '"citations": ["DOC-E01"], "reason": "stated"}'
            )
            return raw, {
                "generation_ms": 1.0,
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "generation_tokens_per_second": 5.0,
                "finish_reason": "stop",
            }

        def info(self):
            return {"provider": "fake"}

    class _FakeEmbedder:
        def info(self):
            return {"provider": "fake"}

    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.known_doc_ids = {"DOC-E01"}
    pipeline.retrieval_cfg = type(
        "RetrievalCfg",
        (),
        {"retrieve_chunk_k": 4, "top_docs": 3, "context_docs": 3},
    )()
    pipeline.llm = _FakeLLM()
    pipeline.embedder = _FakeEmbedder()
    pipeline.parent_text_by_doc = {
        "DOC-E01": "DOC-E01 VoltEdge X200 Smartphone has a 12 month warranty."
    }
    pipeline.retrieve = lambda query: {
        "chunk_hits": [
            {"doc_id": "DOC-E01", "score": 0.9, "text": "12 month warranty"}
        ],
        "doc_hits": [
            {"doc_id": "DOC-E01", "score": 0.9, "text": "12 month warranty"}
        ],
        "context_docs": [
            {
                "doc_id": "DOC-E01",
                "score": 0.9,
                "text": "DOC-E01 VoltEdge X200 Smartphone has a 12 month warranty.",
                "retrieved_chunk_text": "12 month warranty",
            }
        ],
        "context_expansion": "test",
        "timings": {"query_embedding_ms": 1.0, "faiss_search_ms": 1.0},
    }

    tamil_record = pipeline.answer(
        "VoltEdge X200 Smartphone warranty?", language_label="Tamil"
    )
    assert "Tamil in Tamil script" in tamil_record["prompt"]["system"]
    assert tamil_record["language_label"] == "Tamil"
    assert tamil_record["generation"]["answer"] == "12 months"

    plain_record = pipeline.answer(
        "VoltEdge X200 Smartphone warranty?", language_label=None
    )
    assert plain_record["prompt"]["system"] == SYSTEM_PROMPT


def test_language_mismatch_is_flagged_only_by_context_aware_verifier():
    question = "MistCool Air Cooler 45L-க்கு எத்தனை ஆண்டுகள் வாரண்டி உள்ளது?"
    verifier = build_verifier("context_aware", DOCS)
    out = verifier.verify(
        question=question,
        answer="12 months",
        citations=["DOC-H01"],
        context_doc_ids=["DOC-H01"],
    )
    assert out["support"]["status"] == "supported"
    assert out["scope"]["status"] == "relevant"
    assert out["language_check"]["status"] == "mismatch"
    assert out["action"] == "flag_language"
    assert out["language"] == TAMIL

    support_only = build_verifier("support_only", DOCS)
    baseline = support_only.verify(
        question=question,
        answer="12 months",
        citations=["DOC-H01"],
        context_doc_ids=["DOC-H01"],
    )
    assert baseline["language_check"]["status"] == "not_checked"
    assert baseline["action"] == "accept"


def test_live_pipeline_resolves_language_and_repairs_language_mismatch():
    question = "MistCool Air Cooler 45L-க்கு எத்தனை ஆண்டுகள் வாரண்டி உள்ளது?"
    record = _fake_record(question, "12 months", ["DOC-H01"], ["DOC-H01"])
    rag = _FakeRAG(record)
    pipeline = LivePipeline(rag)

    arm_d = pipeline.run_pipeline(question, language=None, arm="D")
    assert rag.calls[-1] == (question, {"language_label": TAMIL})
    assert arm_d["language"] is None
    assert arm_d["status"] == "ok"
    assert arm_d["answer"] == "12 months"
    assert arm_d["repaired_answer"] == "12 மாதங்கள்."
    assert arm_d["abstained"] is False
    assert arm_d["verifier_action"] == "flag"
    assert arm_d["repair_reason"] == "extractive_repair"
    assert arm_d["verifier_details"]["action"] == "flag_language"
    assert arm_d["verifier_details"]["language_check"]["status"] == "mismatch"

    arm_c = pipeline.run_pipeline(question, language=None, arm="C")
    assert arm_c["repaired_answer"] == ABSTAIN_PHRASE
    assert arm_c["abstained"] is True

    arm_a = pipeline.run_pipeline(question, language=None, arm="A")
    assert arm_a["repaired_answer"] == "12 months"
    assert arm_a["verifier_action"] == "not_checked"


def test_multi_entity_variant_ownership_does_not_leak_to_other_entity():
    verifier = build_verifier("context_aware", DOCS)
    question = (
        "Compare VoltEdge X300 Smartphone and NimbusBook 14 Laptop warranty."
    )
    out = verifier.verify(
        question=question,
        answer="NimbusBook 14 Laptop: 24 months.",
        citations=["DOC-E02"],
        context_doc_ids=["DOC-E02"],
    )
    by_group = {entity["group"]: entity for entity in out["intent"]["entities"]}
    assert by_group["DOC-E01"]["variant_conflict"] is True
    assert by_group["DOC-E01"]["requested_tokens"] == ["x300"]
    assert by_group["DOC-E02"]["variant_conflict"] is False
    assert by_group["DOC-E02"]["requested_tokens"] == []
    assert out["scope"]["status"] == "wrong_entity"
    assert out["action"] == "flag_scope"


def test_unowned_unknown_model_token_does_not_contaminate_known_entity():
    verifier = build_verifier("context_aware", DOCS)
    question = "What is the warranty of NimbusBook 14 Laptop and X300 Smartphone?"
    out = verifier.verify(
        question=question,
        answer="NimbusBook 14 Laptop: 24 months.",
        citations=["DOC-E02"],
        context_doc_ids=["DOC-E02"],
    )
    assert len(out["intent"]["entities"]) == 1
    entity = out["intent"]["entities"][0]
    assert entity["group"] == "DOC-E02"
    assert entity["variant_conflict"] is False
    assert out["intent"]["unknown_model_tokens"] == ["x300"]
    assert out["scope"]["status"] == "wrong_entity"
    assert out["action"] == "flag_scope"


def test_answer_with_wrong_variant_is_scope_flagged_and_abstained():
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    question = "What is the warranty of VoltEdge X200 Smartphone?"
    answer = "VoltEdge X300 Smartphone: 12 months."
    out = verifier.verify(
        question=question,
        answer=answer,
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
    )
    assert out["support"]["status"] == "supported"
    assert out["scope"]["status"] == "wrong_entity"
    assert out["action"] == "flag_scope"
    repaired, changed, reason = repair.repair(
        question, answer, ["DOC-E01"], ["DOC-E01"], out
    )
    assert (changed, reason) == (True, "scope_guard:wrong_entity")
    assert detect_abstention(repaired) is True


def test_multi_entity_swapped_values_do_not_leak_across_entities():
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    question = (
        "What are the warranty periods of VoltEdge X200 Smartphone and "
        "NimbusBook 14 Laptop?"
    )
    answer = (
        "VoltEdge X200 Smartphone: 24 months; "
        "NimbusBook 14 Laptop: 12 months."
    )
    out = verifier.verify(
        question=question,
        answer=answer,
        citations=["DOC-E01", "DOC-E02"],
        context_doc_ids=["DOC-E01", "DOC-E02"],
    )
    assert out["support"]["status"] == "contradictory"
    assert out["action"] == "flag_support"
    repaired, changed, reason = repair.repair(
        question,
        answer,
        ["DOC-E01", "DOC-E02"],
        ["DOC-E01", "DOC-E02"],
        out,
    )
    assert (changed, reason) == (True, "extractive_repair")
    assert repaired == (
        "VoltEdge X200 Smartphone: 12 months; "
        "NimbusBook 14 Laptop: 24 months."
    )


def test_ordered_multi_document_claims_after_entities_are_associated_by_order():
    verifier = build_verifier("context_aware", DOCS)
    question = (
        "OakNest Study Desk மற்றும் SleepWell Ortho Mattress "
        "ஆகியவற்றின் வாரண்டி காலம் என்ன?"
    )
    answer = (
        "OakNest Study Desk மற்றும் SleepWell Ortho Mattress "
        "ஆகியவற்றின் வாரண்டி காலம் முறையே 12 மாதம் மற்றும் 120 மாதமாகும்."
    )
    out = verifier.verify(
        question=question,
        answer=answer,
        citations=["DOC-F01", "DOC-F02"],
        context_doc_ids=["DOC-F01", "DOC-F02"],
        language="Tamil",
    )
    assert out["support"]["status"] == "supported"
    assert out["scope"]["status"] == "relevant"
    assert out["action"] == "accept"

    swapped = (
        "OakNest Study Desk மற்றும் SleepWell Ortho Mattress "
        "ஆகியவற்றின் வாரண்டி காலம் முறையே 120 மாதம் மற்றும் 12 மாதமாகும்."
    )
    out_swapped = verifier.verify(
        question=question,
        answer=swapped,
        citations=["DOC-F01", "DOC-F02"],
        context_doc_ids=["DOC-F01", "DOC-F02"],
        language="Tamil",
    )
    assert out_swapped["support"]["status"] == "contradictory"
    assert out_swapped["action"] == "flag_support"


def test_specific_value_scope_check_catches_wrong_attribute_family():
    verifier = build_verifier("context_aware", DOCS)
    out = verifier.verify(
        question="Is VoltEdge X200 delivery 9 days?",
        answer="Yes, 9 days.",
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
    )
    assert out["scope"]["status"] == "wrong_attribute"
    assert out["action"] == "flag_scope"


def test_polarity_repair_abstains_on_numeric_threshold_condition():
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    question = "Can OakNest Study Desk be returned within 15 days?"
    answer = "Yes, it can be returned."
    out = verifier.verify(
        question=question,
        answer=answer,
        citations=["DOC-F01"],
        context_doc_ids=["DOC-F01"],
    )
    assert out["action"] == "flag_support"
    repaired, changed, reason = repair.repair(
        question, answer, ["DOC-F01"], ["DOC-F01"], out
    )
    assert (changed, reason) == (True, "polarity_condition_abstain")
    assert repaired == ABSTAIN_PHRASE


@pytest.mark.parametrize(
    ("question", "answer", "citation"),
    [
        # Auditor probes (English condition & negation)
        (
            "Can VoltEdge X200 Smartphone be returned without the box?",
            "No, the box and accessories must be intact.",
            "DOC-E01",
        ),
        (
            "Does the warranty of VoltEdge X200 Smartphone not cover water damage?",
            "No, water damage is covered.",
            "DOC-E01",
        ),
        (
            "Can VoltEdge X200 Smartphone be returned after 30 days?",
            "No, returns are only within 9 days.",
            "DOC-E01",
        ),
        (
            "Can OakNest Study Desk be returned if the seal is broken?",
            "No, damaged items cannot be returned.",
            "DOC-F01",
        ),
        (
            "Can VoltEdge X200 Smartphone not be returned?",
            "No, it is eligible.",
            "DOC-E01",
        ),
        # Tamil conditional & negated yes/no probes
        (
            "VoltEdge X200 Smartphone-ஐ பாக்ஸ் இல்லாமல் திருப்பித் தர முடியுமா?",
            "இல்லை, பாக்ஸ் அவசியம்.",
            "DOC-E01",
        ),
        (
            "VoltEdge X200 Smartphone-ஐ 30 நாட்களுக்கு பிறகு திருப்பித் தர முடியுமா?",
            "இல்லை.",
            "DOC-E01",
        ),
        # Tanglish conditional & negated yes/no probes
        (
            "VoltEdge X200 Smartphone box illama return panna mudiyuma?",
            "Illa, box vendum.",
            "DOC-E01",
        ),
        (
            "VoltEdge X200 Smartphone 30 naal apram return panna mudiyuma?",
            "Illa.",
            "DOC-E01",
        ),
    ],
)
def test_conditional_or_negated_polarity_never_flips_to_yes(question, answer, citation):
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    out = verifier.verify(
        question=question,
        answer=answer,
        citations=[citation],
        context_doc_ids=[citation],
    )
    if out["flagged"]:
        repaired, changed, reason = repair.repair(
            question, answer, [citation], [citation], out
        )
        assert changed is True
        assert reason in {"polarity_condition_abstain", "review_abstained"}
        assert repaired == ABSTAIN_PHRASE
        assert detect_polarity(repaired) != "yes"

    # Even if a verifier directly flags it as flag_support with polarity intent,
    # repair must abstain with polarity_condition_abstain and never flip to Yes.
    forced_flag = {
        **out,
        "action": "flag_support",
        "flagged": True,
        "intent": {**out.get("intent", {}), "polarity_question": True},
    }
    repaired_forced, changed_forced, reason_forced = repair.repair(
        question, answer, [citation], [citation], forced_flag
    )
    assert (changed_forced, reason_forced) == (True, "polarity_condition_abstain")
    assert repaired_forced == ABSTAIN_PHRASE


def test_repair_rejects_malformed_verifier_outputs_safely():
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    question = "What is the warranty of VoltEdge X200 Smartphone?"

    for malformed in (None, [], "bad", {"flagged": True, "action": "accept"}):
        repaired, changed, reason = repair.repair(
            question, "12 months", ["DOC-E01"], ["DOC-E01"], malformed
        )
        assert (changed, reason) == (True, "malformed_verifier_output")
        assert detect_abstention(repaired) is True

    for malformed in (
        {
            "flagged": True,
            "action": "flag_support",
            "intent": "not-a-dict",
            "support": {"status": "supported"},
            "scope": {"status": "relevant"},
        },
        {
            "flagged": True,
            "action": "flag_support",
            "intent": {"entities": ["bad"], "attributes": ["warranty"]},
            "support": ["not-a-dict"],
            "scope": {"status": "relevant"},
        },
    ):
        repaired, changed, _reason = repair.repair(
            question, "12 months", ["DOC-E01"], ["DOC-E01"], malformed
        )
        assert changed is True
        assert detect_abstention(repaired) is True
