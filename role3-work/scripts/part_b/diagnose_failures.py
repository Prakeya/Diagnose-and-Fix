"""Evidence-backed diagnosis of the six frozen baseline failures.

The same frozen model, prompt, decoding settings and verifier are used. Only
the context is intervened on:
  1. original retrieved context (baseline condition, replayed)
  2. gold-relevant documents only (oracle context)

Ground truth is used only to select the oracle documents and to evaluate the
already-known failures. It is never given to the model or verifier.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from diagnose_fix.verifier import VERIFIER_VERSION, build_verifier  # noqa: E402
from rag.config import DOCUMENTS_PATH, INDEX_DIR, ExperimentConfig  # noqa: E402
from rag.llm import LocalLLM  # noqa: E402
from rag.prompting import build_messages, parse_response  # noqa: E402
from rag.vector_store import FaissVectorStore  # noqa: E402
from rag.utils import (  # noqa: E402
    now_iso,
    read_jsonl,
    sha256_file,
    sha256_text,
    write_json,
)

BASELINE_DIR = ROOT / "artifacts" / "runs" / "baseline_bge_m3_qwen3_4b"
OUT_ROOT = ROOT / "artifacts" / "part_b"
FAILURE_QIDS = ["Q017", "Q030", "Q031", "Q036", "Q038", "Q043"]


def load_docs() -> tuple[dict[str, dict], dict[str, str]]:
    docs = read_jsonl(DOCUMENTS_PATH)
    store = FaissVectorStore.load(str(INDEX_DIR))
    parent_text = {}
    for chunk in store.chunks:
        parent_text.setdefault(chunk["doc_id"], chunk["parent_text"])
    return {d["doc_id"]: d for d in docs}, parent_text


def context_doc(
    doc: dict, parent_text: str, score: float = 1.0
) -> dict:
    return {
        "doc_id": doc["doc_id"],
        "doc_title": doc["title"],
        "category": doc["category"],
        "language": doc["language"],
        "text": parent_text,
        "metadata": doc["metadata"],
        "score": score,
        "doc_rank": 1,
    }


def original_context(
    answer_row: dict, docs: dict[str, dict], parent_text: dict[str, str]
) -> list[dict]:
    by_doc = {}
    for hit in answer_row["retrieval"]["chunk_hits"]:
        by_doc.setdefault(hit["doc_id"], hit["score"])
    result = []
    for rank, doc_id in enumerate(answer_row["retrieval"]["context_doc_ids"], start=1):
        item = context_doc(docs[doc_id], parent_text[doc_id], score=by_doc.get(doc_id, 0.0))
        item["doc_rank"] = rank
        result.append(item)
    return result


def oracle_context(
    relevant_ids: list[str], docs: dict[str, dict], parent_text: dict[str, str]
) -> list[dict]:
    result = []
    for rank, doc_id in enumerate(relevant_ids, start=1):
        item = context_doc(docs[doc_id], parent_text[doc_id], score=1.0)
        item["doc_rank"] = rank
        result.append(item)
    return result


def classify(original: dict, oracle: dict, gold_in_context: bool) -> dict:
    o_support = original["verifier"]["support"]["status"]
    o_scope = original["verifier"]["scope"]["status"]
    a_support = oracle["verifier"]["support"]["status"]
    a_scope = oracle["verifier"]["scope"]["status"]
    corrected = oracle["verifier"]["action"] == "accept"

    if not gold_in_context:
        stage = "retrieval"
        explanation = "Gold document was absent from the original context."
    elif corrected:
        stage = "context_use_or_distractor_sensitivity"
        explanation = (
            "With only gold documents the answer became verifier-accepted; the "
            "original context contained material that changed the answer."
        )
    elif a_support in {"contradictory", "insufficient", "unsupported"}:
        stage = "answer_support"
        explanation = (
            "Even with gold-only context the answer was not supported "
            f"(support={a_support}); this is consistent with an answer/unit/content "
            "error rather than retrieval."
        )
    elif o_scope in {"wrong_entity", "wrong_category", "wrong_attribute"}:
        stage = "question_scope"
        explanation = (
            "The answer was supported by some document but the question target "
            f"was not the document used (scope={o_scope})."
        )
    else:
        stage = "undetermined"
        explanation = "Interventions did not isolate a unique failure stage."

    return {
        "stage": stage,
        "explanation": explanation,
        "original_support": o_support,
        "oracle_support": a_support,
        "original_scope": o_scope,
        "oracle_scope": a_scope,
        "oracle_action": oracle["verifier"]["action"],
        "gold_in_original_context": gold_in_context,
        "oracle_corrected": corrected,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()

    docs_by_id, parent_text = load_docs()
    per_query = {
        r["qid"]: r
        for r in read_jsonl(BASELINE_DIR / "per_query_results.jsonl")
    }
    answers = {
        r["qid"]: r
        for r in read_jsonl(BASELINE_DIR / "answers.jsonl")
    }
    cfg = ExperimentConfig()
    llm = LocalLLM(cfg.llm)
    verifier = build_verifier("context_aware")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path(args.out_dir) if args.out_dir else OUT_ROOT / f"diagnosis_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    records = []

    for qid in FAILURE_QIDS:
        pq = per_query[qid]
        base = answers[qid]
        relevant_ids = pq["relevant_doc_ids"]
        gold_in_context = all(doc_id in pq["context_doc_ids"] for doc_id in relevant_ids)
        interventions = {
            "baseline_replay": original_context(base, docs_by_id, parent_text),
            "oracle_gold_only": oracle_context(relevant_ids, docs_by_id, parent_text),
        }
        runs = {}
        for name, ctx in interventions.items():
            system, user = build_messages(pq["query"], ctx)
            raw, meta = llm.generate(system, user)
            parsed = parse_response(raw)
            valid = [c for c in parsed["citations"] if c in {d["doc_id"] for d in ctx}]
            verifier_out = verifier.verify(
                question=pq["query"],
                answer=parsed["answer"],
                citations=valid,
                context_doc_ids=[d["doc_id"] for d in ctx],
                parse_ok=parsed["parse_ok"],
                raw_response=raw,
                qid=qid,
            )
            runs[name] = {
                "context_doc_ids": [d["doc_id"] for d in ctx],
                "prompt_sha256": sha256_text(system + "\n\n" + user),
                "raw_response": raw,
                "parse_ok": parsed["parse_ok"],
                "answer": parsed["answer"],
                "citations": parsed["citations"],
                "valid_citations": valid,
                "generation": meta,
                "verifier": verifier_out,
            }
            print(
                f"{qid} {name}: {parsed['answer'][:80]!r} | "
                f"{verifier_out['action']} support={verifier_out['support']['status']}"
            )
        diagnosis = classify(
            runs["baseline_replay"], runs["oracle_gold_only"], gold_in_context
        )
        records.append(
            {
                "qid": qid,
                "query": pq["query"],
                "gold_answer": pq["gold_answer"],
                "baseline_answer": pq["predicted_answer"],
                "baseline_correct": pq["correct"],
                "relevant_doc_ids": relevant_ids,
                "original_context_doc_ids": pq["context_doc_ids"],
                "runs": runs,
                "diagnosis": diagnosis,
            }
        )

    input_hashes = {
        "baseline_per_query_sha256": sha256_file(BASELINE_DIR / "per_query_results.jsonl"),
        "baseline_answers_sha256": sha256_file(BASELINE_DIR / "answers.jsonl"),
        "documents_sha256": sha256_file(DOCUMENTS_PATH),
    }
    write_json(
        out_dir / "diagnosis.json",
        {
            "created_at": now_iso(),
            "verifier_version": VERIFIER_VERSION,
            "model": llm.info(),
            "config": cfg.to_dict(),
            "input_hashes": input_hashes,
            "failure_qids": FAILURE_QIDS,
            "records": records,
            "used_ground_truth_in_model_or_verifier": False,
            "ground_truth_used_for": "oracle document selection and evaluation only",
        },
    )

    lines = [
        "# Baseline failure diagnosis (frozen model, context interventions)",
        "",
        f"- Created: {now_iso()}",
        f"- Verifier: `{VERIFIER_VERSION}`",
        f"- Model: `{llm.info().get('model_name')}` / `{llm.info().get('model_path')}`",
        "- Two interventions per failure: original retrieved context and gold-only context.",
        "- Same prompt, decoding settings, model and verifier in both conditions.",
        "- Ground truth was used only to choose oracle documents and to score known failures.",
        "",
        "| qid | original | oracle | stage | original support | oracle support |",
        "|---|---|---|---|---|---|",
    ]
    for record in records:
        d = record["diagnosis"]
        lines.append(
            f"| {record['qid']} | {record['baseline_answer']!r} | "
            f"{record['runs']['oracle_gold_only']['answer']!r} | {d['stage']} | "
            f"{d['original_support']} | {d['oracle_support']} |"
        )
    lines += [
        "",
        "## Interpretation",
        "",
    ]
    for record in records:
        d = record["diagnosis"]
        lines.append(f"- **{record['qid']}** — {d['explanation']}")
    lines += [
        "",
        "These are intervention-consistent diagnoses, not causal claims beyond the "
        "observed context conditions. The baseline records are preserved separately.",
        "",
    ]
    (out_dir / "diagnosis_report.md").write_text("\n".join(lines))
    print(f"Wrote {out_dir}")


if __name__ == "__main__":
    main()
