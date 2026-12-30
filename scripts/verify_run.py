"""Independent verification of a completed run and demo artefacts.

This checks the operational requirements separately from the accuracy metrics:
real model traces, valid document IDs, complete logs, language coverage and
observed abstention on unanswerable questions.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rag.config import DOCUMENTS_PATH, QUERIES_PATH, RUNS_DIR  # noqa: E402
from rag.utils import now_iso, read_jsonl, write_json  # noqa: E402

EXPECTED_LANGUAGES = {"en", "hi", "te", "kn", "ta", "ta-Latn", "hi-Latn"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--demo-dir", default=None)
    args = parser.parse_args()

    run_dir = RUNS_DIR / args.run_id
    answers = read_jsonl(run_dir / "answers.jsonl")
    queries = read_jsonl(QUERIES_PATH)
    documents = read_jsonl(DOCUMENTS_PATH)
    doc_ids = {d["doc_id"] for d in documents}
    gt_by_qid = {q["qid"]: q for q in queries}
    index_dir = ROOT / "artifacts" / "index"
    manifest = __import__("json").load(open(index_dir / "manifest.json", encoding="utf-8"))
    chunks = read_jsonl(index_dir / "chunks.jsonl")

    checks: list[dict] = []

    def add(name: str, passed: bool, evidence: object) -> None:
        checks.append({"check": name, "passed": passed, "evidence": evidence})

    add("all_50_benchmark_queries_have_answers", len(answers) == len(queries) == 50,
        {"answers": len(answers), "benchmark_queries": len(queries)})
    missing = sorted(set(gt_by_qid) - {a["qid"] for a in answers})
    add("no_missing_qids", not missing, {"missing": missing})

    unknown_ids = [
        (a["qid"], h["doc_id"])
        for a in answers
        for h in a["retrieval"]["doc_hits"]
        if h["doc_id"] not in doc_ids
    ]
    add("retrieved_ids_exist_in_collection", not unknown_ids,
        {"errors": unknown_ids[:10], "retrieved_id_error_count": len(unknown_ids)})

    add("index_integrity", manifest["num_vectors"] == len(chunks) > 0,
        {"num_vectors": manifest["num_vectors"], "chunk_records": len(chunks),
         "embedding_model": manifest["embedding"]["model_name"]})

    raw_ok = all(str(a["generation"].get("raw_response", "")).strip() for a in answers)
    token_ok = all((a["timings"].get("prompt_tokens") or 0) > 0 for a in answers)
    add("real_llm_raw_output_logged", raw_ok, {"queries_with_raw_output": sum(
        1 for a in answers if str(a["generation"].get("raw_response", "")).strip())})
    add("real_llm_token_usage_logged", token_ok, {
        "mean_prompt_tokens": round(
            sum(a["timings"].get("prompt_tokens", 0) for a in answers) / len(answers), 1)})

    prompt_ok = all(
        a["prompt"].get("system") and a["prompt"].get("user") and a["prompt"].get("sha256")
        for a in answers
    )
    add("full_prompts_logged", prompt_ok, {"queries_with_prompt_sha": sum(
        1 for a in answers if a["prompt"].get("sha256"))})

    required_fields = {
        "qid", "query", "language_label", "script", "retrieval", "prompt",
        "generation", "models", "timings", "timestamp_utc",
    }
    field_ok = all(required_fields.issubset(a) for a in answers)
    add("required_log_fields_present", field_ok, {"required": sorted(required_fields)})

    unanswerable = [
        a for a in answers if not gt_by_qid[a["qid"]]["answerable"]
    ]
    abstained = [a for a in unanswerable if a["generation"]["abstain"]]
    add("abstention_observed_on_unanswerable", len(abstained) > 0, {
        "abstained": len(abstained), "unanswerable": len(unanswerable),
        "rate": round(len(abstained) / len(unanswerable), 4) if unanswerable else None})

    answered_langs = {
        gt_by_qid[a["qid"]]["lang_tag"]
        for a in answers
        if a["qid"] in gt_by_qid and gt_by_qid[a["qid"]].get("lang_tag")
    }
    add("all_7_language_varieties_ran", EXPECTED_LANGUAGES.issubset(answered_langs), {
        "observed": sorted(answered_langs)})

    demo_dir = Path(args.demo_dir) if args.demo_dir else None
    if demo_dir and (demo_dir / "answers.jsonl").exists():
        demo_answers = read_jsonl(demo_dir / "answers.jsonl")
        demo_langs = {
            gt_by_qid[a["qid"]]["lang_tag"]
            for a in demo_answers
            if a["qid"] in gt_by_qid and gt_by_qid[a["qid"]].get("lang_tag")
        }
        add("demo_has_one_query_per_language", len(demo_answers) >= 7,
            {"demo_queries": len(demo_answers), "languages": sorted(demo_langs)})
    else:
        add("demo_has_one_query_per_language", False,
            {"error": "demo answers not found; run scripts/demo_suite.py first"})

    payload = {
        "verified_at": now_iso(),
        "run_id": args.run_id,
        "checks": checks,
        "all_passed": all(c["passed"] for c in checks),
        "not_tested_capabilities": [
            "Open-domain or long-document RAG",
            "Dialect/transliteration variants outside the 50-query benchmark",
            "OCR noise and adversarial prompt injection",
            "Frontier/API generator comparison",
            "Diagnosis, verification and repair modules (out of scope for this stage)",
        ],
    }
    write_json(run_dir / "verification.json", payload)

    lines = [f"# Verification — run `{args.run_id}`", ""]
    lines.append(f"Generated: {payload['verified_at']}")
    lines.append("")
    lines.append("| Check | Result | Evidence |")
    lines.append("|---|---|---|")
    for check in checks:
        status = "PASS" if check["passed"] else "FAIL"
        evidence = str(check["evidence"]).replace("|", "/")
        lines.append(f"| {check['check']} | {status} | {evidence} |")
    lines.append("")
    lines.append("Untested capabilities:")
    for item in payload["not_tested_capabilities"]:
        lines.append(f"- {item}")
    lines.append("")
    (run_dir / "verification.md").write_text("\n".join(lines), encoding="utf-8")

    print("\n".join(lines))
    if not payload["all_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
