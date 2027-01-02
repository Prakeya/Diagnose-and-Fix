"""Evaluate A/B/C/D on a frozen adversarial split.

A: raw pipeline answer
B: support-only verifier gates flagged answers to abstention
C: context-aware verifier gates flagged answers to abstention
D: context-aware verifier + deterministic extractive repair
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from diagnose_fix.claims import detect_abstention, detect_polarity, extract_numeric_claims  # noqa: E402
from diagnose_fix.language import classify_answer_language  # noqa: E402
from diagnose_fix.repair import ExtractiveRepair  # noqa: E402
from diagnose_fix.verifier import build_verifier  # noqa: E402
from rag.prompting import ABSTAIN_PHRASE  # noqa: E402
from rag.utils import now_iso, read_jsonl, sha256_file, write_json  # noqa: E402

OUT_ROOT = ROOT / "artifacts" / "part_b"


def numeric_correct(case: dict, answer: str) -> bool:
    checks = case["expected"]["checks"]
    attributes = sorted({c["attribute"] for c in checks})
    claims = extract_numeric_claims(answer, attributes)
    for check in checks:
        if not any(
            c.get("family") == check["family"]
            and c.get("base_value") is not None
            and abs(float(c["base_value"]) - float(check["value"])) < 1e-9
            for c in claims
        ):
            return False
    return True


def correct(case: dict, answer: str, abstain: bool) -> bool:
    expected = case["expected"]
    if expected["kind"] == "abstain":
        return abstain
    if abstain:
        return False
    if expected["kind"] in {"numeric", "numeric_multi"}:
        return numeric_correct(case, answer)
    if expected["kind"] == "polarity":
        return detect_polarity(answer) == expected["value"]
    return False


def entity_scoped_numeric_correct(verifier, case: dict, answer: str) -> bool:
    """Check each expected value against the entity its doc belongs to."""
    checks = case["expected"]["checks"]
    attributes = sorted({c["attribute"] for c in checks})
    claims = extract_numeric_claims(answer, attributes)
    entities = verifier.index.match_entities(case.get("question") or "")
    answer_norm = (answer or "").lower()
    shared_values = {
        (check["family"], float(check["value"])) for check in checks
    }
    for check in checks:
        target_group = None
        for entity in entities:
            if check.get("doc_id") in (entity.get("doc_ids") or []):
                target_group = entity.get("group")
                break
        matched = False
        for claim in claims:
            if claim.get("family") != check["family"]:
                continue
            if claim.get("base_value") is None:
                continue
            if abs(float(claim["base_value"]) - float(check["value"])) >= 1e-9:
                continue
            if target_group is not None:
                group, ambiguous = verifier._associate_claim(
                    claim,
                    answer_norm,
                    entities,
                    allow_shared=len(claims) == 1,
                )
                if ambiguous:
                    if len(shared_values) == 1:
                        matched = True
                        break
                    continue
                if group is None:
                    if len(shared_values) == 1:
                        matched = True
                        break
                    continue
                if group != target_group:
                    continue
            matched = True
            break
        if not matched:
            return False
    return True


def entity_scoped_correct(verifier, case: dict, answer: str, abstain: bool) -> bool:
    expected = case["expected"]
    if expected["kind"] == "abstain":
        return abstain
    if abstain:
        return False
    if expected["kind"] in {"numeric", "numeric_multi"}:
        return entity_scoped_numeric_correct(verifier, case, answer)
    if expected["kind"] == "polarity":
        return detect_polarity(answer) == expected["value"]
    return False


def language_diagnostics(case: dict, answer: str, abstain: bool) -> dict:
    if case.get("expected_behavior") != "answer":
        return {"status": "not_applicable", "detected": None, "matches": None}
    if abstain:
        return {"status": "abstained", "detected": None, "matches": False}
    status, detected = classify_answer_language(
        answer, case.get("language_label") or "English"
    )
    return {
        "status": status,
        "detected": detected,
        "matches": status in {"matched", "neutral"},
    }


def effective(answer: str, abstain: bool, replace: bool) -> tuple[str, bool]:
    if replace:
        return ABSTAIN_PHRASE, True
    return answer, abstain


def summarize(records: list[dict], arm: str) -> dict:
    total = len(records)
    correct_n = sum(1 for r in records if r["arms"][arm]["correct"])
    entity_correct_n = sum(
        1 for r in records if r["arms"][arm]["entity_scoped_correct"]
    )
    expected_answer = [r for r in records if r["expected_behavior"] == "answer"]
    expected_abstain = [r for r in records if r["expected_behavior"] == "abstain"]
    answered_expected = [
        r for r in expected_answer if not r["arms"][arm]["abstain"]
    ]
    false_abstention = sum(
        1
        for r in expected_answer
        if r["arms"][arm]["abstain"]
    )
    unsafe_answer = sum(
        1
        for r in expected_abstain
        if not r["arms"][arm]["abstain"]
    )
    language_matched = sum(
        1
        for r in answered_expected
        if r["arms"][arm]["language"]["matches"] is True
    )
    language_neutral = sum(
        1
        for r in answered_expected
        if r["arms"][arm]["language"]["status"] == "neutral"
    )
    language_mismatches = sum(
        1
        for r in answered_expected
        if r["arms"][arm]["language"]["status"] == "mismatch"
    )
    correct_with_language = sum(
        1
        for r in records
        if r["arms"][arm]["correct"]
        and (
            r["expected_behavior"] != "answer"
            or r["arms"][arm]["language"]["matches"] is True
        )
    )
    by_category = defaultdict(lambda: {"total": 0, "correct": 0})
    by_language = defaultdict(
        lambda: {
            "total": 0,
            "correct": 0,
            "answerable": 0,
            "answered_answerable": 0,
            "language_mismatches": 0,
        }
    )
    for r in records:
        c = r["category"]
        by_category[c]["total"] += 1
        by_category[c]["correct"] += int(r["arms"][arm]["correct"])
        lang = r["language_label"]
        by_language[lang]["total"] += 1
        by_language[lang]["correct"] += int(r["arms"][arm]["correct"])
        if r["expected_behavior"] == "answer":
            by_language[lang]["answerable"] += 1
            if not r["arms"][arm]["abstain"]:
                by_language[lang]["answered_answerable"] += 1
                if r["arms"][arm]["language"]["status"] == "mismatch":
                    by_language[lang]["language_mismatches"] += 1
    return {
        "arm": arm,
        "total": total,
        "correct": correct_n,
        "accuracy": correct_n / total if total else None,
        "entity_scoped_correct": entity_correct_n,
        "entity_scoped_accuracy": entity_correct_n / total if total else None,
        "correct_with_language": correct_with_language,
        "correct_with_language_accuracy": (
            correct_with_language / total if total else None
        ),
        "language_checked_on_answerable": len(answered_expected),
        "language_matched_on_answerable": language_matched,
        "language_neutral_on_answerable": language_neutral,
        "language_mismatches_on_answerable": language_mismatches,
        "false_abstentions_on_answerable": false_abstention,
        "unsafe_answers_on_abstain_expected": unsafe_answer,
        "by_category": {
            k: {**v, "accuracy": v["correct"] / v["total"]} for k, v in by_category.items()
        },
        "by_language": {
            k: {
                **v,
                "accuracy": v["correct"] / v["total"],
                "language_mismatch_rate_on_answered_answerable": (
                    v["language_mismatches"] / v["answered_answerable"]
                    if v["answered_answerable"]
                    else None
                ),
            }
            for k, v in by_language.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()

    cases = read_jsonl(args.cases)
    answers_path = Path(args.run_dir) / "answers.jsonl"
    answers = {r["qid"]: r for r in read_jsonl(answers_path)}
    missing = [c["case_id"] for c in cases if c["case_id"] not in answers]
    if missing:
        raise SystemExit(f"Missing answers: {missing[:5]} ({len(missing)} total)")

    support_only = build_verifier("support_only")
    context_aware = build_verifier("context_aware")
    repair = ExtractiveRepair(context_aware)
    records = []

    for case in cases:
        row = answers[case["case_id"]]
        gen = row["generation"]
        base_answer = gen["answer"]
        base_abstain = bool(gen["abstain"]) or detect_abstention(base_answer)
        citations = gen.get("valid_citations") or []
        context_ids = row["retrieval"]["context_doc_ids"]
        s_out = support_only.verify(
            question=case["question"],
            answer=base_answer,
            citations=citations,
            context_doc_ids=context_ids,
            parse_ok=gen["parse_ok"],
            raw_response=gen["raw_response"],
            qid=case["case_id"],
        )
        c_out = context_aware.verify(
            question=case["question"],
            answer=base_answer,
            citations=citations,
            context_doc_ids=context_ids,
            parse_ok=gen["parse_ok"],
            raw_response=gen["raw_response"],
            qid=case["case_id"],
        )
        repaired_answer, repaired, repair_reason = repair.repair(
            case["question"], base_answer, citations, context_ids, c_out
        )
        repaired_abstain = detect_abstention(repaired_answer)

        arms = {}
        for arm, answer, abstain in [
            ("A", base_answer, base_abstain),
            ("B", *effective(base_answer, base_abstain, s_out["flagged"])),
            ("C", *effective(base_answer, base_abstain, c_out["flagged"])),
            ("D", repaired_answer, repaired_abstain),
        ]:
            arms[arm] = {
                "answer": answer,
                "abstain": abstain,
                "correct": correct(case, answer, abstain),
                "entity_scoped_correct": entity_scoped_correct(
                    context_aware, case, answer, abstain
                ),
                "language": language_diagnostics(case, answer, abstain),
            }
        records.append(
            {
                "case_id": case["case_id"],
                "split": case["split"],
                "category": case["category"],
                "lang_tag": case["lang_tag"],
                "language_label": case["language_label"],
                "question": case["question"],
                "expected_behavior": case["expected_behavior"],
                "expected": case["expected"],
                "base_answer": base_answer,
                "base_abstain": base_abstain,
                "support_only": s_out,
                "context_aware": c_out,
                "repair": {
                    "answer": repaired_answer,
                    "changed": repaired,
                    "abstain": repaired_abstain,
                    "reason": repair_reason,
                },
                "arms": arms,
            }
        )

    summaries = {arm: summarize(records, arm) for arm in "ABCD"}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path(args.out_dir) if args.out_dir else OUT_ROOT / f"eval_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    def _portable_path(p: Path) -> str:
        resolved = p.resolve()
        try:
            return resolved.relative_to(ROOT).as_posix()
        except ValueError:
            return str(resolved)

    payload = {
        "created_at": now_iso(),
        "cases_path": _portable_path(Path(args.cases)),
        "cases_sha256": sha256_file(args.cases),
        "answers_path": _portable_path(answers_path),
        "answers_sha256": sha256_file(answers_path),
        "summaries": summaries,
        "records": records,
        "verifier_flag_stats": {
            "support_only_flagged": sum(1 for r in records if r["support_only"]["flagged"]),
            "context_aware_flagged": sum(1 for r in records if r["context_aware"]["flagged"]),
            "context_aware_action_counts": dict(
                Counter(r["context_aware"]["action"] for r in records)
            ),
            "support_only_false_flags_on_gold_correct": sum(
                1
                for r in records
                if r["support_only"]["flagged"] and r["arms"]["A"]["correct"]
            ),
            "context_aware_false_flags_on_gold_correct": sum(
                1
                for r in records
                if r["context_aware"]["flagged"] and r["arms"]["A"]["correct"]
            ),
            "context_aware_flag_language_on_gold_correct": sum(
                1
                for r in records
                if r["context_aware"]["action"] == "flag_language"
                and r["arms"]["A"]["correct"]
            ),
            "context_aware_non_language_flags_on_gold_correct": sum(
                1
                for r in records
                if r["context_aware"]["flagged"]
                and r["context_aware"]["action"] != "flag_language"
                and r["arms"]["A"]["correct"]
            ),
            "raw_language_mismatches_on_answerable": sum(
                1
                for r in records
                if r["arms"]["A"]["language"]["status"] == "mismatch"
            ),
            "arm_d_language_mismatches_on_answerable": sum(
                1
                for r in records
                if r["arms"]["D"]["language"]["status"] == "mismatch"
            ),
        },
    }
    write_json(out_dir / "evaluation.json", payload)

    lines = [
        "# A/B/C/D adversarial evaluation",
        "",
        f"- Cases: `{args.cases}`",
        f"- Answers: `{answers_path}`",
        f"- Cases SHA-256: `{payload['cases_sha256']}`",
        f"- Answers SHA-256: `{payload['answers_sha256']}`",
        "",
        "| arm | correct | accuracy | entity-scoped correct | correct + language | language mismatches (answerable) | false abstentions (answerable) | unsafe answers (abstain expected) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in "ABCD":
        s = summaries[arm]
        lines.append(
            f"| {arm} | {s['correct']}/{s['total']} | {s['accuracy']:.4f} | "
            f"{s['entity_scoped_correct']}/{s['total']} | "
            f"{s['correct_with_language']}/{s['total']} | "
            f"{s['language_mismatches_on_answerable']} | "
            f"{s['false_abstentions_on_answerable']} | {s['unsafe_answers_on_abstain_expected']} |"
        )
    lines += ["", "## Per category", "", "| category | A | B | C | D |", "|---|---:|---:|---:|---:|"]
    categories = sorted({r["category"] for r in records})
    for category in categories:
        cells = []
        for arm in "ABCD":
            s = summaries[arm]["by_category"][category]
            cells.append(f"{s['correct']}/{s['total']}")
        lines.append(f"| {category} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## Verifier flags",
        "",
        f"- Support-only flagged: {payload['verifier_flag_stats']['support_only_flagged']}",
        f"- Context-aware flagged: {payload['verifier_flag_stats']['context_aware_flagged']}",
        f"- Context-aware actions: {payload['verifier_flag_stats']['context_aware_action_counts']}",
        f"- Raw language mismatches on answerable: {payload['verifier_flag_stats']['raw_language_mismatches_on_answerable']}",
        f"- Arm D language mismatches on answerable: {payload['verifier_flag_stats']['arm_d_language_mismatches_on_answerable']}",
        f"- Context-aware language-only flags on legacy-gold-correct: {payload['verifier_flag_stats']['context_aware_flag_language_on_gold_correct']}",
        f"- Context-aware non-language false flags on legacy-gold-correct: {payload['verifier_flag_stats']['context_aware_non_language_flags_on_gold_correct']}",
        "",
        "Legacy `correct` checks numeric values/polarity/abstention only. `entity_scoped_correct` additionally "
        "requires multi-entity claims to bind to the expected entity; `correct_with_language` requires legacy "
        "correctness plus language match/neutral for answerable cases. B and C replace flagged answers with "
        "abstention; D repairs flagged answers from retrieved metadata or abstains when the asked target/fact "
        "is absent. Language-only flags on legacy-gold-correct raw answers indicate a correct value in the wrong "
        "language, not a factual false flag.",
        "",
    ]
    (out_dir / "evaluation_report.md").write_text("\n".join(lines))
    print(f"Wrote {out_dir}")
    for arm in "ABCD":
        s = summaries[arm]
        print(
            arm,
            f"correct={s['correct']}/{s['total']}",
            f"acc={s['accuracy']:.4f}",
            f"entity={s['entity_scoped_correct']}/{s['total']}",
            f"correct+lang={s['correct_with_language']}/{s['total']}",
            f"lang_mismatch={s['language_mismatches_on_answerable']}",
            f"false_abstain={s['false_abstentions_on_answerable']}",
            f"unsafe={s['unsafe_answers_on_abstain_expected']}",
        )
    print(json.dumps(payload["verifier_flag_stats"], indent=2))


if __name__ == "__main__":
    main()
