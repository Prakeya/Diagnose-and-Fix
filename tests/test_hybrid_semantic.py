"""Hybrid semantic verification, structured validation and constrained repair tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from diagnose_fix.repair import ExtractiveRepair  # noqa: E402
from diagnose_fix.semantic import (  # noqa: E402
    QwenSemanticEngine,
    SEMANTIC_VERSION,
    decompose_claims,
    has_mixed_script,
    has_negation,
    validate_repair_proposal,
    validate_semantic_analysis,
)
from diagnose_fix.verifier import (  # noqa: E402
    HYBRID_VERIFIER_VERSION,
    VERIFIER_VERSION,
    HybridSupportOnlyVerifier,
    build_verifier,
)
from live_pipeline import LivePipeline  # noqa: E402
from rag.config import DOCUMENTS_PATH  # noqa: E402
from rag.utils import read_jsonl  # noqa: E402

DOCS = read_jsonl(DOCUMENTS_PATH)
DOC_BY_ID = {doc["doc_id"]: doc for doc in DOCS}
WARRANTY_QUOTE = "The manufacturer warranty is 12 months and covers manufacturing defects."
COLORS_QUOTE = "available in Midnight Blue and Silver"
DISPLAY_QUOTE = "6.7-inch AMOLED display"


def _raw_analysis(claims, reason="test"):
    return {
        "backend": "fake_semantic",
        "version": SEMANTIC_VERSION,
        "model": {"model_name": "fake"},
        "raw_response": json.dumps({"claims": claims, "reason": reason}),
        "parsed": {"claims": claims, "reason": reason},
        "meta": {"latency_ms": 1.0},
        "latency_ms": 1.0,
        "error": None,
    }


def _claim(**overrides):
    claim = {
        "text": "VoltEdge X200 Smartphone warranty is 12 months",
        "entity": "VoltEdge X200 Smartphone",
        "attribute": "warranty",
        "kind": "numeric",
        "polarity": "affirmative",
        "value": 12,
        "unit": "months",
        "temporal": "duration",
        "verdict": "SUPPORTED",
        "evidence_doc_ids": ["DOC-E01"],
        "evidence_quote": WARRANTY_QUOTE,
    }
    claim.update(overrides)
    return claim


class FakeSemanticEngine:
    name = "fake_semantic"
    available = True

    def __init__(self, analysis=None, repair=None):
        self.analysis = analysis
        self.repair = repair
        self.analyze_calls = []
        self.repair_calls = []

    def info(self):
        return {
            "backend": self.name,
            "version": SEMANTIC_VERSION,
            "available": True,
        }

    def analyze(self, **kwargs):
        self.analyze_calls.append(kwargs)
        if callable(self.analysis):
            return self.analysis(**kwargs)
        return self.analysis or _raw_analysis([
            _claim(entity=kwargs.get("intent", {}).get("entities", [{}])[0].get("label"))
        ])

    def propose_repair(self, **kwargs):
        self.repair_calls.append(kwargs)
        if callable(self.repair):
            return self.repair(**kwargs)
        return self.repair or {
            "backend": self.name,
            "version": SEMANTIC_VERSION,
            "model": {},
            "raw_response": "{}",
            "parsed": None,
            "meta": {},
            "latency_ms": 1.0,
            "error": "not_configured",
        }


def test_atomic_claim_decomposition_handles_conjunctions_negation_and_temporal():
    verifier = build_verifier("context_aware", DOCS)
    question = (
        "What are the warranty and return periods of VoltEdge X200 Smartphone?"
    )
    intent = verifier.parse_intent(question)
    answer = (
        "VoltEdge X200 Smartphone has 12 months warranty and 9 days return; "
        "it is not returnable without the box."
    )
    claims = decompose_claims(answer, intent, verifier)
    assert any(claim["kind"] == "numeric" and claim["value"] == 12 for claim in claims)
    assert any(claim["kind"] == "numeric" and claim["value"] == 9 for claim in claims)
    assert any(claim["negated"] for claim in claims)
    assert all(claim["entity"] == "VoltEdge X200 Smartphone" for claim in claims if claim["kind"] == "numeric")
    assert any(claim["temporal"] for claim in claims if claim["kind"] == "numeric")
    assert has_negation("it is not returnable")
    assert has_mixed_script("warranty 12 months; உத்தரவாதம்")


def test_hybrid_semantic_rescues_unparsed_paraphrase_with_grounded_quote():
    engine = FakeSemanticEngine(analysis=_raw_analysis([
        _claim(text="VoltEdge X200 Smartphone comes with twelve months warranty")
    ]))
    verifier = build_verifier("context_aware", DOCS, semantic_engine=engine)
    out = verifier.verify(
        question="What is the warranty period of VoltEdge X200 Smartphone?",
        answer="VoltEdge X200 Smartphone comes with twelve months warranty.",
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
        language="English",
    )
    assert out["verifier_version"] == HYBRID_VERIFIER_VERSION
    assert out["verifier_mode"] == "hybrid_semantic"
    assert out["support"]["status"] == "supported"
    assert out["semantic_effect"] == "rescued_supported"
    assert out["semantic_analysis"]["verdict"] == "SUPPORTED"
    assert out["semantic_analysis"]["usable"] is True
    assert out["action"] == "accept"
    assert engine.analyze_calls[0]["evidence_docs"][0]["doc_id"] == "DOC-E01"


def test_hybrid_semantic_detects_grounded_textual_contradiction():
    raw = _raw_analysis([
        _claim(
            text="VoltEdge X200 Smartphone is only available in Red",
            attribute=None,
            kind="attribute",
            polarity="negative",
            value=None,
            unit=None,
            temporal="none",
            verdict="CONTRADICTED",
            evidence_quote=COLORS_QUOTE,
        )
    ])
    engine = FakeSemanticEngine(analysis=raw)
    verifier = build_verifier("context_aware", DOCS, semantic_engine=engine)
    out = verifier.verify(
        question="What colors is VoltEdge X200 Smartphone available in?",
        answer="VoltEdge X200 Smartphone is only available in Red.",
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
        language="English",
    )
    assert out["semantic_analysis"]["verdict"] == "CONTRADICTED"
    assert out["semantic_effect"] == "detected_contradiction"
    assert out["support"]["status"] == "contradictory"
    assert out["action"] == "flag_support"


@pytest.mark.parametrize(
    "mutator",
    [
        lambda c: c.update(evidence_quote="a quote that is not in the document"),
        lambda c: c.update(entity="Unknown Pro Max"),
        lambda c: c.update(evidence_doc_ids=["DOC-Z99"]),
        lambda c: c.update(verdict="MAYBE"),
        lambda c: c.update(attribute="not_a_real_attribute"),
    ],
)
def test_hybrid_rejects_ungrounded_or_invalid_semantic_claims(mutator):
    claim = _claim()
    mutator(claim)
    engine = FakeSemanticEngine(analysis=_raw_analysis([claim]))
    verifier = build_verifier("context_aware", DOCS, semantic_engine=engine)
    out = verifier.verify(
        question="What is the warranty period of VoltEdge X200 Smartphone?",
        answer="VoltEdge X200 Smartphone comes with twelve months warranty.",
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
        language="English",
    )
    assert out["semantic_analysis"]["usable"] is False
    assert out["semantic_effect"] == "none"
    assert out["support"]["status"] == "insufficient"
    assert out["action"] == "flag_support"


def test_numeric_safety_gate_prevents_semantic_rescue_of_wrong_number():
    raw = _raw_analysis([
        _claim(
            text="VoltEdge X200 Smartphone comes with eighteen months warranty.",
            value=18,
            evidence_quote=WARRANTY_QUOTE,
        )
    ])
    engine = FakeSemanticEngine(analysis=raw)
    verifier = build_verifier("context_aware", DOCS, semantic_engine=engine)
    out = verifier.verify(
        question="What is the warranty period of VoltEdge X200 Smartphone?",
        answer="VoltEdge X200 Smartphone comes with eighteen months warranty.",
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
        language="English",
    )
    assert out["semantic_analysis"]["verdict"] == "CONTRADICTED"
    assert out["support"]["status"] == "contradictory"
    assert out["action"] == "flag_support"


def test_selective_policy_skips_model_for_conclusive_deterministic_support():
    engine = FakeSemanticEngine()
    verifier = build_verifier("context_aware", DOCS, semantic_engine=engine)
    out = verifier.verify(
        question="What is the warranty period of VoltEdge X200 Smartphone?",
        answer="VoltEdge X200 Smartphone warranty is 12 months.",
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
        language="English",
    )
    assert out["support"]["status"] == "supported"
    assert out["action"] == "accept"
    assert out["semantic_analysis"]["status"] == "not_escalated"
    assert engine.analyze_calls == []
    assert out["verifier_version"] == HYBRID_VERIFIER_VERSION


def test_deterministic_build_preserves_legacy_version_and_output():
    verifier = build_verifier("context_aware", DOCS)
    out = verifier.verify(
        question="What is the warranty period of VoltEdge X200 Smartphone?",
        answer="12 months.",
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
    )
    assert out["verifier_version"] == VERIFIER_VERSION
    assert "semantic_analysis" not in out


def test_qwen_engine_parses_structured_json_and_surfaces_invalid_json():
    class FakeLLM:
        def __init__(self, response):
            self.response = response
            self.calls = []

        def info(self):
            return {"model_name": "fake-qwen"}

        def generate(self, system, user, **kwargs):
            self.calls.append((system, user, kwargs))
            return self.response, {"generation_ms": 5.0}

    payload = {"claims": [_claim()], "reason": "ok"}
    llm = FakeLLM(json.dumps(payload))
    engine = QwenSemanticEngine(llm)
    result = engine.analyze(
        question="What is the warranty period of VoltEdge X200 Smartphone?",
        answer="VoltEdge X200 Smartphone warranty is 12 months.",
        intent={"attributes": ["warranty"], "entities": [{"label": "VoltEdge X200 Smartphone", "group": "DOC-E01", "doc_ids": ["DOC-E01"]}]},
        deterministic_claims=[],
        evidence_docs=[{"doc_id": "DOC-E01", "title": "VoltEdge X200 Smartphone", "text": DOC_BY_ID["DOC-E01"]["text"]}],
        language="English",
    )
    assert result["error"] is None
    assert result["parsed"]["claims"][0]["verdict"] == "SUPPORTED"
    assert llm.calls[0][2]["max_tokens"] == 420
    invalid_engine = QwenSemanticEngine(FakeLLM("not json"))
    invalid = invalid_engine.analyze(
        question="q", answer="a", intent={}, deterministic_claims=[], evidence_docs=[]
    )
    assert invalid["error"] == "semantic_invalid_json"
    assert invalid["parsed"] is None


def test_semantic_repair_accepts_only_preserving_evidence_grounded_edits():
    question = "What is the warranty period of VoltEdge X200 Smartphone?"
    answer = "VoltEdge X200 Smartphone warranty is 24 months."
    good_raw = {
        "backend": "fake_semantic",
        "version": SEMANTIC_VERSION,
        "raw_response": "{}",
        "parsed": {
            "edits": [{
                "from": "24 months",
                "to": "12 months",
                "evidence_doc_id": "DOC-E01",
                "evidence_quote": WARRANTY_QUOTE,
            }],
            "answer": "VoltEdge X200 Smartphone warranty is 12 months.",
            "reason": "replace incorrect duration",
        },
        "latency_ms": 1.0,
        "error": None,
    }
    verifier = build_verifier("context_aware", DOCS)
    intent = verifier.parse_intent(question)
    accepted = validate_repair_proposal(
        good_raw,
        verifier,
        question,
        answer,
        intent,
        ["DOC-E01"],
        ["DOC-E01"],
        "English",
        "English",
    )
    assert accepted["accepted"] is True
    assert accepted["answer"] == "VoltEdge X200 Smartphone warranty is 12 months."

    unsupported_raw = json.loads(json.dumps(good_raw))
    unsupported_raw["parsed"]["edits"][0]["to"] = "36 months"
    unsupported_raw["parsed"]["answer"] = "VoltEdge X200 Smartphone warranty is 36 months."
    rejected = validate_repair_proposal(
        unsupported_raw,
        verifier,
        question,
        answer,
        intent,
        ["DOC-E01"],
        ["DOC-E01"],
        "English",
        "English",
    )
    assert rejected["accepted"] is False
    assert rejected["reason"] == "repair_not_supported:contradictory"

    non_preserving = json.loads(json.dumps(good_raw))
    non_preserving["parsed"]["answer"] = "A fully regenerated answer: 12 months."
    rejected2 = validate_repair_proposal(
        non_preserving,
        verifier,
        question,
        answer,
        intent,
        ["DOC-E01"],
        ["DOC-E01"],
        "English",
        "English",
    )
    assert rejected2["accepted"] is False
    assert rejected2["reason"] == "repair_not_preserving_original"


class _FakeRAG:
    def __init__(self, answer):
        self.record = {
            "qid": None,
            "generation": {
                "answer": answer,
                "abstain": False,
                "valid_citations": ["DOC-E01"],
                "parse_ok": True,
                "raw_response": json.dumps({"answer": answer}),
            },
            "retrieval": {
                "doc_hits": [{"doc_id": "DOC-E01"}],
                "context_doc_ids": ["DOC-E01"],
            },
            "prompt": {"system": "s", "user": "u", "sha256": "x"},
            "models": {},
            "timings": {"total_ms": 100},
        }
        self.parent_text_by_doc = {}
        self.calls = []

    def answer(self, question, **kwargs):
        self.calls.append((question, kwargs))
        return self.record


def test_live_pipeline_uses_semantic_repair_and_falls_back_safely():
    question = "What is the warranty period of VoltEdge X200 Smartphone?"
    answer = "VoltEdge X200 Smartphone warranty is 24 months."
    good_raw = {
        "backend": "fake_semantic",
        "version": SEMANTIC_VERSION,
        "raw_response": "{}",
        "parsed": {
            "edits": [{
                "from": "24 months",
                "to": "12 months",
                "evidence_doc_id": "DOC-E01",
                "evidence_quote": WARRANTY_QUOTE,
            }],
            "answer": "VoltEdge X200 Smartphone warranty is 12 months.",
            "reason": "fix",
        },
        "latency_ms": 1.0,
        "error": None,
    }
    engine = FakeSemanticEngine(repair=good_raw)
    pipeline = LivePipeline(_FakeRAG(answer), semantic_engine=engine, semantic_mode="hybrid")
    out = pipeline.run_pipeline(question, language="English", arm="D")
    assert out["status"] == "ok"
    assert out["repaired_answer"] == "VoltEdge X200 Smartphone warranty is 12 months."
    assert out["repair_changed"] is True
    assert out["repair_reason"] == "semantic_evidence_repair"
    assert out["repair_details"]["accepted"] is True
    assert out["verifier_details"]["verifier_version"] == HYBRID_VERIFIER_VERSION
    assert out["pipeline_version"] == HYBRID_VERIFIER_VERSION
    assert len(engine.repair_calls) == 1
    assert out["extracted_claims"]
    assert out["prompt"]["sha256"] == "x"
    assert pipeline.info()["semantic_mode"] == "hybrid"

    bad_raw = json.loads(json.dumps(good_raw))
    bad_raw["parsed"]["edits"][0]["to"] = "48 months"
    bad_raw["parsed"]["answer"] = "VoltEdge X200 Smartphone warranty is 48 months."
    fallback_engine = FakeSemanticEngine(repair=bad_raw)
    pipeline2 = LivePipeline(_FakeRAG(answer), semantic_engine=fallback_engine, semantic_mode="hybrid")
    out2 = pipeline2.run_pipeline(question, language="English", arm="D")
    assert out2["repair_reason"] == "extractive_repair"
    assert out2["repaired_answer"] == "12 months."
    assert out2["repair_details"]["accepted"] is False
    assert out2["repair_details"]["reason"] == "repair_not_supported:contradictory"


def test_live_pipeline_can_share_live_base_record_across_arms():
    question = "What is the warranty period of VoltEdge X200 Smartphone?"
    rag = _FakeRAG("VoltEdge X200 Smartphone warranty is 12 months.")
    engine = FakeSemanticEngine()
    pipeline = LivePipeline(rag, semantic_engine=engine, semantic_mode="hybrid")
    arm_a = pipeline.run_pipeline(question, language="English", arm="A")
    baseline = {
        "qid": None,
        "generation": {
            "answer": "VoltEdge X200 Smartphone warranty is 12 months.",
            "abstain": False,
            "valid_citations": ["DOC-E01"],
            "parse_ok": True,
            "raw_response": "{}",
        },
        "retrieval": {"doc_hits": [{"doc_id": "DOC-E01"}], "context_doc_ids": ["DOC-E01"]},
        "timings": {"total_ms": 50},
    }
    for arm in "BCD":
        out = pipeline.run_pipeline(
            question, language="English", arm=arm, baseline_record=baseline
        )
        assert out["status"] == "ok"
        assert out["verifier_details"]["verifier_version"] == HYBRID_VERIFIER_VERSION
    assert len(rag.calls) == 1
    assert arm_a["status"] == "ok"


def test_semantic_claims_cannot_cross_entity_evidence_scopes():
    raw = _raw_analysis([
        _claim(
            text="NimbusBook 14 Laptop: twelve months",
            entity="NimbusBook 14 Laptop",
            evidence_doc_ids=["DOC-E01"],
            evidence_quote=WARRANTY_QUOTE,
        )
    ])
    engine = FakeSemanticEngine(analysis=raw)
    verifier = build_verifier("context_aware", DOCS, semantic_engine=engine)
    out = verifier.verify(
        question=(
            "What are the warranty periods of VoltEdge X200 Smartphone "
            "and NimbusBook 14 Laptop?"
        ),
        answer="VoltEdge X200 Smartphone: twelve months; NimbusBook 14 Laptop: twelve months.",
        citations=["DOC-E01", "DOC-E02"],
        context_doc_ids=["DOC-E01", "DOC-E02"],
        language="English",
    )
    assert out["semantic_analysis"]["usable"] is False
    assert any(
        "entity_evidence_mismatch" in claim.get("issues", [])
        for claim in out["semantic_analysis"]["rejected_claims"]
    )
    assert out["support"]["status"] == "insufficient"
    assert out["action"] == "flag_support"


def test_semantic_analysis_rejects_missing_numeric_values_and_schema_errors():
    verifier = build_verifier("context_aware", DOCS)
    intent = verifier.parse_intent(
        "What is the warranty period of VoltEdge X200 Smartphone?"
    )
    raw = _raw_analysis([
        _claim(value=None, unit=None, kind="numeric")
    ])
    analysis = validate_semantic_analysis(
        raw,
        verifier,
        intent,
        "VoltEdge X200 Smartphone warranty is 12 months.",
        ["DOC-E01"],
        [{"doc_id": "DOC-E01", "title": "VoltEdge X200 Smartphone", "text": DOC_BY_ID["DOC-E01"]["text"]}],
    )
    assert analysis["usable"] is False
    assert any(
        claim["reason"] == "numeric_value_missing"
        for claim in analysis["rejected_claims"]
    )
    malformed = validate_semantic_analysis(
        {"parsed": {"claims": "not-a-list"}, "error": None},
        verifier,
        intent,
        "answer",
        ["DOC-E01"],
        [],
    )
    assert malformed["error"] == "invalid_semantic_schema"
    too_many = validate_semantic_analysis(
        _raw_analysis([_claim() for _ in range(17)]),
        verifier,
        intent,
        "answer",
        ["DOC-E01"],
        [],
    )
    assert too_many["error"] == "too_many_semantic_claims"


def test_semantic_engine_failure_keeps_deterministic_verdict():
    def _raise(**kwargs):
        raise RuntimeError("semantic backend offline")

    engine = FakeSemanticEngine(analysis=_raise)
    verifier = build_verifier("context_aware", DOCS, semantic_engine=engine)
    out = verifier.verify(
        question="What is the warranty period of VoltEdge X200 Smartphone?",
        answer="VoltEdge X200 Smartphone comes with twelve months warranty.",
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
        language="English",
    )
    assert out["semantic_analysis"]["usable"] is False
    assert "semantic backend offline" in out["semantic_analysis"]["error"]
    assert out["support"]["status"] == "insufficient"
    assert out["action"] == "flag_support"


@pytest.mark.parametrize(
    ("mutator", "expected_reason"),
    [
        (lambda d: d["parsed"].update(edits=[]), "no_repair_edits"),
        (lambda d: d["parsed"].update(answer=None), "missing_repair_answer"),
        (lambda d: d["parsed"]["edits"][0].update({"from": "absent text"}), "repair_source_span_not_found"),
        (lambda d: d["parsed"]["edits"][0].update({"evidence_doc_id": "DOC-E02"}), "repair_evidence_not_allowed"),
        (lambda d: d["parsed"]["edits"][0].update({"evidence_quote": "not in the document"}), "repair_evidence_quote_not_verbatim"),
        (
            lambda d: (
                d["parsed"]["edits"][0].update({"to": "not 12 months"}),
                d["parsed"].update({"answer": "VoltEdge X200 Smartphone warranty is not 12 months."}),
            ),
            "repair_negation_not_grounded",
        ),
        (
            lambda d: (
                d["parsed"]["edits"][0].update({"to": "24 xyzmonths"}),
                d["parsed"].update({"answer": "VoltEdge X200 Smartphone warranty is 24 xyzmonths."}),
            ),
            "repair_numeric_unit_unresolved",
        ),
    ],
)
def test_repair_proposal_validation_rejects_unsafe_candidates(mutator, expected_reason):
    question = "What is the warranty period of VoltEdge X200 Smartphone?"
    answer = "VoltEdge X200 Smartphone warranty is 24 months."
    raw = {
        "backend": "fake_semantic",
        "version": SEMANTIC_VERSION,
        "raw_response": "{}",
        "parsed": {
            "edits": [{
                "from": "24 months",
                "to": "12 months",
                "evidence_doc_id": "DOC-E01",
                "evidence_quote": WARRANTY_QUOTE,
            }],
            "answer": "VoltEdge X200 Smartphone warranty is 12 months.",
        },
        "latency_ms": 1.0,
        "error": None,
    }
    mutator(raw)
    verifier = build_verifier("context_aware", DOCS)
    intent = verifier.parse_intent(question)
    result = validate_repair_proposal(
        raw,
        verifier,
        question,
        answer,
        intent,
        ["DOC-E01"],
        ["DOC-E01"],
        "English",
        "English",
    )
    assert result["accepted"] is False
    assert result["reason"].startswith(expected_reason) or result["reason"] == expected_reason


def test_repair_proposal_rejects_wrong_output_language():
    question = "What is the warranty period of VoltEdge X200 Smartphone?"
    answer = "VoltEdge X200 Smartphone warranty is 24 months."
    raw = {
        "backend": "fake_semantic",
        "version": SEMANTIC_VERSION,
        "raw_response": "{}",
        "parsed": {
            "edits": [{
                "from": "24 months",
                "to": "12 months",
                "evidence_doc_id": "DOC-E01",
                "evidence_quote": WARRANTY_QUOTE,
            }],
            "answer": "VoltEdge X200 Smartphone warranty is 12 months.",
        },
        "latency_ms": 1.0,
        "error": None,
    }
    verifier = build_verifier("context_aware", DOCS)
    intent = verifier.parse_intent(question)
    result = validate_repair_proposal(
        raw,
        verifier,
        question,
        answer,
        intent,
        ["DOC-E01"],
        ["DOC-E01"],
        "Tamil",
        "Tamil",
    )
    assert result["accepted"] is False
    assert result["reason"].startswith("repair_language_mismatch")


def test_semantic_repair_diagnostics_when_backend_missing():
    verifier = build_verifier("context_aware", DOCS)
    repair = ExtractiveRepair(verifier)
    question = "What is the warranty period of VoltEdge X200 Smartphone?"
    answer = "VoltEdge X200 Smartphone warranty is 24 months."
    out = verifier.verify(
        question=question,
        answer=answer,
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
        language="English",
    )
    repaired, changed, reason = repair.repair(
        question, answer, ["DOC-E01"], ["DOC-E01"], out
    )
    assert (changed, reason) == (True, "extractive_repair")
    assert repaired == "12 months."
    assert repair.last_repair_details["considered"] is False


def test_hybrid_live_pipeline_all_arms_and_stage_callbacks():
    question = "What is the warranty period of VoltEdge X200 Smartphone?"
    answer = "VoltEdge X200 Smartphone warranty is 12 months."
    engine = FakeSemanticEngine()
    pipeline = LivePipeline(
        _FakeRAG(answer),
        semantic_engine=engine,
        semantic_mode="hybrid",
        semantic_policy="selective",
    )
    for arm in "ABCD":
        stages = []
        out = pipeline.run_pipeline(question, language="English", arm=arm, on_stage=stages.append)
        assert out["status"] == "ok"
        assert out["arm"] == arm
        assert out["semantic_mode"] == "hybrid"
        assert stages[-1] == "complete"
        if arm == "A":
            assert out["verifier_action"] == "not_checked"
            assert out["repaired_answer"] == answer
        else:
            assert out["verifier_details"]["verifier_version"] == HYBRID_VERIFIER_VERSION
            assert out["pipeline_version"] == HYBRID_VERIFIER_VERSION
            assert out["repaired_answer"] == answer
    assert engine.repair_calls == []


def test_localized_kannada_years_are_recognized_as_years_not_months():
    verifier = build_verifier("context_aware", DOCS)
    question = "VoltEdge X200 Smartphone ಗೆ ಎಷ್ಟು ವರ್ಷಗಳ ವಾರಂಟಿ ಇದೆ?"
    out = verifier.verify(
        question=question,
        answer="12 ವರ್ಷಗಳ ವಾರಂಟಿ",
        citations=["DOC-E01"],
        context_doc_ids=["DOC-E01"],
        language="Kannada",
    )
    assert out["support"]["status"] == "contradictory"
    assert out["action"] == "flag_support"
    assert out["scope"]["status"] == "relevant"


def test_localized_telugu_masam_months_are_recognized_as_months():
    from diagnose_fix.claims import extract_numeric_claims

    months = extract_numeric_claims("24 మాసాల", ["warranty"])
    assert months and months[0]["unit"] == "months"
    assert months[0]["family"] == "time_months"
    assert months[0]["base_value"] == 24
    native = extract_numeric_claims("24 నెలలు.", ["warranty"])
    assert native[0]["unit"] == "months" and native[0]["base_value"] == 24
    years = extract_numeric_claims("24 సంవత్సరాల", ["warranty"])
    assert years[0]["unit"] == "years" and years[0]["base_value"] == 288


def test_semantic_claim_text_must_be_quoted_from_answer():
    verifier = build_verifier("context_aware", DOCS)
    intent = verifier.parse_intent(
        "What is the warranty of the VoltEdge X200 Smartphone?"
    )
    analysis = validate_semantic_analysis(
        _raw_analysis([_claim()]),
        verifier,
        intent,
        "The VoltEdge X200 Smartphone has a 24 month warranty.",
        ["DOC-E01"],
        [{"doc_id": "DOC-E01", "title": "VoltEdge X200 Smartphone", "text": DOC_BY_ID["DOC-E01"]["text"]}],
    )
    assert analysis["usable"] is False
    assert any(
        claim.get("reason") == "claim_text_not_in_answer"
        for claim in analysis["rejected_claims"]
    )


def test_qwen_semantic_engine_caches_identical_analysis_calls():
    class _LLM:
        def __init__(self):
            self.calls = 0

        def info(self):
            return {"model_name": "fake"}

        def generate(self, system, user, **kwargs):
            import time

            time.sleep(0.01)
            self.calls += 1
            return (
                json.dumps({
                    "claims": [{
                        "text": "12 months",
                        "entity": None,
                        "attribute": "warranty",
                        "kind": "numeric",
                        "polarity": "affirmative",
                        "value": 12,
                        "unit": "months",
                        "temporal": "duration",
                        "verdict": "SUPPORTED",
                        "evidence_doc_ids": ["DOC-E01"],
                        "evidence_quote": WARRANTY_QUOTE,
                    }],
                    "reason": "supported",
                }),
                {"generation_ms": 25.0, "completion_tokens": 20},
            )

    llm = _LLM()
    engine = QwenSemanticEngine(llm)
    kwargs = dict(
        question="What is the warranty?",
        answer="12 months",
        intent={"attributes": ["warranty"], "entities": []},
        deterministic_claims=[],
        evidence_docs=[{"doc_id": "DOC-E01", "title": "t", "text": DOC_BY_ID["DOC-E01"]["text"]}],
        language="English",
    )
    first = engine.analyze(**kwargs)
    second = engine.analyze(**kwargs)
    assert llm.calls == 1
    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert second["latency_ms"] == 0.0
    assert second["model_latency_ms"] == first["model_latency_ms"] > 0
    assert second["raw_response"] == first["raw_response"]
