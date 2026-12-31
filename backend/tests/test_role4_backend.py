"""Tests for Role 4 backend endpoints (/api/health, /api/reports, /api/report/{run_id})."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import create_app

SAMPLE_EVALUATION = {
    "created_at": "2026-12-12T09:11:57.502+00:00",
    "cases_path": "/repo/data/part_b/heldout_cases.jsonl",
    "cases_sha256": "97ce4229bb4c576b5f0a68e168563ae9141b8e6ac74062c4598cc5cc5212ff2c",
    "answers_path": "/repo/artifacts/part_b/part_b_heldout_A_baseline/answers.jsonl",
    "answers_sha256": "c5a300476f4ff2f5f3543b8a834eeddfdda9cb4ee534854f0d18df690d60f5a4",
    "summaries": {
        "A": {
            "arm": "A",
            "total": 90,
            "correct": 71,
            "accuracy": 71 / 90,
            "false_abstentions_on_answerable": 1,
            "unsafe_answers_on_abstain_expected": 3,
            "by_category": {
                "unit_conversion": {"total": 22, "correct": 8, "accuracy": 8 / 22},
                "multi_doc": {"total": 13, "correct": 13, "accuracy": 1.0},
            },
            "by_language": {
                "Tamil": {"total": 12, "correct": 8, "accuracy": 8 / 12},
                "Romanized Tamil (Tanglish)": {"total": 13, "correct": 8, "accuracy": 8 / 13},
                "English": {"total": 11, "correct": 11, "accuracy": 1.0},
            },
        },
        "B": {
            "arm": "B",
            "total": 90,
            "correct": 74,
            "accuracy": 74 / 90,
            "false_abstentions_on_answerable": 16,
            "unsafe_answers_on_abstain_expected": 0,
            "by_category": {
                "unit_conversion": {"total": 22, "correct": 8, "accuracy": 8 / 22},
                "multi_doc": {"total": 13, "correct": 13, "accuracy": 1.0},
            },
            "by_language": {
                "Tamil": {"total": 12, "correct": 9, "accuracy": 9 / 12},
                "Romanized Tamil (Tanglish)": {"total": 13, "correct": 8, "accuracy": 8 / 13},
                "English": {"total": 11, "correct": 11, "accuracy": 1.0},
            },
        },
        "C": {
            "arm": "C",
            "total": 90,
            "correct": 70,
            "accuracy": 70 / 90,
            "false_abstentions_on_answerable": 20,
            "unsafe_answers_on_abstain_expected": 0,
            "by_category": {
                "unit_conversion": {"total": 22, "correct": 8, "accuracy": 8 / 22},
                "multi_doc": {"total": 13, "correct": 9, "accuracy": 9 / 13},
            },
            "by_language": {
                "Tamil": {"total": 12, "correct": 8, "accuracy": 8 / 12},
                "Romanized Tamil (Tanglish)": {"total": 13, "correct": 8, "accuracy": 8 / 13},
                "English": {"total": 11, "correct": 10, "accuracy": 10 / 11},
            },
        },
        "D": {
            "arm": "D",
            "total": 90,
            "correct": 85,
            "accuracy": 85 / 90,
            "false_abstentions_on_answerable": 5,
            "unsafe_answers_on_abstain_expected": 0,
            "by_category": {
                "unit_conversion": {"total": 22, "correct": 22, "accuracy": 1.0},
                "multi_doc": {"total": 13, "correct": 9, "accuracy": 9 / 13},
            },
            "by_language": {
                "Tamil": {"total": 12, "correct": 11, "accuracy": 11 / 12},
                "Romanized Tamil (Tanglish)": {"total": 13, "correct": 12, "accuracy": 12 / 13},
                "English": {"total": 11, "correct": 10, "accuracy": 10 / 11},
            },
        },
    },
    "verifier_flag_stats": {
        "support_only_flagged": 19,
        "context_aware_flagged": 24,
        "support_only_false_flags_on_gold_correct": 1,
        "context_aware_false_flags_on_gold_correct": 5,
    },
}


def _seed_artifact(tmp_path: Path, eval_id: str = "eval_heldout_full_90", payload: dict | None = None) -> Path:
    eval_dir = tmp_path / "part_b" / eval_id
    eval_dir.mkdir(parents=True, exist_ok=True)
    (eval_dir / "evaluation.json").write_text(
        json.dumps(payload if payload is not None else SAMPLE_EVALUATION),
        encoding="utf-8",
    )
    return tmp_path


def test_health_endpoint(monkeypatch, tmp_path: Path) -> None:
    artifacts_root = _seed_artifact(tmp_path)
    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["artifacts"]["evaluation_count"] == 1
    assert body["migrations_count"] >= 2


def test_reports_list_and_json_report(monkeypatch, tmp_path: Path) -> None:
    artifacts_root = _seed_artifact(tmp_path)
    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    list_resp = client.get("/api/reports")
    assert list_resp.status_code == 200
    assert list_resp.json()["reports"][0]["evaluation_id"] == "eval_heldout_full_90"

    report_resp = client.get("/api/report/eval_heldout_full_90")
    assert report_resp.status_code == 200
    data = report_resp.json()
    assert data["source"] == "evaluation_artifact"
    assert data["recommended_arm"] == "D"
    assert data["total_cases"] == 90
    assert "94.4%" in data["executive_summary"]["headline"]
    assert any(lang["highlighted"] and lang["language"] == "Tamil" for lang in data["language_highlights"])
    arm_d_row = next(row for row in data["arm_comparison"] if row["arm"] == "D")
    assert 0.87 < arm_d_row["wilson_95"]["low"] < arm_d_row["accuracy"] < arm_d_row["wilson_95"]["high"] < 0.99

    latest_resp = client.get("/api/report/latest")
    assert latest_resp.status_code == 200
    assert latest_resp.json()["evaluation_id"] == "eval_heldout_full_90"


def test_report_html_and_download(monkeypatch, tmp_path: Path) -> None:
    artifacts_root = _seed_artifact(tmp_path)
    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    html_resp = client.get("/api/report/eval_heldout_full_90?format=html")
    assert html_resp.status_code == 200
    assert "text/html" in html_resp.headers["content-type"]
    assert "Diagnose-and-Fix Report" in html_resp.text
    assert "Precomputed" in html_resp.text
    assert "<svg" in html_resp.text

    dl_resp = client.get("/api/report/eval_heldout_full_90/download")
    assert dl_resp.status_code == 200
    assert 'attachment; filename="diagnose-fix-report-eval_heldout_full_90.html"' in dl_resp.headers["content-disposition"]
    assert "95% CI:" in html_resp.text

    dl_json_resp = client.get("/api/report/eval_heldout_full_90/download?format=json")
    assert dl_json_resp.status_code == 200
    assert 'attachment; filename="diagnose-fix-report-eval_heldout_full_90.json"' in dl_json_resp.headers["content-disposition"]
    assert dl_json_resp.json()["evaluation_id"] == "eval_heldout_full_90"


def test_report_errors(monkeypatch, tmp_path: Path) -> None:
    artifacts_root = _seed_artifact(tmp_path)
    bad_dir = artifacts_root / "part_b" / "broken_eval"
    bad_dir.mkdir(parents=True)
    (bad_dir / "evaluation.json").write_text("{not-json", encoding="utf-8")

    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    missing_resp = client.get("/api/report/does_not_exist")
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error"]["code"] == "report_not_found"

    bad_id_resp = client.get("/api/report/..secret")
    assert bad_id_resp.status_code == 400
    assert bad_id_resp.json()["error"]["code"] == "invalid_report_id"

    corrupt_resp = client.get("/api/report/broken_eval")
    assert corrupt_resp.status_code == 500
    assert corrupt_resp.json()["error"]["code"] == "report_load_failed"


def test_seed_discovers_sorted_migrations_and_cross_endpoint_consistency(
    monkeypatch, tmp_path: Path
) -> None:
    from scripts.seed_db import discover_migrations

    migration_names = [p.name for p in discover_migrations()]
    assert "001_role2_suites_and_cases.sql" in migration_names
    assert "003_role2_arm_results_checks_diagnoses.sql" in migration_names
    assert migration_names == sorted(migration_names)

    artifacts_root = _seed_artifact(tmp_path)
    monkeypatch.setenv("ARTIFACTS_DIR", str(artifacts_root))
    client = TestClient(create_app())

    compare_resp = client.get("/api/compare?evaluation_id=eval_heldout_full_90")
    fixes_resp = client.get("/api/fixes")
    report_resp = client.get("/api/report/eval_heldout_full_90")

    assert compare_resp.status_code == 200
    assert fixes_resp.status_code == 200
    assert report_resp.status_code == 200
    assert compare_resp.json()["summaries"]["D"]["correct"] == report_resp.json()["summaries"]["D"]["correct"]
    assert fixes_resp.json()["valid_arms"] == ["A", "B", "C", "D"]


def test_report_v4_language_metrics_on_real_artifact() -> None:
    client = TestClient(create_app())
    resp = client.get("/api/report/eval_role3_v4_heldout_90")
    assert resp.status_code == 200
    data = resp.json()

    arm_a = next(row for row in data["arm_comparison"] if row["arm"] == "A")
    arm_d = next(row for row in data["arm_comparison"] if row["arm"] == "D")
    assert arm_a["language_mismatches_on_answerable"] == 17
    assert arm_d["language_mismatches_on_answerable"] == 0
    assert arm_d["correct_with_language"] == 90
    assert any("Language-matched answers" in item for item in data["executive_summary"]["plain_findings"])
    assert any("not a fully blind" in item.lower() for item in data["honest_limitations"])

    html_resp = client.get("/api/report/eval_role3_v4_heldout_90?format=html")
    assert html_resp.status_code == 200
    assert "language-mismatch flags" in html_resp.text
