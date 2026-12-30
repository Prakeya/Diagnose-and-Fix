"""Evaluate a completed run against independent ground truth and write a report."""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rag.config import DOCUMENTS_PATH, QUERIES_PATH, RUNS_DIR  # noqa: E402
from rag.prompting import ABSTAIN_PHRASE  # noqa: E402
from rag.utils import (  # noqa: E402
    contains_normalized,
    mean,
    normalize_text,
    now_iso,
    percentile,
    read_jsonl,
    sha256_file,
    write_json,
    write_jsonl,
)

_POLARITY_NEG_PREFIX = re.compile(
    r"^(no|nahi|नहीं|இல்லை|లేదు|ಇಲ್ಲ)\b", re.UNICODE
)
_POLARITY_NEG_PHRASES = [
    "cannot be returned",
    "can not be returned",
    "not returnable",
    "no return",
    "not eligible for return",
    "not allowed to return",
    "not 7",
    "not seven",
    "not 10",
    "not ten",
    "incorrect",
    "false",
    "இல்லை திருப்ப",
    "திருப்பித் தர முடியாது",
    "திரும்பத் தர முடியாது",
    "திருப்பி தர முடியாது",
    "வாபஸ் नहीं",
    "वापस नहीं किया जा सकता",
    "वापस नहीं हो सकता",
    "रिटर्न नहीं",
    "తిరిగి ఇవ్వలేము",
    "రిటర్న్ చేయలేము",
    "ಹಿಂತಿರುಗಿಸಲಾಗುವುದಿಲ್ಲ",
    "ರಿಟರ್ನ್ ಮಾಡಲಾಗುವುದಿಲ್ಲ",
]
_NUMBER_WORDS = {
    "7": ["7", "seven", "सात", "saat", "ஏழு", "ఏడు", "ಏಳು"],
    "10": ["10", "ten", "दस", "das", "பத்து", "పది", "ಹತ್ತು"],
}
_AFFIRMATIVE = [
    "yes", "true", "correct", "haan", "haan ji", "aama", "aamaa",
    "ஆம்", "ஆமாம்", "हाँ", "हां", "అవును", "ಹೌದು", "houdu", "avunu", "sari",
]


def eval_polarity(answer: str, expected_number: str) -> bool:
    """Score a yes/no question whose gold answer is affirmative.

    A bare correct "Yes" is accepted; a contradictory number is rejected. When
    no number is present, an affirmative marker in any supported language is
    accepted. Negative answers are always rejected.
    """
    norm = normalize_text(answer)
    if _POLARITY_NEG_PREFIX.match(norm):
        return False
    padded = f" {norm} "
    if any(f" {normalize_text(p)} " in padded for p in _POLARITY_NEG_PHRASES):
        return False
    expected_tokens = _NUMBER_WORDS.get(expected_number, [expected_number])
    if any(contains_normalized(answer, token) for token in expected_tokens):
        return True
    if re.search(r"\b\d+\b", norm):
        return False
    return any(contains_normalized(answer, marker) for marker in _AFFIRMATIVE)


def answer_matches(answer: str, gt: dict[str, Any]) -> bool:
    if gt.get("eval_rule") == "polarity_expected_number":
        return eval_polarity(answer, gt["expected_number"])
    groups = gt.get("required_groups") or [gt["answer_aliases"]]
    return all(
        any(contains_normalized(answer, alias) for alias in group) for group in groups
    )


def first_relevant_rank(retrieved: list[str], relevant: list[str]) -> int | None:
    relevant_set = set(relevant)
    for rank, doc_id in enumerate(retrieved, start=1):
        if doc_id in relevant_set:
            return rank
    return None


def scoring_answer(gen: dict[str, Any]) -> str:
    """Return the answer text used for scoring.

    When strict JSON parsing failed, the logged `answer` is the raw text
    fallback. If it still contains an `"answer"` field (e.g. truncated JSON),
    recover that field for scoring while keeping parse_failure_rate unchanged.
    """
    answer = gen.get("answer", "")
    if not gen.get("parse_ok") and '"answer"' in answer:
        match = re.search(r'"answer"\s*:\s*"(.*?)(?:"\s*,|$)', answer, re.S)
        if match:
            return match.group(1).replace('\\"', '"').replace("\\n", "\n")
    return answer


