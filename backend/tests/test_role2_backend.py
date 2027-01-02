"""Tests for Role 2 backend endpoints (/api/fixes, /api/compare) and Wilson intervals."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.services.stats import wilson_interval
from backend.tests.test_role4_backend import SAMPLE_EVALUATION


def _seed_artifact(tmp_path: Path, eval_id: str = "eval_heldout_full_90", payload: dict | None = None) -> Path:
    eval_dir = tmp_path / "part_b" / eval_id
    eval_dir.mkdir(parents=True, exist_ok=True)
    data = payload if payload is not None else {**SAMPLE_EVALUATION, "records": [{"case_id": "SHOULD-NOT-LEAK"}]}
    (eval_dir / "evaluation.json").write_text(json.dumps(data), encoding="utf-8")
    return tmp_path


def test_fixes_endpoint_matches_contract() -> None:
    client = TestClient(create_app())
    resp = client.get("/api/fixes")
    assert resp.status_code == 200
    body = resp.json()

    assert body["valid_arms"] == ["A", "B", "C", "D"]
    assert body["baseline"]["arm"] == "A"
    assert body["custom_fixes"]["supported"] is False
    assert [fix["id"] for fix in body["fixes"]] == ["B", "C", "D"]

    arm_d = body["fixes"][2]
    assert arm_d["uses_extractive_repair"] is True
    assert "review_not_repaired" in arm_d["repair_reasons"]
    assert "extractive_repair" in arm_d["repair_reasons"]
    assert "scope_guard:absent_variant" in arm_d["repair_reasons"]


def test_compare_default_latest_and_explicit_id(monkeypatch, tmp_path: Path) -> None:
    artifacts_root = _seed_artifact(tmp_path, eval_id="eval_heldout_full_90")
    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    latest_resp = client.get("/api/compare")
    assert latest_resp.status_code == 200
    body = latest_resp.json()
    assert body["source"] == "evaluation_artifact"
    assert body["evaluation_id"] == "eval_heldout_full_90"
    assert "records" not in body
    assert set(body["summaries"].keys()) == {"A", "B", "C", "D"}
    assert body["summaries"]["D"]["correct"] == 85
    assert body["verifier_flag_stats"]["context_aware_flagged"] == 24

    explicit_resp = client.get("/api/compare?evaluation_id=eval_heldout_full_90")
    assert explicit_resp.status_code == 200
    assert explicit_resp.json()["evaluation_id"] == "eval_heldout_full_90"


def test_compare_errors(monkeypatch, tmp_path: Path) -> None:
    artifacts_root = _seed_artifact(tmp_path)
    bad_dir = artifacts_root / "part_b" / "broken_eval"
    bad_dir.mkdir(parents=True)
    (bad_dir / "evaluation.json").write_text("{not-json", encoding="utf-8")

    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    missing = client.get("/api/compare?evaluation_id=does_not_exist")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "evaluation_not_found"

    invalid = client.get("/api/compare?evaluation_id=..secret")
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_evaluation_id"

    empty_id = client.get("/api/compare?evaluation_id=")
    assert empty_id.status_code == 400
    assert empty_id.json()["error"]["code"] == "invalid_evaluation_id"

    corrupt = client.get("/api/compare?evaluation_id=broken_eval")
    assert corrupt.status_code == 500
    assert corrupt.json()["error"]["code"] == "evaluation_load_failed"


def test_wilson_interval_bounds() -> None:
    assert wilson_interval(0, 0) is None

    tamil = wilson_interval(8, 12)
    assert tamil is not None
    assert 0.0 <= tamil["low"] < (8 / 12) < tamil["high"] <= 1.0

    perfect = wilson_interval(10, 10)
    assert perfect is not None
    assert perfect["high"] == pytest.approx(1.0)
    assert perfect["low"] < 1.0

    zero = wilson_interval(0, 10)
    assert zero is not None
    assert zero["low"] == pytest.approx(0.0)
    assert zero["high"] > 0.0

    with pytest.raises(ValueError):
        wilson_interval(11, 10)


def test_suites_endpoint(monkeypatch, tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    part_b = data_dir / "part_b"
    part_b.mkdir(parents=True)
    (data_dir / "test_queries.jsonl").write_text("", encoding="utf-8")
    (part_b / "heldout_cases.jsonl").write_text("", encoding="utf-8")

    monkeypatch.setenv("DATA_DIR", str(data_dir))
    client = TestClient(create_app())

    resp = client.get("/api/suites")
    assert resp.status_code == 200
    suites = {s["id"]: s["available"] for s in resp.json()["suites"]}
    assert suites["adversarial_heldout_90"] is True
    assert suites["baseline_50"] is True
    assert suites["adversarial_dev_30"] is False


def test_run_summary_with_wilson_and_tamil_highlight(monkeypatch, tmp_path: Path) -> None:
    artifacts_root = _seed_artifact(tmp_path)
    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    resp = client.get("/api/runs/latest/summary?arm=D")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "evaluation_artifact"
    assert body["arm"] == "D"
    assert body["total"] == 90
    assert body["correct"] == 85
    assert 0.0 <= body["wilson_95"]["low"] < body["accuracy"] < body["wilson_95"]["high"] <= 1.0

    tamil = body["by_language"]["Tamil"]
    assert tamil["highlighted"] is True
    assert tamil["wilson_95"] is not None
    assert body["by_language"]["English"]["highlighted"] is False

    bad_arm = client.get("/api/runs/latest/summary?arm=Z")
    assert bad_arm.status_code == 422


def test_case_diagnosis_endpoint(monkeypatch, tmp_path: Path) -> None:
    payload = {
        **SAMPLE_EVALUATION,
        "records": [
            {
                "case_id": "CASE-TA-01",
                "language_label": "Tamil",
                "category": "unit_conversion",
                "base_answer": "12 days",
                "arms": {
                    "A": {"answer": "12 days", "abstain": False, "correct": False},
                    "D": {"answer": "9 days", "abstain": False, "correct": True},
                },
            }
        ],
    }
    artifacts_root = _seed_artifact(tmp_path, payload=payload)
    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    ok = client.get("/api/cases/CASE-TA-01/diagnosis")
    assert ok.status_code == 200
    body = ok.json()
    assert body["case_id"] == "CASE-TA-01"
    assert body["original_answer"] == "12 days"
    assert body["oracle_answer"] is None
    assert body["diagnosis_label"] == "oracle_not_run"

    # When a sibling diagnoses.json exists, oracle replay fields are returned.
    diag_file = artifacts_root / "part_b" / "eval_heldout_full_90" / "diagnoses.json"
    diag_file.write_text(
        json.dumps(
            {
                "CASE-TA-01": {
                    "oracle_answer": "9 days",
                    "diagnosis_label": "distractor_context",
                    "explanation": "Answer became correct when only the gold document was supplied.",
                }
            }
        ),
        encoding="utf-8",
    )
    with_oracle = client.get("/api/cases/CASE-TA-01/diagnosis")
    assert with_oracle.status_code == 200
    oracle_body = with_oracle.json()
    assert oracle_body["oracle_answer"] == "9 days"
    assert oracle_body["diagnosis_label"] == "distractor_context"

    missing = client.get("/api/cases/NO-SUCH-CASE/diagnosis")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "case_not_found"


def test_cases_list_and_summary_matrix(monkeypatch, tmp_path: Path) -> None:
    payload = {
        **SAMPLE_EVALUATION,
        "records": [
            {
                "case_id": "CASE-TA-01",
                "language_label": "Tamil",
                "category": "unit_conversion",
                "question": "Return period in Tamil?",
                "base_answer": "12 days",
                "support_only": {"action": "flag_support", "flagged": True},
                "context_aware": {"action": "flag_support", "flagged": True},
                "repair": {"answer": "9 days", "changed": True, "abstain": False, "reason": "extractive_repair"},
                "arms": {
                    "A": {"answer": "12 days", "abstain": False, "correct": False},
                    "D": {"answer": "9 days", "abstain": False, "correct": True},
                },
            },
            {
                "case_id": "CASE-EN-01",
                "language_label": "English",
                "category": "multi_doc",
                "question": "Compare two items?",
                "base_answer": "Both have 12 months warranty.",
                "support_only": {"action": "accept", "flagged": False},
                "context_aware": {"action": "accept", "flagged": False},
                "repair": {"answer": "Both have 12 months warranty.", "changed": False, "abstain": False, "reason": "not_flagged"},
                "arms": {
                    "A": {"answer": "Both have 12 months warranty.", "abstain": False, "correct": True},
                    "D": {"answer": "Both have 12 months warranty.", "abstain": False, "correct": True},
                },
            },
        ],
    }
    artifacts_root = _seed_artifact(tmp_path, payload=payload)
    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    summary = client.get("/api/runs/latest/summary?arm=A").json()
    assert summary["records_available"] is True
    assert summary["matrix"]["unit_conversion"]["Tamil"]["correct"] == 0
    assert summary["matrix"]["unit_conversion"]["Tamil"]["total"] == 1
    assert summary["matrix"]["multi_doc"]["English"]["correct"] == 1

    all_cases = client.get("/api/cases?arm=A").json()
    assert all_cases["total"] == 2
    assert all_cases["cases"][0]["base_answer"] == "12 days"

    tamil_failures = client.get("/api/cases?language=Tamil&arm=A&only_failures=true").json()
    assert tamil_failures["total"] == 1
    assert tamil_failures["cases"][0]["case_id"] == "CASE-TA-01"
    assert tamil_failures["cases"][0]["highlighted_language"] is True

    arm_d_failures = client.get("/api/cases?arm=D&only_failures=true").json()
    assert arm_d_failures["total"] == 0


def test_baseline_diagnoses_and_live_benchmark_endpoints(monkeypatch, tmp_path: Path) -> None:
    diag_dir = tmp_path / "part_b" / "diagnosis_20261212T074522Z"
    diag_dir.mkdir(parents=True)
    (diag_dir / "diagnosis.json").write_text(
        json.dumps(
            {
                "created_at": "2026-12-12T07:45:22Z",
                "verifier_version": "part_b_v1",
                "failure_qids": ["Q030"],
                "records": [
                    {
                        "qid": "Q030",
                        "query": "Return period?",
                        "gold_answer": "9 days",
                        "baseline_answer": "12 days",
                        "relevant_doc_ids": ["DOC-E01"],
                        "original_context_doc_ids": ["DOC-E01", "DOC-E02"],
                        "runs": {
                            "oracle_gold_only": {
                                "answer": "9 days",
                                "context_doc_ids": ["DOC-E01"],
                            }
                        },
                        "diagnosis": {
                            "stage": "context_use_or_distractor_sensitivity",
                            "explanation": "Fixed when distractors were removed.",
                            "oracle_corrected": True,
                            "gold_in_original_context": True,
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    live_dir = tmp_path / "part_b_live" / "hybrid_shared_v1"
    live_dir.mkdir(parents=True)
    (live_dir / "summary.json").write_text(
        json.dumps(
            {
                "created_at": "2026-12-31T04:59:50Z",
                "expected_executions": 480,
                "completed_ok": 480,
                "failed_executions": 0,
                "by_arm": {
                    "A": {"completed_ok": 120, "correct": 75, "accuracy": 0.625},
                    "D": {
                        "completed_ok": 120,
                        "correct": 113,
                        "accuracy": 0.9416666666666667,
                        "repair_success_rate": 1.0,
                        "semantic_escalated_executions": 41,
                        "semantic_model_calls": 0,
                        "semantic_cache_hits": 41,
                    },
                },
                "old_vs_new": {
                    "A": {"legacy_accuracy": 0.625},
                    "D": {"legacy_accuracy": 0.975, "legacy_repair_success_rate": 0.983},
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("ARTIFACTS_DIR", str(tmp_path))
    client = TestClient(create_app())

    diag_resp = client.get("/api/diagnoses/baseline")
    assert diag_resp.status_code == 200
    diag_body = diag_resp.json()
    assert diag_body["diagnosis_id"] == "diagnosis_20261212T074522Z"
    assert diag_body["total"] == 1
    assert diag_body["records"][0]["oracle_answer"] == "9 days"
    assert diag_body["records"][0]["oracle_corrected"] is True

    live_resp = client.get("/api/live-benchmarks/latest")
    assert live_resp.status_code == 200
    live_body = live_resp.json()
    assert live_body["run_id"] == "hybrid_shared_v1"
    assert live_body["completed_ok"] == 480
    assert live_body["arms"]["D"]["accuracy"] == pytest.approx(0.9416666666666667)
    assert live_body["arms"]["D"]["legacy_accuracy"] == pytest.approx(0.975)


def test_default_evaluation_prefers_frozen_first_run_over_newer_tuned_artifact(
    monkeypatch, tmp_path: Path
) -> None:
    """Audit Fix #4: default screens must show eval_heldout_full_90 (94.4%), not tuned 100%."""
    artifacts_root = _seed_artifact(tmp_path, eval_id="eval_heldout_full_90")

    tuned_payload = {
        **SAMPLE_EVALUATION,
        "created_at": "2026-12-30T12:00:00+00:00",
        "summaries": {
            **SAMPLE_EVALUATION["summaries"],
            "D": {**SAMPLE_EVALUATION["summaries"]["D"], "correct": 90, "accuracy": 1.0},
        },
    }
    _seed_artifact(tmp_path, eval_id="eval_role3_v4_heldout_90", payload=tuned_payload)

    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    # Default (no evaluation_id / run_id=latest) returns the frozen first run, not 100%.
    compare_default = client.get("/api/compare").json()
    assert compare_default["evaluation_id"] == "eval_heldout_full_90"
    assert compare_default["summaries"]["D"]["correct"] == 85

    summary_default = client.get("/api/runs/latest/summary?arm=D").json()
    assert summary_default["evaluation_id"] == "eval_heldout_full_90"
    assert summary_default["correct"] == 85

    report_default = client.get("/api/report/latest").json()
    assert report_default["evaluation_id"] == "eval_heldout_full_90"

    # Explicit selection of the newer regression artifact still works.
    compare_tuned = client.get("/api/compare?evaluation_id=eval_role3_v4_heldout_90").json()
    assert compare_tuned["evaluation_id"] == "eval_role3_v4_heldout_90"
    assert compare_tuned["summaries"]["D"]["correct"] == 90
