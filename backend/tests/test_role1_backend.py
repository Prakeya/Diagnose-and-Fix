"""Tests for Role 1 endpoints: POST /api/query, query jobs, GET/POST /api/runs.

The real pipeline needs the GGUF/bge-m3 models, so a fake ``run_pipeline`` is
injected into the live service. The fake records calls so tests can check the
single worker, the cache and the inputs passed through.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.services import live_service
from backend.app.services.live_service import LiveService, sanitize_text, set_live_service


class FakePipeline:
    def __init__(self, delay: float = 0.0, fail_on: str | None = None):
        self.calls: list[dict] = []
        self.delay = delay
        self.fail_on = fail_on
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()

    def __call__(self, question, language=None, arm="A", fixes=None, on_stage=None):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            self.calls.append({"question": question, "language": language, "arm": arm, "fixes": fixes})
            if on_stage:
                on_stage("retrieving_generating")
            time.sleep(self.delay)
            if on_stage and arm != "A":
                on_stage("verifying")
            if on_stage:
                on_stage("complete")
            if self.fail_on and self.fail_on in question:
                return {
                    "status": "error",
                    "source": "live",
                    "question": question,
                    "language": language,
                    "arm": arm,
                    "answer": "",
                    "repaired_answer": "",
                    "abstained": False,
                    "verifier_action": "error",
                    "verifier_reason": "RuntimeError: boom",
                    "retrieved_doc_ids": [],
                    "retrieved_documents": [],
                    "citations": [],
                    "latency_s": 0.01,
                    "repair_changed": False,
                    "repair_reason": "pipeline_error",
                    "verifier_details": None,
                }
            return {
                "status": "ok",
                "source": "live",
                "question": question,
                "language": language,
                "arm": arm,
                "answer": "9 நாட்கள்",
                "repaired_answer": "9 நாட்கள்",
                "abstained": False,
                "verifier_action": "not_checked" if arm == "A" else "pass",
                "verifier_reason": "" if arm == "A" else "action=accept",
                "retrieved_doc_ids": ["DOC-E01", "DOC-E01-TA"],
                "retrieved_documents": [{"doc_id": "DOC-E01", "text": "VoltEdge X200 ..."}],
                "citations": ["DOC-E01"],
                "latency_s": 28.1,
                "repair_changed": False,
                "repair_reason": "not_applicable",
                "verifier_details": None if arm == "A" else {"action": "accept", "flagged": False},
            }
        finally:
            with self.lock:
                self.active -= 1


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("LIVE_PERSIST", "0")
    pipeline = FakePipeline()
    set_live_service(LiveService(runner=pipeline, persist=False))
    yield pipeline
    set_live_service(None)


@pytest.fixture
def client(fake):
    return TestClient(create_app())


def _wait_job(client: TestClient, job_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/query/jobs/{job_id}").json()
        if body["status"] in {"done", "error"}:
            return body
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def _wait_run(client: TestClient, run_id: str, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/runs/{run_id}").json()
        if body["status"] in {"done", "error", "cancelled"}:
            return body
        time.sleep(0.02)
    raise AssertionError("run did not finish")


# -- POST /api/query --------------------------------------------------------


def test_query_tamil_returns_live_answer_with_citation(client, fake) -> None:
    resp = client.post(
        "/api/query",
        json={"question": "VoltEdge X200 ஸ்மார்ட்போனின் திருப்பி அனுப்பும் காலம் என்ன?", "language": "Tamil", "arm": "d"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["source"] == "live"
    assert body["arm"] == "D"
    assert body["language"] == "Tamil"
    assert body["citations"] == ["DOC-E01"]
    assert body["repaired_answer"] == "9 நாட்கள்"
    assert body["cache_hit"] is False
    assert body["run_id"].startswith("live_query_")
    assert fake.calls[0]["arm"] == "D"
    assert fake.calls[0]["fixes"] is None


def test_query_validation_errors(client, fake) -> None:
    r = client.post("/api/query", json={"question": "   "})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"

    r = client.post("/api/query", json={"arm": "A"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"

    r = client.post("/api/query", json={"question": "x", "arm": "e"})
    assert r.status_code == 400
    assert r.json()["error"] == {"code": "invalid_arm", "message": "Invalid arm 'E'. Choose one of A, B, C or D."}

    r = client.post("/api/query", json={"question": "x", "fixes": ["unit_repair"]})
    assert r.status_code == 501 and r.json()["error"]["code"] == "custom_fixes_not_supported"

    r = client.post("/api/query", json={"question": "x" * 2001})
    assert r.status_code == 400 and r.json()["error"]["code"] == "question_too_long"

    r = client.post("/api/query", content=b"not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 400

    assert fake.calls == []  # nothing reached the pipeline


def test_query_fixes_empty_list_is_accepted(client, fake) -> None:
    r = client.post("/api/query", json={"question": "What is the return period?", "fixes": []})
    assert r.status_code == 200


def test_query_pipeline_error_maps_to_500_with_live_dict(client, fake) -> None:
    fake.fail_on = "explode"
    r = client.post("/api/query", json={"question": "please explode"})
    assert r.status_code == 500
    body = r.json()
    assert body["status"] == "error"
    assert body["verifier_action"] == "error"
    assert body["repair_reason"] == "pipeline_error"


def test_query_cache_returns_same_answer_without_rerunning(client, fake) -> None:
    q = {"question": "PixelView 32 Monitor return period evlo naal?", "language": "Tanglish", "arm": "C"}
    first = client.post("/api/query", json=q).json()
    # Extra whitespace still hits the cache.
    second = client.post("/api/query", json={**q, "question": "  PixelView 32  Monitor return period evlo naal? "}).json()
    assert len(fake.calls) == 1
    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert second["repaired_answer"] == first["repaired_answer"]

    # Different arm is a different cache entry.
    client.post("/api/query", json={**q, "arm": "D"})
    assert len(fake.calls) == 2


def test_query_error_results_are_not_cached(client, fake) -> None:
    fake.fail_on = "explode"
    client.post("/api/query", json={"question": "explode now"})
    client.post("/api/query", json={"question": "explode now"})
    assert len(fake.calls) == 2


def test_pipeline_not_initialized_maps_to_503(monkeypatch) -> None:
    service = LiveService(persist=False)

    def broken_loader():
        raise live_service.LiveServiceError(503, "pipeline_not_initialized", "Pipeline is not initialized.")

    monkeypatch.setattr(service, "_load_runner", broken_loader)
    set_live_service(service)
    try:
        r = TestClient(create_app()).post("/api/query", json={"question": "hello"})
        assert r.status_code == 503
        assert r.json()["error"]["code"] == "pipeline_not_initialized"
    finally:
        set_live_service(None)


# -- Input safety -----------------------------------------------------------


def test_sanitize_keeps_indic_text_and_joiners() -> None:
    tamil = "வாரண்டி எத்தனை ஆண்டுகள்?"
    assert sanitize_text(tamil) == tamil
    kannada_with_zwj = "ಕ\u200dನ್ನಡ"
    assert sanitize_text(kannada_with_zwj) == kannada_with_zwj
    mixed = "\ufeffNimbusBook 14 laptop warranty\x00 எத்தனை\u200b years?"
    assert sanitize_text(mixed) == "NimbusBook 14 laptop warranty  எத்தனை years?"


def test_mixed_script_question_reaches_pipeline_unchanged(client, fake) -> None:
    q = "NimbusBook 14 laptop-ku warranty எத்தனை years?"
    client.post("/api/query", json={"question": q})
    assert fake.calls[0]["question"] == q


# -- Async jobs and the single worker ---------------------------------------


def test_query_job_reports_stages_and_result(client, fake) -> None:
    fake.delay = 0.2
    r = client.post("/api/query/jobs", json={"question": "How many years of warranty?", "arm": "B"})
    assert r.status_code == 202
    job = r.json()
    assert job["status"] in {"queued", "running"}
    done = _wait_job(client, job["job_id"])
    assert done["status"] == "done"
    assert done["stage"] == "complete"
    assert done["result"]["verifier_action"] == "pass"

    again = client.post("/api/query/jobs", json={"question": "How many years of warranty?", "arm": "B"})
    assert again.status_code == 200
    assert again.json()["status"] == "done"
    assert again.json()["result"]["cache_hit"] is True


def test_unknown_job_is_404(client) -> None:
    r = client.get("/api/query/jobs/q_missing")
    assert r.status_code == 404 and r.json()["error"]["code"] == "job_not_found"


def test_single_worker_runs_one_generation_at_a_time(client, fake) -> None:
    fake.delay = 0.05
    job_ids = [
        client.post("/api/query/jobs", json={"question": f"question {i}"}).json()["job_id"]
        for i in range(4)
    ]
    for job_id in job_ids:
        assert _wait_job(client, job_id)["status"] == "done"
    assert fake.max_active == 1
    assert len(fake.calls) == 4


def test_status_endpoint(client) -> None:
    body = client.get("/api/query/status").json()
    assert body["pipeline_loaded"] is True
    assert body["live_ready"] is True
    assert body["setup_hint"] is None
    assert body["semantic_mode"] == "hybrid"
    assert len(body["config_hash"]) == 64


def test_status_reports_friendly_setup_hint_in_lightweight_mode(monkeypatch) -> None:
    service = LiveService(persist=False)
    monkeypatch.setattr(
        live_service,
        "check_live_readiness",
        lambda: {
            "live_ready": False,
            "missing_packages": ["faiss", "llama_cpp"],
            "missing_models": ["models/bge-m3"],
            "setup_hint": "Live LLM inference is off in lightweight mode.",
        },
    )
    set_live_service(service)
    try:
        body = TestClient(create_app()).get("/api/query/status").json()
        assert body["pipeline_loaded"] is False
        assert body["live_ready"] is False
        assert "faiss" in body["missing_packages"]
        assert "lightweight mode" in body["setup_hint"]
    finally:
        set_live_service(None)


# -- Runs -------------------------------------------------------------------


def _seed_suite(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    (data / "part_b").mkdir(parents=True)
    rows = [
        {"case_id": "ADV-1", "question": "Q one?", "language_label": "Tamil", "expected": {"kind": "answer", "value": "SECRET"}},
        {"case_id": "ADV-2", "question": "Q two?", "language_label": "English", "expected": {"kind": "abstain"}},
        {"case_id": "ADV-3", "question": "Q three?", "language_label": "Hindi", "expected": {"kind": "abstain"}},
    ]
    (data / "part_b" / "dev_cases.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
    )
    return data


def test_suite_run_progresses_and_never_sends_ground_truth(monkeypatch, tmp_path, client, fake) -> None:
    monkeypatch.setenv("DATA_DIR", str(_seed_suite(tmp_path)))
    r = client.post("/api/runs", json={"suite_id": "adversarial_dev_30", "arm": "c"})
    assert r.status_code == 202
    run = r.json()
    assert run["total_cases"] == 3 and run["arm"] == "C" and run["source"] == "live"

    done = _wait_run(client, run["run_id"])
    assert done["status"] == "done"
    assert done["completed_cases"] == 3
    assert done["progress"] == 1.0
    assert [a["case_id"] for a in done["answers"]] == ["ADV-1", "ADV-2", "ADV-3"]
    assert done["counts"]["ok"] == 3
    assert [c["language"] for c in fake.calls] == ["Tamil", "English", "Hindi"]
    assert all("SECRET" not in json.dumps(c) for c in fake.calls)

    listed = client.get("/api/runs").json()
    assert any(lr["run_id"] == run["run_id"] for lr in listed["live_runs"])


def test_suite_run_limit_and_cache_reuse(monkeypatch, tmp_path, client, fake) -> None:
    monkeypatch.setenv("DATA_DIR", str(_seed_suite(tmp_path)))
    first = client.post("/api/runs", json={"suite_id": "adversarial_dev_30", "limit": 2}).json()
    assert first["total_cases"] == 2
    _wait_run(client, first["run_id"])
    second = client.post("/api/runs", json={"suite_id": "adversarial_dev_30", "limit": 2}).json()
    done = _wait_run(client, second["run_id"])
    assert done["counts"]["cache_hits"] == 2
    assert len(fake.calls) == 2


def test_suite_run_cancel(monkeypatch, tmp_path, client, fake) -> None:
    monkeypatch.setenv("DATA_DIR", str(_seed_suite(tmp_path)))
    fake.delay = 0.2
    run = client.post("/api/runs", json={"suite_id": "adversarial_dev_30"}).json()
    time.sleep(0.05)
    client.post(f"/api/runs/{run['run_id']}/cancel")
    done = _wait_run(client, run["run_id"])
    assert done["status"] == "cancelled"
    assert done["completed_cases"] < 3


def test_live_query_jumps_ahead_of_suite_cases(monkeypatch, tmp_path, client, fake) -> None:
    monkeypatch.setenv("DATA_DIR", str(_seed_suite(tmp_path)))
    fake.delay = 0.1
    run = client.post("/api/runs", json={"suite_id": "adversarial_dev_30"}).json()
    time.sleep(0.03)  # first case is running
    job = client.post("/api/query/jobs", json={"question": "urgent live question"}).json()
    _wait_job(client, job["job_id"])
    _wait_run(client, run["run_id"])
    order = [c["question"] for c in fake.calls]
    assert order.index("urgent live question") < order.index("Q three?")


def test_suite_run_errors(client, monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("DATA_DIR", str(_seed_suite(tmp_path)))
    r = client.post("/api/runs", json={"suite_id": "nope"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_suite"
    r = client.post("/api/runs", json={"suite_id": "baseline_50"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "suite_not_available"
    r = client.post("/api/runs", json={"suite_id": "adversarial_dev_30", "arm": "Z"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_arm"
    r = client.post("/api/runs", json={"suite_id": "adversarial_dev_30", "limit": 0})
    assert r.status_code == 400
    r = client.post("/api/runs", json={"suite_id": "adversarial_dev_30", "fixes": ["x"]})
    assert r.status_code == 501
    r = client.get("/api/runs/live_missing")
    assert r.status_code == 404 and r.json()["error"]["code"] == "run_not_found"


def test_get_runs_lists_artifact_runs_per_contract(monkeypatch, tmp_path, client) -> None:
    run_dir = tmp_path / "part_b" / "part_b_dev_A_baseline"
    run_dir.mkdir(parents=True)
    (run_dir / "run_config.json").write_text(json.dumps({
        "run_id": "part_b_dev_A_baseline",
        "created_at": "2026-12-12T08:15:55+00:00",
        "cases_path": "data/part_b/dev_cases.jsonl",
        "cases_sha256": "abc",
        "num_cases": 30,
        "experiment": {"experiment_name": "baseline_bge_m3_qwen3_4b"},
        "prompt_sha256": "def",
        "environment": {"python": "3.11", "platform": "Linux", "cpu_count": 16},
        "load_seconds": 5.8,
    }), encoding="utf-8")
    (run_dir / "run_summary.json").write_text(json.dumps({
        "run_id": "part_b_dev_A_baseline",
        "cases": 30,
        "new_cases_this_invocation": 20,
        "wall_seconds": 589.0,
        "answers_file": "artifacts/part_b/part_b_dev_A_baseline/answers.jsonl",
        "finished_at": "2026-12-12T08:25:44+00:00",
    }), encoding="utf-8")
    (run_dir / "answers.jsonl").write_text("", encoding="utf-8")
    # Evaluation dirs (no run files) must be skipped.
    (tmp_path / "part_b" / "eval_x").mkdir()
    (tmp_path / "part_b" / "eval_x" / "evaluation.json").write_text("{}", encoding="utf-8")

    monkeypatch.setenv("ARTIFACTS_DIR", str(tmp_path))
    body = client.get("/api/runs").json()
    assert [r["run_id"] for r in body["runs"]] == ["part_b_dev_A_baseline"]
    run = body["runs"][0]
    assert run["num_cases"] == 30
    assert run["wall_seconds"] == 589.0
    assert "status" not in run  # contract: never fabricate a status
    assert "cases" not in run


def test_get_runs_corrupt_artifact_returns_500(monkeypatch, tmp_path, client) -> None:
    run_dir = tmp_path / "part_b" / "broken"
    run_dir.mkdir(parents=True)
    for name in ("run_config.json", "run_summary.json", "answers.jsonl"):
        (run_dir / name).write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("ARTIFACTS_DIR", str(tmp_path))
    r = client.get("/api/runs")
    assert r.status_code == 500 and r.json()["error"]["code"] == "runs_load_failed"
