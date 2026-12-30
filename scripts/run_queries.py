"""Run the RAG pipeline over the benchmark queries and log every step.

Ground-truth fields are deliberately NOT passed into the pipeline. Only the
query text, qid and language metadata are supplied to RAGPipeline.answer().
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import os
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rag.config import (  # noqa: E402
    DOCUMENTS_PATH,
    INDEX_DIR,
    QUERIES_PATH,
    RUNS_DIR,
    ExperimentConfig,
)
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


def package_version(name: str) -> str:
    try:
        return md.version(name)
    except md.PackageNotFoundError:
        return "unknown"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", default=str(QUERIES_PATH))
    parser.add_argument("--index-dir", default=str(INDEX_DIR))
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--qids", default=None, help="Comma-separated qids to run")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    queries = read_jsonl(args.queries)
    if args.qids:
        wanted = {q.strip() for q in args.qids.split(",") if q.strip()}
        queries = [q for q in queries if q["qid"] in wanted]
        if len(queries) != len(wanted):
            raise SystemExit("One or more requested qids were not found")
    if args.limit:
        queries = queries[: args.limit]

    run_id = args.run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    answers_path = run_dir / "answers.jsonl"

    if answers_path.exists() and not args.resume:
        raise SystemExit(
            f"{answers_path} already exists. Use --resume or choose another --run-id."
        )

    completed: set[str] = set()
    if args.resume and answers_path.exists():
        completed = {r["qid"] for r in read_jsonl(answers_path)}
        print(f"Resuming: {len(completed)} queries already completed")

    cfg = ExperimentConfig()
    load_start = time.perf_counter()
    pipeline = RAGPipeline.from_config(cfg, args.index_dir)
    load_seconds = time.perf_counter() - load_start

    model_files: dict[str, dict[str, object]] = {}
    for label, path in {
        "generator_gguf": cfg.llm.model_path,
        "embedding_weights": str(Path(cfg.embedding.model_path) / "pytorch_model.bin"),
    }.items():
        file_path = Path(path)
        if file_path.exists():
            model_files[label] = {
                "path": str(file_path.resolve()),
                "bytes": file_path.stat().st_size,
                "sha256": sha256_file(file_path),
            }
        else:
            model_files[label] = {"path": str(file_path.resolve()), "error": "missing"}

    config_record = {
        "run_id": run_id,
        "created_at": now_iso(),
        "experiment": cfg.to_dict(),
        "pipeline_models": pipeline.info(),
        "model_files": model_files,
        "prompts": {
            "system": SYSTEM_PROMPT,
            "user_template": USER_TEMPLATE,
            "system_sha256": sha256_text(SYSTEM_PROMPT),
        },
        "datasets": {
            "documents_path": str(Path(DOCUMENTS_PATH).resolve()),
            "documents_sha256": sha256_file(DOCUMENTS_PATH),
            "queries_path": str(Path(args.queries).resolve()),
            "queries_sha256": sha256_file(args.queries),
            "num_queries_requested": len(queries),
        },
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "torch": package_version("torch"),
            "sentence-transformers": package_version("sentence-transformers"),
            "faiss-cpu": package_version("faiss-cpu"),
            "llama-cpp-python": package_version("llama-cpp-python"),
            "numpy": package_version("numpy"),
            "huggingface-hub": package_version("huggingface-hub"),
        },
        "load_seconds": round(load_seconds, 2),
    }
    write_json(run_dir / "run_config.json", config_record)
    print(f"Run directory: {run_dir}")
    print(f"Pipeline loaded in {load_seconds:.1f}s")

    pending = [q for q in queries if q["qid"] not in completed]
    started = time.perf_counter()
    for i, q in enumerate(pending, start=1):
        record = pipeline.answer(
            q["query"],
            qid=q["qid"],
            language_label=q["language_label"],
            script=q["script"],
        )
        append_jsonl(answers_path, record)
        cited = ",".join(record["generation"]["valid_citations"]) or "-"
        print(
            f"[{i}/{len(pending)}] {q['qid']} {q['lang_tag']:<7} "
            f"abstain={str(record['generation']['abstain']):<5} "
            f"cite={cited:<12} {record['timings']['total_ms'] / 1000:.1f}s "
            f"| {record['generation']['answer'][:90]}"
        )

    summary = {
        "run_id": run_id,
        "completed_queries": len(queries),
        "new_queries_this_invocation": len(pending),
        "wall_seconds": round(time.perf_counter() - started, 1),
        "answers_file": str(answers_path),
        "finished_at": now_iso(),
    }
    write_json(run_dir / "run_summary.json", summary)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
