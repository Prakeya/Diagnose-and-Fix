"""Run a frozen adversarial split through the unchanged RAG pipeline."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from rag.config import INDEX_DIR, RUNS_DIR, ExperimentConfig  # noqa: E402
from rag.pipeline import RAGPipeline  # noqa: E402
from rag.prompting import SYSTEM_PROMPT, USER_TEMPLATE  # noqa: E402
from rag.utils import (  # noqa: E402
    append_jsonl,
    now_iso,
    read_jsonl,
    sha256_file,
    sha256_text,
    write_json,
)

OUT_ROOT = ROOT / "artifacts" / "part_b"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--index-dir", default=str(INDEX_DIR))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    cases = read_jsonl(args.cases)
    if args.limit:
        cases = cases[: args.limit]
    run_dir = OUT_ROOT / args.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    answers_path = run_dir / "answers.jsonl"
    if answers_path.exists() and not args.resume:
        raise SystemExit(f"{answers_path} exists; use --resume or another run id")
    completed = set()
    if args.resume and answers_path.exists():
        completed = {r["qid"] for r in read_jsonl(answers_path)}
        print(f"Resuming with {len(completed)} completed cases")

    cfg = ExperimentConfig()
    load_start = time.perf_counter()
    pipeline = RAGPipeline.from_config(cfg, args.index_dir)
    load_seconds = time.perf_counter() - load_start
    print(f"Loaded pipeline in {load_seconds:.1f}s")

    write_json(
        run_dir / "run_config.json",
        {
            "run_id": args.run_id,
            "created_at": now_iso(),
            "cases_path": str(Path(args.cases).resolve()),
            "cases_sha256": sha256_file(args.cases),
            "num_cases": len(cases),
            "experiment": cfg.to_dict(),
            "prompt_sha256": sha256_text(SYSTEM_PROMPT + "\n" + USER_TEMPLATE),
            "environment": {
                "python": sys.version,
                "platform": platform.platform(),
                "cpu_count": os.cpu_count(),
            },
            "load_seconds": round(load_seconds, 2),
        },
    )

    pending = [c for c in cases if c["case_id"] not in completed]
    started = time.perf_counter()
    for i, case in enumerate(pending, start=1):
        record = pipeline.answer(
            case["question"],
            qid=case["case_id"],
            language_label=case["language_label"],
            script=case["script"],
        )
        record["case_snapshot"] = {
            "case_id": case["case_id"],
            "category": case["category"],
            "split": case["split"],
            "lang_tag": case["lang_tag"],
            "language_label": case["language_label"],
            "question": case["question"],
            "expected_behavior": case["expected_behavior"],
            "expected": case["expected"],
            "source_doc_ids": case["source_doc_ids"],
        }
        append_jsonl(answers_path, record)
        print(
            f"[{i}/{len(pending)}] {case['case_id']} {case['category']:<22} "
            f"{case['lang_tag']:<8} abstain={str(record['generation']['abstain']):<5} "
            f"cite={','.join(record['generation']['valid_citations']) or '-':<12} "
            f"{record['timings']['total_ms'] / 1000:.1f}s | "
            f"{record['generation']['answer'][:80]}"
        )

    summary = {
        "run_id": args.run_id,
        "cases": len(cases),
        "new_cases_this_invocation": len(pending),
        "wall_seconds": round(time.perf_counter() - started, 1),
        "answers_file": str(answers_path),
        "finished_at": now_iso(),
    }
    write_json(run_dir / "run_summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