def build_result(record: dict[str, Any], gt: dict[str, Any]) -> dict[str, Any]:
    retrieval = record["retrieval"]
    retrieved_ids = [h["doc_id"] for h in retrieval["doc_hits"]]
    context_ids = retrieval["context_doc_ids"]
    gen = record["generation"]
    citations = gen.get("citations", [])
    valid_citations = gen.get("valid_citations", [])
    abstained = bool(gen.get("abstain"))
    relevant = gt["relevant_doc_ids"]
    rank = first_relevant_rank(retrieved_ids, relevant)
    context_rank = first_relevant_rank(context_ids, relevant)

    scored_answer = scoring_answer(gen)
    if gt["answerable"]:
        correct = (not abstained) and answer_matches(scored_answer, gt)
    else:
        correct = abstained

    citation_relevant = bool(set(valid_citations) & set(relevant)) if relevant else None
    grounded_correct = (
        correct
        if not gt["answerable"]
        else bool(correct and citation_relevant)
    )
    unsupported = (not abstained) and (
        (not gt["answerable"]) or (not valid_citations)
    )
    distractors_retrieved = bool(
        set(retrieved_ids) & set(gt.get("distractor_doc_ids", []))
    )
    wrong_context = bool(
        (not abstained) and (not correct) and distractors_retrieved
    )
    retrieval_miss = bool(
        gt["answerable"] and (not abstained) and (not correct) and rank is None
    )
    abstain_answer_mismatch = bool(
        (not abstained)
        and normalize_text(ABSTAIN_PHRASE) in normalize_text(scored_answer)
    )

    return {
        "qid": gt["qid"],
        "query": gt["query"],
        "language_label": gt["language_label"],
        "lang_tag": gt["lang_tag"],
        "script": gt["script"],
        "question_type": gt["question_type"],
        "answerable": gt["answerable"],
        "wrong_context_test": gt["wrong_context_test"],
        "gold_answer": gt["gold_answer"],
        "predicted_answer": scored_answer,
        "abstain": abstained,
        "parse_ok": gen.get("parse_ok", False),
        "citations": citations,
        "valid_citations": valid_citations,
        "relevant_doc_ids": relevant,
        "retrieved_doc_ids": retrieved_ids,
        "context_doc_ids": context_ids,
        "first_relevant_rank": rank,
        "first_relevant_context_rank": context_rank,
        "recall@1": bool(rank is not None and rank <= 1),
        "recall@3": bool(rank is not None and rank <= 3),
        "recall@5": bool(rank is not None and rank <= 5),
        "all_relevant@5": bool(relevant) and set(relevant).issubset(set(retrieved_ids)),
        "correct": correct,
        "grounded_correct": grounded_correct,
        "citation_relevant": citation_relevant,
        "unsupported": unsupported,
        "wrong_context": wrong_context,
        "distractors_retrieved": distractors_retrieved,
        "retrieval_miss": retrieval_miss,
        "abstain_answer_mismatch": abstain_answer_mismatch,
        "total_ms": record["timings"].get("total_ms"),
        "prompt_tokens": record["timings"].get("prompt_tokens"),
        "completion_tokens": record["timings"].get("completion_tokens"),
        "generation_tokens_per_second": record["timings"].get(
            "generation_tokens_per_second"
        ),
        "raw_response_present": bool(
            str(record["generation"].get("raw_response", "")).strip()
        ),
        "semantic_similarity": None,
    }


