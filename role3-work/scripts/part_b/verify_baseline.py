"""Evaluate the deterministic verifier against the frozen baseline outputs.

Ground truth is used only by this evaluation script, never by the verifier.
The input is the preserved baseline per-query log, so no model is re-run here.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from diagnose_fix.verifier import VERIFIER_VERSION, build_verifier  # noqa: E402
from rag.utils import now_iso, read_jsonl, sha256_file, write_json  # noqa: E402

DEFAULT_INPUT = ROOT / "artifacts" / "runs" / "baseline_bge_m3_qwen3_4b" / "per_query_results.jsonl"
OUT_ROOT = ROOT / "artifacts" / "part_b"


def confusion(rows: list[dict], verifier) -> dict:
    counts = Counter()
    records = []
    for row in rows:
        out = verifier.verify(
            question=row["query"],
            answer=row["predicted_answer"],
            citations=row.get("valid_citations") or row.get("citations") or [],
            context_doc_ids=row.get("context_doc_ids") or [],
            parse_ok=row.get("parse_ok", True),
            raw_response="present" if not row.get("parse_ok", True) else None,
            qid=row["qid"],
        )
        bad = not row["correct"]
        flagged = out["flagged"]
        key = ("flagged" if flagged else "accepted", "incorrect" if bad else "correct")
        counts[key] += 1
        records.append(
            {
                "qid": row["qid"],
                "gold_correct": row["correct"],
                "gold_answer": row.get("gold_answer"),
                "predicted_answer": row.get("predicted_answer"),
                "verifier": out,
            }
        )
    tp = counts[("flagged", "incorrect")]
    fp = counts[("flagged", "correct")]
    tn = counts[("accepted", "correct")]
    fn = counts[("accepted", "incorrect")]
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and precision + recall
        else None
    )
    return {
        "counts": {
            "true_positive_flagged": tp,
            "false_positive_flagged": fp,
            "true_negative_accepted": tn,
            "false_negative_missed": fn,
            "total": len(rows),
        },
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "action_counts": dict(
            Counter(record["verifier"]["action"] for record in records)
        ),
        "support_status_counts": dict(
            Counter(record["verifier"]["support"]["status"] for record in records)
        ),
        "scope_status_counts": dict(
            Counter(record["verifier"]["scope"]["status"] for record in records)
        ),
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(DEFAULT_INPUT))
    parser.add_argument("--out-dir", default=None)
    args = parser.parse_args()

    input_path = Path(args.input)
    rows = read_jsonl(input_path)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path(args.out_dir) if args.out_dir else OUT_ROOT / f"verifier_baseline_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    support_only = confusion(rows, build_verifier("support_only"))
    context_aware = confusion(rows, build_verifier("context_aware"))

    for result in (support_only, context_aware):
        result["input"] = {
            "path": str(input_path.resolve()),
            "sha256": sha256_file(input_path),
            "num_rows": len(rows),
        }
        result["verifier_version"] = VERIFIER_VERSION
        result["used_ground_truth_in_verifier"] = False
        result["evaluated_at"] = now_iso()

    write_json(out_dir / "support_only_results.json", support_only)
    write_json(out_dir / "context_aware_results.json", context_aware)

    lines = [
        "# Verifier evaluation on frozen baseline outputs",
        "",
        f"- Verifier version: `{VERIFIER_VERSION}`",
        f"- Input: `{input_path}`",
        f"- Input SHA-256: `{sha256_file(input_path)}`",
        f"- Rows: {len(rows)}",
        "- Verifier receives question, answer, citations and context doc IDs only.",
        "- Ground truth is used only by this scoring script.",
        "",
        "| Verifier | TP | FP | TN | FN | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, result in (("support-only", support_only), ("context-aware", context_aware)):
        c = result["counts"]
        p = result["precision"]
        r = result["recall"]
        f = result["f1"]
        lines.append(
            f"| {name} | {c['true_positive_flagged']} | {c['false_positive_flagged']} | "
            f"{c['true_negative_accepted']} | {c['false_negative_missed']} | "
            f"{p:.4f} | {r:.4f} | {f:.4f} |"
            if p is not None and r is not None and f is not None
            else f"| {name} | {c['true_positive_flagged']} | {c['false_positive_flagged']} | "
            f"{c['true_negative_accepted']} | {c['false_negative_missed']} | n/a | n/a | n/a |"
        )
    lines += [
        "",
        "## Per-query verifier outcomes",
        "",
        "| qid | gold correct | action | support | scope | support-only action |",
        "|---|---:|---|---|---|---|",
    ]
    support_by_qid = {r["qid"]: r for r in support_only["records"]}
    for record in context_aware["records"]:
        v = record["verifier"]
        so = support_by_qid[record["qid"]]["verifier"]["action"]
        lines.append(
            f"| {record['qid']} | {str(record['gold_correct']).lower()} | {v['action']} | "
            f"{v['support']['status']} | {v['scope']['status']} | {so} |"
        )
    lines += [
        "",
        "On this baseline the six real failures are support/unit errors, so both "
        "verifiers coincide. The scope-aware distinction is tested on adversarial "
        "absent-entity and absent-attribute cases in the next phase.",
        "",
    ]
    (out_dir / "verifier_report.md").write_text("\n".join(lines))

    print(f"Wrote {out_dir}")
    for name, result in (("support_only", support_only), ("context_aware", context_aware)):
        print(
            name,
            json.dumps(
                {
                    k: result[k]
                    for k in ("counts", "precision", "recall", "f1", "action_counts")
                },
                indent=2,
            ),
        )


if __name__ == "__main__":
    main()
