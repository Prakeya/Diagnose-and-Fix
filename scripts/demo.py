"""Interactive single-query demonstration with full trace logging."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rag.config import INDEX_DIR, ExperimentConfig  # noqa: E402
from rag.pipeline import RAGPipeline  # noqa: E402
from rag.utils import append_jsonl, write_json  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="Question to ask (any supported language/script)")
    parser.add_argument("--language", default="unspecified", help="Language label for logging")
    parser.add_argument("--index-dir", default=str(INDEX_DIR))
    parser.add_argument("--show-prompt", action="store_true")
    parser.add_argument("--save-dir", default=None)
    args = parser.parse_args()

    pipeline = RAGPipeline.from_config(ExperimentConfig(), args.index_dir)
    record = pipeline.answer(
        args.query,
        qid=None,
        language_label=args.language,
        script="unknown",
    )

    print("=" * 100)
    print(f"QUERY: {args.query}")
    print(f"LANGUAGE LABEL: {args.language}")
    print("=" * 100)
    print("\nRETRIEVED DOCUMENTS (deduplicated; chunk hits are logged in full):")
    for hit in record["retrieval"]["doc_hits"]:
        snippet = " ".join(hit["text"].split())[:280]
        print(
            f"  rank={hit['doc_rank']} score={hit['score']:.4f} "
            f"{hit['doc_id']} [{hit['language']}] {hit['doc_title']}"
        )
        print(f"    {snippet}...")
    print("\nCONTEXT DOCS SENT TO LLM:", record["retrieval"]["context_doc_ids"])
    if args.show_prompt:
        print("\n--- PROMPT ---")
        print(record["prompt"]["user"])
        print("--- END PROMPT ---")
    gen = record["generation"]
    print("\nANSWER:", gen["answer"])
    print("ABSTAIN:", gen["abstain"])
    print("CITATIONS:", gen["citations"])
    print("VALID CITATIONS (present in sent context):", gen["valid_citations"])
    print("PARSE OK:", gen["parse_ok"])
    print("REASON:", gen["reason"])
    print("\nTIMINGS:", record["timings"])

    save_dir = Path(args.save_dir) if args.save_dir else (
        ROOT / "artifacts" / "demo" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    )
    save_dir.mkdir(parents=True, exist_ok=True)
    append_jsonl(save_dir / "records.jsonl", record)
    write_json(save_dir / "config.json", record["models"])
    print(f"\nTrace saved to {save_dir / 'records.jsonl'}")


if __name__ == "__main__":
    main()
