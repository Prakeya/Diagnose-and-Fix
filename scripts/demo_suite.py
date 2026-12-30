"""Run a one-query-per-language demonstration and save a transcript."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rag.config import INDEX_DIR, QUERIES_PATH, ExperimentConfig  # noqa: E402
from rag.pipeline import RAGPipeline  # noqa: E402
from rag.utils import append_jsonl, read_jsonl, write_json  # noqa: E402

DEMO_QIDS = [
    "Q001",  # English
    "Q009",  # Hindi
    "Q016",  # Telugu
    "Q023",  # Kannada
    "Q030",  # Tamil
    "Q037",  # Romanized Tamil / Tanglish
    "Q044",  # Hinglish
    "Q006",  # English unanswerable (abstention demo)
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", default=str(QUERIES_PATH))
    parser.add_argument("--index-dir", default=str(INDEX_DIR))
    parser.add_argument("--save-dir", default=None)
    args = parser.parse_args()

    save_dir = Path(args.save_dir) if args.save_dir else (
        ROOT / "artifacts" / "demo_suite" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    )
    save_dir.mkdir(parents=True, exist_ok=True)
    all_queries = {q["qid"]: q for q in read_jsonl(args.queries)}
    selected = [all_queries[qid] for qid in DEMO_QIDS]

    pipeline = RAGPipeline.from_config(ExperimentConfig(), args.index_dir)
    write_json(save_dir / "config.json", pipeline.info())

    lines: list[str] = []
    for q in selected:
        record = pipeline.answer(
            q["query"],
            qid=q["qid"],
            language_label=q["language_label"],
            script=q["script"],
        )
        append_jsonl(save_dir / "answers.jsonl", record)
        top = record["retrieval"]["doc_hits"][0]
        block = [
            "=" * 100,
            f"{q['qid']} | {q['language_label']} | type={q['question_type']}",
            f"QUERY: {q['query']}",
            (
                f"TOP-1: {top['doc_id']} score={top['score']:.4f} | "
                f"context={record['retrieval']['context_doc_ids']}"
            ),
            f"ANSWER: {record['generation']['answer']}",
            (
                f"ABSTAIN: {record['generation']['abstain']} | "
                f"CITATIONS: {record['generation']['valid_citations']} | "
                f"total={record['timings']['total_ms'] / 1000:.1f}s"
            ),
            "=" * 100,
            "",
        ]
        text = "\n".join(block)
        print(text)
        lines.append(text)

    (save_dir / "transcript.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"Demo transcript saved to {save_dir / 'transcript.txt'}")


if __name__ == "__main__":
    main()
