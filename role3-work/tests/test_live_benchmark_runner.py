"""Tests for live benchmark resumability, scoring and missing-resource errors."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts" / "part_b"))

from live_pipeline import LivePipeline  # noqa: E402
from rag.config import DOCUMENTS_PATH  # noqa: E402
from rag.prompting import ABSTAIN_PHRASE  # noqa: E402
from rag.utils import read_jsonl  # noqa: E402
import run_live_benchmark as runner  # noqa: E402

DOCS = read_jsonl(DOCUMENTS_PATH)


class _FakeRAG:
    def __init__(self, record):
        self.record = record
        self.parent_text_by_doc = {}
        self.calls = []

    def answer(self, question, **kwargs):
        self.calls.append((question, kwargs))
        return self.record


def _record(answer="12 months."):
    return {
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


def test_resumable_benchmark_saves_all_arms_and_skips_completed(tmp_path):
    cases = read_jsonl(ROOT / "data" / "part_b" / "dev_cases.jsonl")[:2]
    rag = _FakeRAG(_record())
    pipeline = LivePipeline(rag)
    run_id = "unit-resume"
    run_dir = tmp_path / run_id
    manifest = {
        "run_id": run_id,
        "cases": [],
        "semantic_version": "test",
        "verifier_version": "test",
    }
    first = runner.run_benchmark_loop(
        pipeline,
        cases,
        ["A"],
        run_id,
        run_dir,
        manifest,
        generation_mode="independent",
    )
    assert len(first) == 2
    assert len(rag.calls) == 2

    manifest2 = json.loads((run_dir / "run_manifest.json").read_text())
    second = runner.run_benchmark_loop(
        pipeline,
        cases,
        ["A", "B", "C", "D"],
        run_id,
        run_dir,
        manifest2,
        generation_mode="shared",
        resume=True,
    )
    assert len(second) == 8
    assert len(rag.calls) == 2  # A was skipped; B-D shared the live base answer
    records = runner.read_results(run_dir / "results.jsonl")
    assert {record["arm"] for record in records} == {"A", "B", "C", "D"}
    assert runner.pending_arm_keys(
        cases, ["A", "B", "C", "D"], runner.existing_result_map(records)
    ) == []

    manifest3 = json.loads((run_dir / "run_manifest.json").read_text())
    runner.run_benchmark_loop(
        pipeline,
        cases,
        ["A", "B", "C", "D"],
        run_id,
        run_dir,
        manifest3,
        generation_mode="shared",
        resume=True,
    )
    assert len(rag.calls) == 2
    summary = runner.summarize_records(records, cases, ["A", "B", "C", "D"])
    assert summary["expected_executions"] == 8
    assert summary["completed_ok"] == 8
    assert summary["unfinished_executions"] == 0
    for arm in "ABCD":
        assert summary["by_arm"][arm]["completed_ok"] == 2
    runner.write_reports(run_dir, json.loads((run_dir / "run_manifest.json").read_text()), summary)
    assert (run_dir / "summary.json").is_file()
    assert (run_dir / "report.md").is_file()


def test_benchmark_skips_failed_records_unless_retry_errors(tmp_path):
    cases = read_jsonl(ROOT / "data" / "part_b" / "dev_cases.jsonl")[:1]
    run_dir = tmp_path / "failed"
    run_dir.mkdir()
    failed = {
        "case_id": str(cases[0]["case_id"]),
        "arm": "A",
        "status": "error",
        "error": "simulated retrieval failure",
    }
    runner._append_result(run_dir / "results.jsonl", failed)
    records = runner.read_results(run_dir / "results.jsonl")
    existing = runner.existing_result_map(records)
    assert runner.pending_arm_keys(cases, ["A"], existing) == []
    assert runner.pending_arm_keys(cases, ["A"], existing, retry_errors=True) == [
        (str(cases[0]["case_id"]), "A")
    ]


def test_runner_reports_missing_index_as_blocked_manifest(tmp_path):
    out_root = tmp_path / "runs"
    run_id = "missing-index"
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "part_b" / "run_live_benchmark.py"),
        "--cases",
        str(ROOT / "data" / "part_b" / "dev_cases.jsonl"),
        "--run-id",
        run_id,
        "--out-root",
        str(out_root),
        "--index-dir",
        str(tmp_path / "does-not-exist"),
        "--embedding-model",
        str(tmp_path / "missing-embedding"),
        "--llm-model",
        str(tmp_path / "missing.gguf"),
        "--skip-model-hash",
        "--limit",
        "1",
    ]
    completed = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    assert completed.returncode == 2
    manifest = json.loads((out_root / run_id / "run_manifest.json").read_text())
    assert manifest["status"] == "blocked_error"
    assert "FAISS index" in manifest["error"]


def test_live_pipeline_from_config_missing_index_fails_cleanly(tmp_path):
    from dataclasses import replace
    from rag.config import ExperimentConfig, LLMConfig, EmbeddingConfig

    cfg = ExperimentConfig(
        embedding=EmbeddingConfig(model_path=str(tmp_path / "missing-embedding")),
        llm=LLMConfig(model_path=str(tmp_path / "missing.gguf")),
    )
    with pytest.raises(Exception):
        LivePipeline.from_config(cfg, str(tmp_path / "missing-index"))


def test_report_only_reads_saved_results(tmp_path):
    cases = read_jsonl(ROOT / "data" / "part_b" / "dev_cases.jsonl")[:1]
    pipeline = LivePipeline(_FakeRAG(_record()))
    run_id = "report-only"
    run_dir = tmp_path / run_id
    manifest = {
        "run_id": run_id,
        "cases": [],
        "semantic_version": "test",
        "verifier_version": "test",
    }
    runner.run_benchmark_loop(
        pipeline,
        cases,
        ["A"],
        run_id,
        run_dir,
        manifest,
        generation_mode="independent",
    )
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "part_b" / "run_live_benchmark.py"),
        "--cases",
        str(ROOT / "data" / "part_b" / "dev_cases.jsonl"),
        "--run-id",
        run_id,
        "--out-root",
        str(tmp_path),
        "--arms",
        "A",
        "--limit",
        "1",
        "--report-only",
    ]
    completed = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    assert (run_dir / "summary.json").is_file()
    assert "Live A/B/C/D Benchmark Report" in (run_dir / "report.md").read_text()


def test_benchmark_refuses_to_overwrite_existing_run_without_resume(tmp_path):
    out_root = tmp_path / "runs"
    run_dir = out_root / "existing"
    run_dir.mkdir(parents=True)
    (run_dir / "results.jsonl").write_text("{}\n")
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "part_b" / "run_live_benchmark.py"),
        "--cases",
        str(ROOT / "data" / "part_b" / "dev_cases.jsonl"),
        "--run-id",
        "existing",
        "--out-root",
        str(out_root),
        "--limit",
        "1",
    ]
    completed = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    assert completed.returncode != 0
    assert "pass --resume" in completed.stderr or "pass --resume" in completed.stdout


def test_hybrid_replay_script_marks_replay_and_does_not_generate(tmp_path):
    out_dir = tmp_path / "replay"
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "part_b" / "evaluate_hybrid_replay.py"),
        "--cases",
        str(ROOT / "data" / "part_b" / "dev_cases.jsonl"),
        "--answers",
        str(ROOT / "artifacts" / "part_b" / "part_b_dev_A_baseline" / "answers.jsonl"),
        "--out-dir",
        str(out_dir),
        "--run-id",
        "replay-test",
        "--semantic-policy",
        "off",
        "--limit",
        "1",
        "--skip-model-hash",
    ]
    completed = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr
    manifest = json.loads((out_dir / "run_manifest.json").read_text())
    assert manifest["replay_only"] is True
    assert manifest["generation_mode"] == "replay_frozen_live_answers"
    assert manifest["status"] == "complete"
    rows = runner.read_results(out_dir / "results.jsonl")
    assert len(rows) == 4
    assert {row["arm"] for row in rows} == {"A", "B", "C", "D"}
    assert all(row["execution"]["source"] == "replay_frozen_live_answers" for row in rows)
    report = (out_dir / "report.md").read_text()
    assert "Replay notice" in report
    assert "Hybrid Replay Report" in report