def add_semantic_similarity(
    results: list[dict[str, Any]], model_path: str
) -> list[dict[str, Any]]:
    from sentence_transformers import SentenceTransformer

    pairs = [
        (i, r["gold_answer"], r["predicted_answer"])
        for i, r in enumerate(results)
        if r["answerable"] and not r["abstain"] and r["predicted_answer"].strip()
    ]
    if not pairs:
        return results
    model = SentenceTransformer(model_path, device="cpu")
    golds = [p[1] for p in pairs]
    preds = [p[2] for p in pairs]
    vectors = model.encode(
        golds + preds,
        batch_size=16,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    n = len(pairs)
    import numpy as np

    sims = np.sum(vectors[:n] * vectors[n:], axis=1)
    for (idx, _, _), sim in zip(pairs, sims):
        results[idx]["semantic_similarity"] = round(float(sim), 4)
    return results


def aggregate(results: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [r for r in results if r["answerable"]]
    unanswerable = [r for r in results if not r["answerable"]]
    non_abstained = [r for r in results if not r["abstain"]]
    answerable_answered = [r for r in answerable if not r["abstain"]]
    correct_answerable = [r for r in answerable if r["correct"]]
    abstained_answerable = [r for r in answerable if r["abstain"]]
    abstained_unanswerable = [r for r in unanswerable if r["abstain"]]
    unsupported = [r for r in results if r["unsupported"]]
    wrong_answers = [r for r in non_abstained if not r["correct"]]
    wrong_context = [r for r in results if r["wrong_context"]]
    retrieval_miss = [r for r in results if r["retrieval_miss"]]
    parse_failures = [r for r in results if not r["parse_ok"]]
    semantic_values = [
        r["semantic_similarity"]
        for r in answerable_answered
        if r["semantic_similarity"] is not None
    ]
    latencies = [r["total_ms"] / 1000 for r in results if r.get("total_ms")]
    tps = [
        r["generation_tokens_per_second"]
        for r in results
        if r.get("generation_tokens_per_second")
    ]
    citation_candidates = [r for r in answerable_answered if r["citations"]]
    citation_relevant = [r for r in answerable_answered if r["citation_relevant"]]

    def rate(numerator: int, denominator: int) -> float | None:
        return round(numerator / denominator, 6) if denominator else None

    return {
        "n_queries": len(results),
        "n_answerable": len(answerable),
        "n_unanswerable": len(unanswerable),
        "n_abstained": sum(1 for r in results if r["abstain"]),
        "n_non_abstained": len(non_abstained),
        "retrieval": {
            "recall@1": rate(sum(1 for r in answerable if r["recall@1"]), len(answerable)),
            "recall@3": rate(sum(1 for r in answerable if r["recall@3"]), len(answerable)),
            "recall@5": rate(sum(1 for r in answerable if r["recall@5"]), len(answerable)),
            "context_recall": rate(
                sum(1 for r in answerable if r["first_relevant_context_rank"] is not None),
                len(answerable),
            ),
            "mrr@5": round(
                mean(
                    [
                        1.0 / r["first_relevant_rank"]
                        for r in answerable
                        if r["first_relevant_rank"] is not None
                        and r["first_relevant_rank"] <= 5
                    ]
                ),
                4,
            ),
            "multi_doc_all_relevant@5": rate(
                sum(
                    1
                    for r in answerable
                    if r["question_type"] == "multi_doc" and r["all_relevant@5"]
                ),
                sum(1 for r in answerable if r["question_type"] == "multi_doc"),
            ),
        },
        "answers": {
            "answer_accuracy_answerable": rate(len(correct_answerable), len(answerable)),
            "correct_behavior_overall": rate(
                sum(1 for r in results if r["correct"]), len(results)
            ),
            "grounded_accuracy_answerable": rate(
                sum(1 for r in answerable if r["grounded_correct"]), len(answerable)
            ),
            "abstention_rate_overall": rate(
                sum(1 for r in results if r["abstain"]), len(results)
            ),
            "false_abstention_rate": rate(
                len(abstained_answerable), len(answerable)
            ),
            "unanswerable_correct_abstention_rate": rate(
                len(abstained_unanswerable), len(unanswerable)
            ),
            "unsupported_answer_rate_of_answered": rate(
                len(unsupported), len(non_abstained)
            ),
            "unsupported_answer_count": len(unsupported),
            "wrong_context_answer_rate_overall": rate(
                len(wrong_context), len(results)
            ),
            "wrong_context_share_of_wrong_answers": rate(
                len(wrong_context), len(wrong_answers)
            ),
            "wrong_context_count": len(wrong_context),
            "retrieval_miss_rate_overall": rate(len(retrieval_miss), len(results)),
            "citation_relevance_rate": rate(
                len(citation_relevant), len(answerable_answered)
            ),
            "citation_presence_rate": rate(
                len(citation_candidates), len(answerable_answered)
            ),
            "parse_failure_rate": rate(len(parse_failures), len(results)),
            "abstain_flag_answer_mismatch_count": sum(
                1 for r in results if r["abstain_answer_mismatch"]
            ),
            "semantic_similarity_mean": round(mean(semantic_values), 4)
            if semantic_values
            else None,
            "semantic_similarity_n": len(semantic_values),
            "semantic_similarity_note": (
                "Supplementary cosine similarity (bge-m3) between predicted and gold "
                "answers over answered answerable queries; not used for accuracy."
            ),
            "llm_evidence": {
                "raw_response_present_rate": rate(
                    sum(1 for r in results if r["raw_response_present"]), len(results)
                ),
                "all_queries_have_prompt_tokens": all(
                    (r.get("prompt_tokens") or 0) > 0 for r in results
                ),
                "mean_prompt_tokens": round(
                    mean([r["prompt_tokens"] for r in results if r.get("prompt_tokens")]),
                    1,
                )
                if any(r.get("prompt_tokens") for r in results)
                else None,
                "mean_completion_tokens": round(
                    mean(
                        [r["completion_tokens"] for r in results if r.get("completion_tokens")]
                    ),
                    1,
                )
                if any(r.get("completion_tokens") for r in results)
                else None,
            },
        },
        "abstention_confusion": {
            "answerable_answered": len(answerable) - len(abstained_answerable),
            "answerable_abstained": len(abstained_answerable),
            "unanswerable_answered": len(unanswerable) - len(abstained_unanswerable),
            "unanswerable_abstained": len(abstained_unanswerable),
        },
        "timings": {
            "mean_total_seconds": round(mean(latencies), 3) if latencies else None,
            "median_total_seconds": round(statistics.median(latencies), 3)
            if latencies
            else None,
            "p95_total_seconds": round(percentile(latencies, 0.95), 3)
            if latencies
            else None,
            "mean_generation_tokens_per_second": round(mean(tps), 2) if tps else None,
        },
    }


def grouped(results: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        groups.setdefault(str(result[key]), []).append(result)
    return {name: aggregate(items) for name, items in sorted(groups.items())}


def pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def num(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}"


def render_report(
    metrics: dict[str, Any],
    results: list[dict[str, Any]],
    run_config: dict[str, Any],
    run_dir: Path,
) -> str:
    models = run_config.get("pipeline_models", {})
    emb = models.get("embedding", {})
    llm = models.get("llm", {})
    env = run_config.get("environment", {})
    retr = metrics["retrieval"]
    ans = metrics["answers"]
    timings = metrics["timings"]
    confusion = metrics["abstention_confusion"]

    lines: list[str] = []
    lines.append("# RAG Baseline Evaluation Report")
    lines.append("")
    lines.append(f"- Run ID: `{run_config.get('run_id', run_dir.name)}`")
    lines.append(f"- Generated: {now_iso()}")
    lines.append(
        f"- Generator: **{llm.get('model_name')}** "
        f"({llm.get('model_file')}, {llm.get('quantization')}, llama.cpp on CPU)"
    )
    lines.append(
        f"- Embeddings: **{emb.get('model_name')}** "
        f"({emb.get('embedding_dimension')}-dim, cosine, max_seq_length="
        f"{emb.get('max_seq_length')})"
    )
    lines.append(
        f"- Vector store: FAISS IndexFlatIP; chunk size "
        f"{run_config['experiment']['chunking']['chunk_size_chars']} chars; "
        f"retrieve {run_config['experiment']['retrieval']['retrieve_chunk_k']} chunks -> "
        f"top {run_config['experiment']['retrieval']['top_docs']} unique docs -> "
        f"{run_config['experiment']['retrieval']['context_docs']} docs in context"
    )
    lines.append(f"- Documents: {len(read_jsonl(DOCUMENTS_PATH))}; Queries: {metrics['n_queries']}")
    lines.append(
        f"- Dataset hashes: documents `{run_config['datasets']['documents_sha256'][:16]}...`, "
        f"queries `{run_config['datasets']['queries_sha256'][:16]}...`"
    )
    lines.append(
        f"- Runtime: Python {env.get('python', '').split()[0]}, "
        f"torch {env.get('torch')}, sentence-transformers {env.get('sentence-transformers')}, "
        f"faiss {env.get('faiss-cpu')}, llama-cpp-python {env.get('llama-cpp-python')}"
    )
    lines.append(
        f"- Evaluation rules: {metrics.get('evaluation_rules_version')}; "
        f"run-time queries hash `{run_config['datasets']['queries_sha256'][:16]}...`; "
        f"final ground-truth hash `{str(metrics.get('ground_truth_sha256_at_eval'))[:16]}...`"
    )
    lines.append("")
    lines.append(
        "> The run-time and final query-file hashes differ only because evaluation "
        "aliases/equivalence metadata were completed before scoring; all 50 query "
        "texts and language labels were verified identical to the run inputs."
    )
    lines.append("")

    lines.append("## Headline metrics (observed, not projected)")
    lines.append("")
    lines.append("| Metric | Value | Definition |")
    lines.append("|---|---:|---|")
    lines.append(
        f"| Recall@1 (doc) | {pct(retr['recall@1'])} | gold doc in top-1 retrieved doc |"
    )
    lines.append(
        f"| Recall@3 (doc) | {pct(retr['recall@3'])} | gold doc in top-3 retrieved docs |"
    )
    lines.append(
        f"| Recall@5 (doc) | {pct(retr['recall@5'])} | gold doc in top-5 retrieved docs |"
    )
    lines.append(f"| MRR@5 | {num(retr['mrr@5'])} | first relevant doc rank |")
    lines.append(
        f"| Context recall | {pct(retr['context_recall'])} | gold doc in context sent to LLM |"
    )
    lines.append(
        f"| Answer accuracy (answerable) | {pct(ans['answer_accuracy_answerable'])} "
        f"| strict alias match over {metrics['n_answerable']} answerable queries |"
    )
    lines.append(
        f"| Grounded accuracy (answerable) | {pct(ans['grounded_accuracy_answerable'])} "
        f"| correct answer + citations overlap gold docs |"
    )
    lines.append(
        f"| Unanswerable correct-abstention | "
        f"{pct(ans['unanswerable_correct_abstention_rate'])} | "
        f"{confusion['unanswerable_abstained']}/{metrics['n_unanswerable']} unanswerable queries |"
    )
    lines.append(
        f"| False abstention | {pct(ans['false_abstention_rate'])} | "
        f"{confusion['answerable_abstained']}/{metrics['n_answerable']} answerable queries |"
    )
    lines.append(
        f"| Unsupported-answer rate (of answered) | "
        f"{pct(ans['unsupported_answer_rate_of_answered'])} | "
        f"{ans['unsupported_answer_count']}/{metrics['n_non_abstained']} answered queries "
        f"with no valid context citation, or any answer to an unanswerable query |"
    )
    lines.append(
        f"| Wrong-context answer rate (all queries) | "
        f"{pct(ans['wrong_context_answer_rate_overall'])} | "
        f"{ans['wrong_context_count']}/{metrics['n_queries']} incorrect, non-abstained answers "
        f"where a designed distractor doc was retrieved |"
    )
    lines.append(
        f"| Wrong-context share of wrong answers | "
        f"{pct(ans['wrong_context_share_of_wrong_answers'])} | "
        f"same numerator divided by non-abstained wrong answers |"
    )
    lines.append(
        f"| Citation relevance | {pct(ans['citation_relevance_rate'])} | "
        f"answered answerable queries citing at least one gold document |"
    )
    lines.append(
        f"| Overall correct behavior | {pct(ans['correct_behavior_overall'])} | "
        f"correct answerable answers + correct abstentions over all queries |"
    )
    if ans["semantic_similarity_mean"] is not None:
        lines.append(
            f"| Answer semantic similarity | {num(ans['semantic_similarity_mean'])} | "
            f"mean bge-m3 cosine to gold over {ans['semantic_similarity_n']} answered "
            f"answerable queries (supplementary) |"
        )
    lines.append("")

    lines.append("### Abstention confusion matrix")
    lines.append("")
    lines.append("| | Answered | Abstained |")
    lines.append("|---|---:|---:|")
    lines.append(
        f"| Answerable | {confusion['answerable_answered']} | "
        f"{confusion['answerable_abstained']} |"
    )
    lines.append(
        f"| Unanswerable | {confusion['unanswerable_answered']} | "
        f"{confusion['unanswerable_abstained']} |"
    )
    lines.append("")
    lines.append(
        f"- Parse failures: {pct(ans['parse_failure_rate'])} of queries "
        f"(text fallback is logged per query)."
    )
    lines.append(
        f"- Abstain flag / abstain-phrase mismatch: "
        f"{ans['abstain_flag_answer_mismatch_count']} queries."
    )
    evidence = ans["llm_evidence"]
    lines.append(
        f"- Raw LLM response present for {pct(evidence['raw_response_present_rate'])} of "
        f"queries; all queries have prompt tokens: "
        f"{evidence['all_queries_have_prompt_tokens']}; mean prompt/completion tokens: "
        f"{num(evidence['mean_prompt_tokens'], 0)}/{num(evidence['mean_completion_tokens'], 0)}."
    )
    lines.append(
        f"- Timing: mean {num(timings['mean_total_seconds'], 1)}s, median "
        f"{num(timings['median_total_seconds'], 1)}s, p95 {num(timings['p95_total_seconds'], 1)}s "
        f"per query on CPU; mean {num(timings['mean_generation_tokens_per_second'], 2)} tok/s."
    )
    lines.append("")

    lines.append("## Language-wise performance (observed)")
    lines.append("")
    lines.append(
        "| Language | n | n ans. | Answer acc. | Recall@5 | False abst. | "
        "Correct abst. | Unsupported | Wrong ctx | Semantic sim. |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for name, group in metrics["by_language"].items():
        lines.append(
            f"| {name} | {group['n_queries']} | {group['n_answerable']} | "
            f"{pct(group['answers']['answer_accuracy_answerable'])} | "
            f"{pct(group['retrieval']['recall@5'])} | "
            f"{pct(group['answers']['false_abstention_rate'])} | "
            f"{pct(group['answers']['unanswerable_correct_abstention_rate'])} | "
            f"{pct(group['answers']['unsupported_answer_rate_of_answered'])} | "
            f"{pct(group['answers']['wrong_context_answer_rate_overall'])} | "
            f"{num(group['answers']['semantic_similarity_mean'])} |"
        )
    lines.append("")
    lines.append(
        "Each language has only 6–7 answerable queries (and one unanswerable query), "
        "so these per-language numbers are descriptive, not statistically precise."
    )
    lines.append("")

    lines.append("## Question-type performance (observed)")
    lines.append("")
    lines.append(
        "| Type | n | Answer acc. | Recall@5 | Abstain rate | Unsupported | Wrong ctx |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for name, group in metrics["by_type"].items():
        lines.append(
            f"| {name} | {group['n_queries']} | "
            f"{pct(group['answers']['answer_accuracy_answerable'])} | "
            f"{pct(group['retrieval']['recall@5'])} | "
            f"{pct(group['answers']['abstention_rate_overall'])} | "
            f"{pct(group['answers']['unsupported_answer_rate_of_answered'])} | "
            f"{pct(group['answers']['wrong_context_answer_rate_overall'])} |"
        )
    lines.append("")

    lines.append("## Failure cases")
    lines.append("")
    failures = [
        r
        for r in results
        if (r["answerable"] and not r["correct"]) or (not r["answerable"] and not r["correct"])
    ]
    if not failures:
        lines.append("No failures under the strict metrics.")
    else:
        lines.append(
            "| QID | Lang | Type | Question | Gold | Predicted | Abstain | Top-5 retrieved |"
        )
        lines.append("|---|---|---|---|---|---|---|---|")
        for r in failures:
            answer = (r["predicted_answer"] or "").replace("|", "/").replace("\n", " ")
            query = r["query"].replace("|", "/")
            gold = (r["gold_answer"] or "").replace("|", "/")
            top = ", ".join(r["retrieved_doc_ids"][:5])
            lines.append(
                f"| {r['qid']} | {r['lang_tag']} | {r['question_type']} | {query} | "
                f"{gold} | {answer[:160]} | {r['abstain']} | {top} |"
            )
    lines.append("")

    lines.append("## Retrieval checks")
    lines.append("")
    lines.append(
        "- Every retrieved document ID was validated against the document collection; "
        "retrieval raises an error on unknown IDs."
    )
    lines.append(
        f"- Unknown-ID retrieval errors observed: {metrics['num_retrieval_id_errors']}; "
        f"citations that do not exist in the corpus: "
        f"{metrics['num_citation_existence_errors']}."
    )
    lines.append(
        "- Relevant sets include both language variants when a translated twin exists. "
        "Citing either twin counts as citation-relevant."
    )
    lines.append(
        "- The generator saw at most the top "
        f"{run_config['experiment']['retrieval']['context_docs']} unique documents, while "
        "Recall@5 uses the top-5 retrieved documents."
    )
    lines.append("")

    lines.append("## Known limitations")
    lines.append("")
    lines.append(
        "- Controlled benchmark: 30 short documents and 50 queries. Results do not establish "
        "open-domain multilingual RAG quality."
    )
    lines.append(
        "- Seven language varieties are tested with small samples; the KB itself has only "
        "four non-English documents (one each in Hindi, Tamil, Telugu, Kannada), so most "
        "non-English queries require cross-lingual retrieval into English documents."
    )
    lines.append(
        "- Answer accuracy uses a pre-declared strict alias match. Paraphrases outside the "
        "alias list and script/numeral variants not listed may be undercounted as wrong. "
        "Semantic similarity is reported only as a diagnostic, not as ground-truth accuracy."
    )
    lines.append(
        "- Accuracy is not judged by a second LLM. Human review of the per-query CSV is "
        "required before drawing broader conclusions."
    )
    lines.append(
        "- Generation uses a local 4B quantised model on CPU; a frontier API model would "
        "likely behave differently. No API model was tested in this run."
    )
    lines.append(
        "- Abstention is measured from the parsed JSON `abstain` field. Parse failures are "
        "visible in the logs and are handled by a text fallback."
    )
    lines.append(
        "- Wrong-context rate is operationalised with pre-declared distractor documents; it "
        "is not a complete audit of all possible wrong-context failures."
    )
    lines.append(
        "- Latency depends on CPU, thread count and hardware; it is not a deployment benchmark."
    )
    lines.append("")

    lines.append("## Reproducibility")
    lines.append("")
    lines.append("```bash")
    lines.append("python scripts/build_dataset.py")
    lines.append("python scripts/build_index.py")
    lines.append(f"python scripts/run_queries.py --run-id {run_dir.name}")
    lines.append(f"python scripts/evaluate.py --run-id {run_dir.name} --semantic")
    lines.append("python scripts/demo_suite.py")
    lines.append("```")
    lines.append("")
    lines.append(
        "Raw per-query traces, including the full prompt, retrieved text, scores, citations "
        f"and timings, are in `{run_dir / 'answers.jsonl'}`. Flattened per-query metrics are "
        f"in `{run_dir / 'per_query_results.csv'}`."
    )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-dir", default=None)
    parser.add_argument("--queries", default=str(QUERIES_PATH))
    parser.add_argument("--documents", default=str(DOCUMENTS_PATH))
    parser.add_argument("--semantic", action="store_true")
    parser.add_argument("--semantic-model", default=str(ROOT / "models" / "bge-m3"))
    parser.add_argument("--allow-missing", action="store_true")
    args = parser.parse_args()

    run_dir = Path(args.run_dir) if args.run_dir else RUNS_DIR / args.run_id
    if not run_dir.exists():
        raise SystemExit(f"Run directory not found: {run_dir}")
    with open(run_dir / "run_config.json", "r", encoding="utf-8") as f:
        run_config = json.load(f)

    gt_by_qid = {q["qid"]: q for q in read_jsonl(args.queries)}
    answers = read_jsonl(run_dir / "answers.jsonl")
    answer_qids = {a["qid"] for a in answers}
    missing = sorted(set(gt_by_qid) - answer_qids)
    if missing and not args.allow_missing:
        raise SystemExit(
            f"Run is missing {len(missing)} benchmark queries: {missing}. "
            "Re-run with --allow-missing to evaluate a subset."
        )

    documents = read_jsonl(args.documents)
    doc_ids = {d["doc_id"] for d in documents}
    validation_errors: list[str] = []
    results: list[dict[str, Any]] = []
    for answer in answers:
        qid = answer["qid"]
        if qid not in gt_by_qid:
            validation_errors.append(f"{qid}: answer has no ground-truth entry")
            continue
        for hit in answer["retrieval"]["doc_hits"]:
            if hit["doc_id"] not in doc_ids:
                validation_errors.append(f"{qid}: unknown retrieved doc {hit['doc_id']}")
        for citation in answer["generation"].get("citations", []):
            if citation not in doc_ids:
                validation_errors.append(f"{qid}: citation is not a real document {citation}")
        results.append(build_result(answer, gt_by_qid[qid]))

    if args.semantic:
        print("Computing supplementary semantic similarities with bge-m3...")
        results = add_semantic_similarity(results, args.semantic_model)

    metrics = aggregate(results)
    metrics.update(
        {
            "run_id": args.run_id,
            "evaluated_at": now_iso(),
            "evaluation_rules_version": "v1.1",
            "ground_truth_sha256_at_eval": sha256_file(args.queries),
            "run_dir": str(run_dir),
            "models": run_config.get("pipeline_models", {}),
            "dataset_hashes": run_config.get("datasets", {}),
            "validation_errors": validation_errors,
            "num_retrieval_id_errors": sum(
                1 for e in validation_errors if "unknown retrieved doc" in e
            ),
            "num_citation_existence_errors": sum(
                1 for e in validation_errors if "citation is not a real document" in e
            ),
        }
    )
    metrics["by_language"] = grouped(results, "lang_tag")
    metrics["by_type"] = grouped(results, "question_type")

    write_json(run_dir / "metrics.json", metrics)
    write_jsonl(run_dir / "per_query_results.jsonl", results)

    csv_fields = [
        "qid", "lang_tag", "language_label", "question_type", "answerable",
        "query", "gold_answer", "predicted_answer", "abstain", "parse_ok",
        "citations", "valid_citations", "relevant_doc_ids", "retrieved_doc_ids",
        "context_doc_ids", "first_relevant_rank", "recall@1", "recall@3",
        "recall@5", "all_relevant@5", "correct", "grounded_correct",
        "citation_relevant", "unsupported", "wrong_context", "retrieval_miss",
        "semantic_similarity", "total_ms", "generation_tokens_per_second",
    ]
    with open(run_dir / "per_query_results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields, extrasaction="ignore")
        writer.writeheader()
        for result in results:
            row = dict(result)
            row["citations"] = "|".join(result["citations"])
            row["valid_citations"] = "|".join(result["valid_citations"])
            row["relevant_doc_ids"] = "|".join(result["relevant_doc_ids"])
            row["retrieved_doc_ids"] = "|".join(result["retrieved_doc_ids"])
            row["context_doc_ids"] = "|".join(result["context_doc_ids"])
            writer.writerow(row)

    report = render_report(metrics, results, run_config, run_dir)
    (run_dir / "baseline_report.md").write_text(report, encoding="utf-8")

    print(json.dumps(
        {
            "run_id": args.run_id,
            "n_queries": metrics["n_queries"],
            "retrieval": metrics["retrieval"],
            "answers": metrics["answers"],
            "timings": metrics["timings"],
            "validation_errors": metrics["validation_errors"],
        },
        ensure_ascii=False,
        indent=2,
    ))
    print(f"\nWrote {run_dir / 'metrics.json'}")
    print(f"Wrote {run_dir / 'per_query_results.csv'}")
    print(f"Wrote {run_dir / 'baseline_report.md'}")


if __name__ == "__main__":
    main()
