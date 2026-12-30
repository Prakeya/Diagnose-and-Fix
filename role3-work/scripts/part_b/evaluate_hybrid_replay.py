"""Evaluate hybrid verification/repair on frozen live baseline answers.

This is an explicitly labeled replay: it does NOT run new RAG generation.
It applies the actual hybrid verifiers and repair engine (with the real local
Qwen semantic engine when enabled) to previously captured live answers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from diagnose_fix.repair import ExtractiveRepair  # noqa: E402
from diagnose_fix.semantic import SEMANTIC_VERSION  # noqa: E402
from diagnose_fix.verifier import (  # noqa: E402
    HYBRID_VERIFIER_VERSION,
    VERIFIER_VERSION,
    build_verifier,
)
from live_pipeline import LivePipeline  # noqa: E402
from rag.config import DOCUMENTS_PATH, LLMConfig  # noqa: E402
from rag.llm import LocalLLM  # noqa: E402
from rag.utils import now_iso, read_jsonl  # noqa: E402
from run_live_benchmark import (  # noqa: E402
    _make_record,
    summarize_records,
    write_reports,
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class _ReplayRAG:
    """Minimal adapter that only exposes the real LLM for semantic calls."""

    def __init__(self, llm: LocalLLM | None, documents: list[dict[str, Any]]):
        self.llm = llm
        self.parent_text_by_doc = {
            str(doc.get("doc_id")): str(doc.get("text") or "")
            for doc in documents
        }

    def info(self) -> dict[str, Any]:
        return {
            "mode": "replay_frozen_live_answers",
            "llm": self.llm.info() if self.llm is not None else None,
        }


def _select_cases(cases: list[dict[str, Any]], case_ids: list[str] | None, limit: int | None):
    selected = cases
    if case_ids:
        wanted = set(case_ids)
        selected = [c for c in selected if str(c.get("case_id")) in wanted]
    if limit is not None:
        selected = selected[:limit]
    return selected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", required=True)
    parser.add_argument("--answers", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--run-id", default="hybrid_replay")
    parser.add_argument("--llm-model", default=str(ROOT.parent / "models/llm/Qwen3-4B-Instruct-2507-Q4_K_M.gguf"))
    parser.add_argument("--semantic-policy", choices=["selective", "always", "off"], default="selective")
    parser.add_argument("--case-ids", nargs="*", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--skip-model-hash", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    cases_path = Path(args.cases)
    answers_path = Path(args.answers)
    llm_path = Path(args.llm_model).expanduser().resolve()
    if args.semantic_policy != "off" and not llm_path.is_file():
        raise SystemExit(f"LLM model file missing: {llm_path}")

    cases_all = read_jsonl(cases_path)
    cases = _select_cases(cases_all, args.case_ids, args.limit)
    answers = {str(row.get("qid")): row for row in read_jsonl(answers_path)}
    missing = [str(c.get("case_id")) for c in cases if str(c.get("case_id")) not in answers]
    if missing:
        raise SystemExit(f"Missing frozen baseline answers for: {missing[:10]}")

    documents = read_jsonl(DOCUMENTS_PATH)
    llm_cfg = LLMConfig(model_path=str(llm_path))
    llm = LocalLLM(llm_cfg) if args.semantic_policy != "off" else None
    rag = _ReplayRAG(llm, documents)

    pipeline = LivePipeline(
        rag,
        semantic_mode="hybrid" if args.semantic_policy != "off" else "deterministic",
        semantic_policy=args.semantic_policy,
    )
    det_support = build_verifier("support_only")
    det_context = build_verifier("context_aware")
    det_repair = ExtractiveRepair(det_context)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    records: list[dict[str, Any]] = []
    completed: set[tuple[str, str]] = set()
    if args.resume and results_path.is_file():
        for line in results_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            records.append(row)
            completed.add((str(row.get("case_id")), str(row.get("arm"))))
    arms = ["A", "B", "C", "D"]
    pending_count = sum(
        1 for case in cases for arm in arms
        if (str(case.get("case_id")), arm) not in completed
    )
    print(
        f"Starting hybrid replay run={args.run_id} cases={len(cases)} "
        f"semantic={args.semantic_policy} resume={args.resume} "
        f"existing_rows={len(records)} pending_executions={pending_count} "
        f"(no new generation)",
        flush=True,
    )
    started_all = time.perf_counter()
    with results_path.open("a" if args.resume else "w", encoding="utf-8") as handle:
        for index, case in enumerate(cases, start=1):
            case_id = str(case.get("case_id"))
            baseline = answers[case_id]
            for arm in arms:
                if (case_id, arm) in completed:
                    continue
                cpu_start = time.process_time()
                execution = pipeline.run_pipeline(
                    question=case["question"],
                    language=case.get("language_label"),
                    arm=arm,
                    baseline_record=baseline,
                )
                execution = dict(execution or {})
                execution["source"] = "replay_frozen_live_answers"
                execution.setdefault("status", "error")
                execution.setdefault("timestamp_utc", now_iso())
                if arm == "A":
                    timings = baseline.get("timings") if isinstance(baseline.get("timings"), dict) else {}
                    base_s = float(timings.get("total_ms", 0.0) or 0.0) / 1000.0
                    execution["pipeline_elapsed_s"] = round(base_s, 4)
                    execution["shared_baseline_s"] = 0.0
                record = _make_record(
                    args.run_id,
                    case,
                    arm,
                    execution,
                    det_support,
                    det_context,
                    det_repair,
                    cpu_start,
                    False,
                )
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                handle.flush()
                records.append(record)
            elapsed = time.perf_counter() - started_all
            print(
                f"[{index}/{len(cases)}] {case_id} elapsed={elapsed:.1f}s",
                flush=True,
            )

    summary = summarize_records(records, cases, arms)
    manifest = {
        "run_id": args.run_id,
        "created_at": now_iso(),
        "completed_at": now_iso(),
        "status": "complete",
        "generation_mode": "replay_frozen_live_answers",
        "replay_only": True,
        "note": (
            "No new RAG generation was run. Arms A-D were evaluated by the hybrid "
            "pipeline on frozen live baseline answers from --answers using the real "
            "local Qwen semantic engine (unless semantic_policy=off)."
        ),
        "cases": [
            {
                "path": str(cases_path),
                "sha256": _sha256_file(cases_path),
                "count": len(cases),
            }
        ],
        "baseline_answers": {
            "path": str(answers_path),
            "sha256": _sha256_file(answers_path),
        },
        "selected_case_ids": [str(c.get("case_id")) for c in cases],
        "arms": arms,
        "semantic_policy": args.semantic_policy,
        "semantic_version": SEMANTIC_VERSION,
        "verifier_version": VERIFIER_VERSION,
        "hybrid_verifier_version": HYBRID_VERIFIER_VERSION,
        "model_hashes": (
            None
            if args.skip_model_hash or args.semantic_policy == "off"
            else {"llm_model": _sha256_file(llm_path)}
        ),
        "versions": {
            "verifier_version": VERIFIER_VERSION,
            "hybrid_verifier_version": HYBRID_VERIFIER_VERSION,
            "semantic_version": SEMANTIC_VERSION,
        },
        "pipeline": pipeline.info(),
    }
    (out_dir / "run_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    write_reports(out_dir, manifest, summary)
    report_path = out_dir / "report.md"
    report = report_path.read_text(encoding="utf-8")
    report = report.replace(
        "# Live A/B/C/D Benchmark Report",
        "# Hybrid Replay Report (frozen live baseline answers)",
        1,
    )
    note = (
        "\n> **Replay notice:** This is an offline replay of arms A-D on frozen live "
        "baseline answers. No new RAG generation was performed. Semantic calls, when "
        "enabled, use the actual local Qwen engine. Do not report these rows as new "
        "live generations.\n"
    )
    lines = report.splitlines()
    report = "\n".join(lines[:2] + [note] + lines[2:]) + "\n"
    report_path.write_text(report, encoding="utf-8")
    print(
        f"Finished replay status=complete rows={len(records)} "
        f"elapsed={time.perf_counter() - started_all:.1f}s",
        flush=True,
    )


if __name__ == "__main__":
    main()
