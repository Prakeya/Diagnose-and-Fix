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
