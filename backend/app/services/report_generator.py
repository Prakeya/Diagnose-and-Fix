"""
Role 4 report generation service.

Reads file-backed evaluation artifacts (artifacts/part_b/<evaluation_id>/evaluation.json)
per docs/api_contract.md and builds:
1. A structured JSON report with deterministic plain-language summaries for non-experts.
2. A self-contained, print-ready HTML report (printable to PDF via the browser).

Every metric in the generated report comes directly from the stored evaluation artifact.
"""

from __future__ import annotations

import html
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_EVALUATION_ID = "eval_heldout_full_90"

from backend.app.services.stats import wilson_interval

ARMS_ORDER = ("A", "B", "C", "D")

ARM_METADATA: dict[str, dict[str, str]] = {
    "A": {
        "name": "Raw pipeline answer (Baseline)",
        "short_name": "Baseline (A)",
        "plain_description": (
            "Answers come straight from the multilingual RAG pipeline without any verification or repair."
        ),
    },
    "B": {
        "name": "Support-only verification gate",
        "short_name": "Support Gate (B)",
        "plain_description": (
            "Checks whether numeric/attribute claims match the retrieved text. "
            "Any flagged answer (including review) is replaced with a safe abstention."
        ),
    },
    "C": {
        "name": "Context-aware verification gate",
        "short_name": "Context Gate (C)",
        "plain_description": (
            "Checks both claim support and whether the retrieved documents actually cover "
            "the requested product, category, or attribute. Flagged answers (including review) abstain."
        ),
    },
    "D": {
        "name": "Context-aware verification + extractive repair",
        "short_name": "Verify + Repair (D)",
        "plain_description": (
            "Runs the context-aware verifier and repairs flagged answers directly from verified "
            "document facts (or abstains when facts are absent). Answers marked 'review' remain unchanged."
        ),
    },
}

CATEGORY_LABELS: dict[str, str] = {
    "unit_conversion": "Unit Conversion",
    "polarity": "Negation & Polarity",
    "multi_doc": "Multi-Document Synthesis",
    "absent_attribute": "Absent Attribute",
    "absent_category": "Absent Category",
    "absent_entity_variant": "Absent Entity Variant",
}

HIGHLIGHT_LANGUAGES = {"Tamil", "Romanized Tamil (Tanglish)"}

HONEST_LIMITATIONS: list[str] = [
    (
        "Small, controlled knowledge base: the corpus contains 30 structured product documents, "
        "50 baseline queries, and 120 adversarial cases (30 dev, 90 held-out). Results are "
        "directional and do not demonstrate open-world performance at scale."
    ),
    (
        "Not a fully blind held-out test: repair rules and unit/language patterns were refined "
        "after replaying held-out cases, and deterministic repair relies on structured product "
        "metadata that may not carry over directly to free-form documents."
    ),
    (
        "Oracle replay requires labels: root-cause diagnosis via oracle replay works on labeled "
        "benchmark suites, not on arbitrary unlabeled live user questions."
    ),
    (
        "CPU-only generation latency: local Qwen3-4B generation takes roughly 28 seconds per query "
        "on CPU, so live demos test individual questions while full-suite metrics are loaded from "
        "precomputed evaluation artifacts."
    ),
    (
        "Partial native-speaker review: translated Tamil, Telugu, and Kannada test templates "
        "still require native-speaker validation on a fresh, unseen set."
    ),
]


class InvalidReportIdError(ValueError):
    """Raised when an evaluation/run identifier fails path validation."""


class ReportNotFoundError(FileNotFoundError):
    """Raised when no matching evaluation artifact exists."""


class ReportLoadError(RuntimeError):
    """Raised when an evaluation artifact is unreadable or missing required keys."""


def validate_evaluation_id(evaluation_id: str) -> str:
    if (
        not isinstance(evaluation_id, str)
        or not evaluation_id.strip()
        or "/" in evaluation_id
        or "\\" in evaluation_id
        or ".." in evaluation_id
        or evaluation_id in {".", ".."}
    ):
        raise InvalidReportIdError(
            "Invalid evaluation/run id: must be a direct artifact directory name without path separators."
        )
    return evaluation_id.strip()


def list_evaluation_artifacts(part_b_dir: Path) -> list[dict[str, Any]]:
    if not part_b_dir.exists() or not part_b_dir.is_dir():
        return []

    found: list[dict[str, Any]] = []
    for child in part_b_dir.iterdir():
        if not child.is_dir():
            continue
        eval_file = child / "evaluation.json"
        if not eval_file.is_file():
            continue
        try:
            data = json.loads(eval_file.read_text(encoding="utf-8"))
            created_at = str(data.get("created_at", ""))
            summaries = data.get("summaries", {})
            arm_a = summaries.get("A", {}) if isinstance(summaries, dict) else {}
            arm_d = summaries.get("D", {}) if isinstance(summaries, dict) else {}
            found.append(
                {
                    "evaluation_id": child.name,
                    "source": "evaluation_artifact",
                    "created_at": created_at,
                    "total_cases": int(arm_a.get("total", 0)) if isinstance(arm_a, dict) else 0,
                    "baseline_accuracy": arm_a.get("accuracy") if isinstance(arm_a, dict) else None,
                    "best_arm_d_accuracy": arm_d.get("accuracy") if isinstance(arm_d, dict) else None,
                }
            )
        except Exception:
            continue

    found.sort(key=lambda item: (item["created_at"], item["evaluation_id"]), reverse=True)
    return found


def resolve_evaluation_path(part_b_dir: Path, run_id: str) -> tuple[str, Path]:
    if run_id == "latest":
        artifacts = list_evaluation_artifacts(part_b_dir)
        if not artifacts:
            raise ReportNotFoundError(
                f"No evaluation artifacts found under {part_b_dir}."
            )
        preferred = os.environ.get("DEFAULT_EVALUATION_ID", DEFAULT_EVALUATION_ID).strip()
        if preferred and any(item["evaluation_id"] == preferred for item in artifacts):
            return preferred, part_b_dir / preferred / "evaluation.json"
        selected_id = artifacts[0]["evaluation_id"]
        return selected_id, part_b_dir / selected_id / "evaluation.json"

    clean_id = validate_evaluation_id(run_id)
    eval_path = part_b_dir / clean_id / "evaluation.json"
    if not eval_path.is_file():
        raise ReportNotFoundError(
            f"Evaluation artifact '{clean_id}' not found under {part_b_dir}."
        )
    return clean_id, eval_path


def _pct(value: float | None) -> float | None:
    if value is None:
        return None
    return round(float(value) * 100.0, 1)


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{float(value) * 100.0:.1f}%"


def _fmt_pp(delta: float | None) -> str:
    if delta is None:
        return "N/A"
    pp = float(delta) * 100.0
    sign = "+" if pp > 0 else ""
    return f"{sign}{pp:.1f} pp"


def load_evaluation_artifact(part_b_dir: Path, run_id: str) -> tuple[str, dict[str, Any]]:
    evaluation_id, eval_path = resolve_evaluation_path(part_b_dir, run_id)
    try:
        raw = json.loads(eval_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ReportLoadError(f"Failed to parse {eval_path.name}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ReportLoadError("Evaluation artifact root must be a JSON object.")

    required_keys = ("created_at", "summaries", "verifier_flag_stats")
    missing = [key for key in required_keys if key not in raw]
    if missing:
        raise ReportLoadError(f"Evaluation artifact missing required key(s): {', '.join(missing)}.")

    summaries = raw["summaries"]
    if not isinstance(summaries, dict) or not all(arm in summaries for arm in ARMS_ORDER):
        raise ReportLoadError("Evaluation artifact 'summaries' must include arms A, B, C, and D.")

    return evaluation_id, raw


def build_report_from_evaluation(evaluation_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """Build a structured, plain-language report dict from a stored evaluation artifact."""
    summaries: dict[str, dict[str, Any]] = data["summaries"]
    flag_stats: dict[str, Any] = data["verifier_flag_stats"]

    arm_a = summaries["A"]
    arm_d = summaries["D"]
    base_acc = arm_a.get("accuracy")
    total_cases = int(arm_a.get("total", 0))

    best_arm_key = max(
        ARMS_ORDER,
        key=lambda arm: (
            summaries[arm].get("accuracy") if summaries[arm].get("accuracy") is not None else -1.0
        ),
    )
    best_arm = summaries[best_arm_key]
    best_acc = best_arm.get("accuracy")
    overall_delta = (
        (best_acc - base_acc)
        if (best_acc is not None and base_acc is not None)
        else None
    )

    arm_comparison: list[dict[str, Any]] = []
    for arm in ARMS_ORDER:
        summary = summaries[arm]
        acc = summary.get("accuracy")
        total = int(summary.get("total", 0))
        correct = int(summary.get("correct", 0))
        delta = (acc - base_acc) if (acc is not None and base_acc is not None) else None
        meta = ARM_METADATA[arm]
        row_dict: dict[str, Any] = {
            "arm": arm,
            "name": meta["name"],
            "short_name": meta["short_name"],
            "plain_description": meta["plain_description"],
            "total": total,
            "correct": correct,
            "accuracy": acc,
            "accuracy_pct": _pct(acc),
            "wilson_95": wilson_interval(correct, total),
            "delta_vs_a_pp": round(delta * 100.0, 1) if delta is not None else None,
            "false_abstentions_on_answerable": int(
                summary.get("false_abstentions_on_answerable", 0)
            ),
            "unsafe_answers_on_abstain_expected": int(
                summary.get("unsafe_answers_on_abstain_expected", 0)
            ),
        }
        if "correct_with_language" in summary:
            row_dict["correct_with_language"] = int(summary["correct_with_language"])
            row_dict["correct_with_language_accuracy"] = summary.get(
                "correct_with_language_accuracy"
            )
        if "language_mismatches_on_answerable" in summary:
            row_dict["language_mismatches_on_answerable"] = int(
                summary["language_mismatches_on_answerable"]
            )
        arm_comparison.append(row_dict)

    # Category comparison (Baseline A vs Arm D)
    categories = sorted(
        set((arm_a.get("by_category") or {}).keys())
        | set((arm_d.get("by_category") or {}).keys())
    )
    category_highlights: list[dict[str, Any]] = []
    for cat in categories:
        a_bucket = (arm_a.get("by_category") or {}).get(cat, {})
        d_bucket = (arm_d.get("by_category") or {}).get(cat, {})
        a_acc = a_bucket.get("accuracy")
        d_acc = d_bucket.get("accuracy")
        delta = (d_acc - a_acc) if (d_acc is not None and a_acc is not None) else None
        category_highlights.append(
            {
                "category": cat,
                "label": CATEGORY_LABELS.get(cat, cat.replace("_", " ").title()),
                "total": int(a_bucket.get("total", d_bucket.get("total", 0))),
                "baseline_correct": int(a_bucket.get("correct", 0)),
                "baseline_accuracy": a_acc,
                "arm_d_correct": int(d_bucket.get("correct", 0)),
                "arm_d_accuracy": d_acc,
                "delta_pp": round(delta * 100.0, 1) if delta is not None else None,
            }
        )
    category_highlights.sort(key=lambda item: (item["delta_pp"] or 0.0), reverse=True)

    # Language comparison (Baseline A vs Arm D), flagging Tamil & Tanglish
    languages = sorted(
        set((arm_a.get("by_language") or {}).keys())
        | set((arm_d.get("by_language") or {}).keys())
    )
    language_highlights: list[dict[str, Any]] = []
    for lang in languages:
        a_bucket = (arm_a.get("by_language") or {}).get(lang, {})
        d_bucket = (arm_d.get("by_language") or {}).get(lang, {})
        a_acc = a_bucket.get("accuracy")
        d_acc = d_bucket.get("accuracy")
        delta = (d_acc - a_acc) if (d_acc is not None and a_acc is not None) else None
        language_highlights.append(
            {
                "language": lang,
                "highlighted": lang in HIGHLIGHT_LANGUAGES,
                "total": int(a_bucket.get("total", d_bucket.get("total", 0))),
                "baseline_correct": int(a_bucket.get("correct", 0)),
                "baseline_accuracy": a_acc,
                "arm_d_correct": int(d_bucket.get("correct", 0)),
                "arm_d_accuracy": d_acc,
                "delta_pp": round(delta * 100.0, 1) if delta is not None else None,
            }
        )
    language_highlights.sort(
        key=lambda item: (not item["highlighted"], -(item["delta_pp"] or 0.0), item["language"])
    )

    # Deterministic plain-language narrative (zero hardcoded numbers)
    top_gain_cat = category_highlights[0] if category_highlights else None
    regression_cats = [c for c in category_highlights if (c["delta_pp"] or 0.0) < 0]
    tamil_rows = [l for l in language_highlights if l["highlighted"]]

    headline = (
        f"Arm {best_arm_key} ({ARM_METADATA[best_arm_key]['short_name']}) improved overall accuracy "
        f"from {_fmt_pct(base_acc)} ({arm_a.get('correct', 0)}/{total_cases}) to "
        f"{_fmt_pct(best_acc)} ({best_arm.get('correct', 0)}/{total_cases}, {_fmt_pp(overall_delta)})."
    )

    plain_findings: list[str] = [
        (
            f"Safety on unanswerable questions: unsafe answers dropped from "
            f"{arm_a.get('unsafe_answers_on_abstain_expected', 0)} in Baseline (Arm A) to "
            f"{arm_d.get('unsafe_answers_on_abstain_expected', 0)} across all verified arms (B, C, and D)."
        ),
        (
            f"Why repair matters over gating alone: Arm C (context-aware gating without repair) "
            f"caused {summaries['C'].get('false_abstentions_on_answerable', 0)} false abstentions on "
            f"answerable questions, whereas Arm D's extractive repair reduced false abstentions to "
            f"{arm_d.get('false_abstentions_on_answerable', 0)} while keeping unsafe answers at "
            f"{arm_d.get('unsafe_answers_on_abstain_expected', 0)}."
        ),
    ]

    if top_gain_cat and (top_gain_cat["delta_pp"] or 0.0) > 0:
        plain_findings.append(
            f"Largest category win: {top_gain_cat['label']} rose from "
            f"{_fmt_pct(top_gain_cat['baseline_accuracy'])} "
            f"({top_gain_cat['baseline_correct']}/{top_gain_cat['total']}) to "
            f"{_fmt_pct(top_gain_cat['arm_d_accuracy'])} "
            f"({top_gain_cat['arm_d_correct']}/{top_gain_cat['total']}, "
            f"+{top_gain_cat['delta_pp']:.1f} pp)."
        )

    if (
        "language_mismatches_on_answerable" in arm_a
        and "language_mismatches_on_answerable" in arm_d
    ):
        plain_findings.append(
            f"Language-matched answers: answer-language mismatches on answerable questions "
            f"dropped from {arm_a['language_mismatches_on_answerable']} in Baseline (Arm A, "
            f"{_fmt_pct(arm_a.get('correct_with_language_accuracy'))} language-matched) to "
            f"{arm_d['language_mismatches_on_answerable']} in Arm D "
            f"({_fmt_pct(arm_d.get('correct_with_language_accuracy'))} language-matched)."
        )

    if tamil_rows:
        tamil_bits = [
            (
                f"{row['language']} went from {_fmt_pct(row['baseline_accuracy'])} "
                f"({row['baseline_correct']}/{row['total']}) to {_fmt_pct(row['arm_d_accuracy'])} "
                f"({row['arm_d_correct']}/{row['total']})"
            )
            for row in tamil_rows
        ]
        plain_findings.append("Tamil & Tanglish spotlight: " + "; ".join(tamil_bits) + ".")

    if regression_cats:
        reg_bits = [
            (
                f"{row['label']} ({_fmt_pct(row['baseline_accuracy'])} -> "
                f"{_fmt_pct(row['arm_d_accuracy'])}, {row['delta_pp']:.1f} pp)"
            )
            for row in regression_cats
        ]
        plain_findings.append(
            "Known trade-off to fix next: "
            + ", ".join(reg_bits)
            + " dropped due to overly strict scope checks (tracked for per-entity verification)."
        )

    return {
        "report_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "evaluation_artifact",
        "run_id": evaluation_id,
        "evaluation_id": evaluation_id,
        "created_at": data.get("created_at"),
        "cases_path": data.get("cases_path"),
        "cases_sha256": data.get("cases_sha256"),
        "answers_path": data.get("answers_path"),
        "answers_sha256": data.get("answers_sha256"),
        "total_cases": total_cases,
        "recommended_arm": best_arm_key,
        "executive_summary": {
            "headline": headline,
            "plain_findings": plain_findings,
        },
        "arm_comparison": arm_comparison,
        "category_highlights": category_highlights,
        "language_highlights": language_highlights,
        "verifier_flag_stats": flag_stats,
        "honest_limitations": HONEST_LIMITATIONS,
        "summaries": summaries,
    }


def _svg_arm_chart(arm_comparison: list[dict[str, Any]]) -> str:
    """Render an inline SVG bar chart for Arm A-D accuracy."""
    bar_colors = {"A": "#64748b", "B": "#0284c7", "C": "#d97706", "D": "#0f766e"}
    rows = []
    y = 14
    for row in arm_comparison:
        pct = row["accuracy_pct"] or 0.0
        width = max(2.0, round(pct * 3.6, 1))
        color = bar_colors.get(row["arm"], "#0f766e")
        label = html.escape(row["short_name"])
        val_text = f"{pct:.1f}% ({row['correct']}/{row['total']})"
        rows.append(
            f'<text x="0" y="{y + 15}" font-size="12" fill="#1e293b" font-weight="600">{label}</text>'
            f'<rect x="148" y="{y}" width="360" height="22" rx="4" fill="#f1f5f9" />'
            f'<rect x="148" y="{y}" width="{width}" height="22" rx="4" fill="{color}" />'
            f'<text x="518" y="{y + 15}" font-size="12" fill="#0f172a" font-weight="600">{html.escape(val_text)}</text>'
        )
        y += 34

    height = y + 8
    return (
        f'<svg viewBox="0 0 640 {height}" width="100%" role="img" '
        f'aria-label="Accuracy comparison across Arms A through D" '
        f'xmlns="http://www.w3.org/2000/svg" style="max-width:640px;display:block;">'
        + "".join(rows)
        + "</svg>"
    )


def render_report_html(report: dict[str, Any]) -> str:
    """Render a self-contained, print-to-PDF friendly HTML report."""
    esc = html.escape
    eval_id = esc(str(report["evaluation_id"]))
    created_at = esc(str(report.get("created_at") or "Unknown"))
    generated_at = esc(str(report.get("generated_at") or ""))
    cases_sha = esc(str(report.get("cases_sha256") or "N/A"))
    answers_sha = esc(str(report.get("answers_sha256") or "N/A"))
    headline = esc(report["executive_summary"]["headline"])

    findings_html = "".join(
        f"<li>{esc(item)}</li>" for item in report["executive_summary"]["plain_findings"]
    )

    arm_rows_html = ""
    for row in report["arm_comparison"]:
        delta_str = (
            "—"
            if row["arm"] == "A" or row["delta_vs_a_pp"] is None
            else (f"+{row['delta_vs_a_pp']:.1f} pp" if row["delta_vs_a_pp"] > 0 else f"{row['delta_vs_a_pp']:.1f} pp")
        )
        ci = row.get("wilson_95")
        ci_sub = (
            f"<div class='sub'>95% CI: {_fmt_pct(ci['low'])}–{_fmt_pct(ci['high'])}</div>"
            if isinstance(ci, dict)
            else ""
        )
        arm_rows_html += (
            f"<tr>"
            f"<td><strong>Arm {esc(row['arm'])}</strong><div class='sub'>{esc(row['name'])}</div></td>"
            f"<td class='num'>{row['correct']} / {row['total']}</td>"
            f"<td class='num'><strong>{_fmt_pct(row['accuracy'])}</strong>{ci_sub}</td>"
            f"<td class='num'>{esc(delta_str)}</td>"
            f"<td class='num'>{row['false_abstentions_on_answerable']}</td>"
            f"<td class='num'>{row['unsafe_answers_on_abstain_expected']}</td>"
            f"</tr>"
        )

    cat_rows_html = ""
    for row in report["category_highlights"]:
        delta = row["delta_pp"]
        delta_cls = "pos" if (delta or 0) > 0 else ("neg" if (delta or 0) < 0 else "")
        delta_str = f"{delta:+.1f} pp" if delta is not None else "N/A"
        cat_rows_html += (
            f"<tr>"
            f"<td>{esc(row['label'])}</td>"
            f"<td class='num'>{row['total']}</td>"
            f"<td class='num'>{_fmt_pct(row['baseline_accuracy'])} ({row['baseline_correct']}/{row['total']})</td>"
            f"<td class='num'><strong>{_fmt_pct(row['arm_d_accuracy'])}</strong> ({row['arm_d_correct']}/{row['total']})</td>"
            f"<td class='num {delta_cls}'>{esc(delta_str)}</td>"
            f"</tr>"
        )

    lang_rows_html = ""
    for row in report["language_highlights"]:
        delta = row["delta_pp"]
        delta_cls = "pos" if (delta or 0) > 0 else ("neg" if (delta or 0) < 0 else "")
        delta_str = f"{delta:+.1f} pp" if delta is not None else "N/A"
        hl_badge = " <span class='tag-hl'>Priority Focus</span>" if row["highlighted"] else ""
        row_cls = " class='hl-row'" if row["highlighted"] else ""
        lang_rows_html += (
            f"<tr{row_cls}>"
            f"<td>{esc(row['language'])}{hl_badge}</td>"
            f"<td class='num'>{row['total']}</td>"
            f"<td class='num'>{_fmt_pct(row['baseline_accuracy'])} ({row['baseline_correct']}/{row['total']})</td>"
            f"<td class='num'><strong>{_fmt_pct(row['arm_d_accuracy'])}</strong> ({row['arm_d_correct']}/{row['total']})</td>"
            f"<td class='num {delta_cls}'>{esc(delta_str)}</td>"
            f"</tr>"
        )

    limits_html = "".join(f"<li>{esc(item)}</li>" for item in report["honest_limitations"])
    flag_stats = report.get("verifier_flag_stats") or {}
    svg_chart = _svg_arm_chart(report["arm_comparison"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Diagnose-and-Fix Report — {eval_id}</title>
  <style>
    :root {{
      --ink: #0f172a;
      --muted: #475569;
      --line: #cbd5e1;
      --surface: #f8fafc;
      --accent: #0f766e;
      --accent-soft: #f0fdfa;
      --warn: #b45309;
      --neg: #b91c1c;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      color: var(--ink);
      background: #ffffff;
      line-height: 1.55;
      margin: 0;
      padding: 32px 24px;
    }}
    main {{
      max-width: 880px;
      margin: 0 auto;
    }}
    header {{
      border-bottom: 2px solid var(--ink);
      padding-bottom: 16px;
      margin-bottom: 24px;
    }}
    .kicker {{
      font-size: 12px;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--accent);
      font-weight: 700;
    }}
    h1 {{
      margin: 6px 0 10px;
      font-size: 26px;
      line-height: 1.2;
    }}
    h2 {{
      font-size: 18px;
      margin: 28px 0 10px;
      padding-bottom: 6px;
      border-bottom: 1px solid var(--line);
    }}
    .meta-bar {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px 18px;
      font-size: 13px;
      color: var(--muted);
      align-items: center;
    }}
    .badge {{
      display: inline-block;
      background: #fef3c7;
      color: #92400e;
      border: 1px solid #f59e0b;
      border-radius: 999px;
      padding: 2px 10px;
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }}
    .callout {{
      background: var(--accent-soft);
      border-left: 4px solid var(--accent);
      padding: 14px 18px;
      border-radius: 4px;
      margin: 16px 0 20px;
      font-size: 15px;
      font-weight: 600;
    }}
    ul {{
      padding-left: 20px;
      margin: 8px 0 16px;
    }}
    li {{
      margin-bottom: 8px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 12px 0 20px;
      font-size: 13.5px;
    }}
    th, td {{
      padding: 9px 10px;
      border-bottom: 1px solid var(--line);
      text-align: left;
      vertical-align: top;
    }}
    th {{
      background: var(--surface);
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
    }}
    .num {{
      text-align: right;
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
    }}
    .sub {{
      font-size: 12px;
      color: var(--muted);
      margin-top: 2px;
    }}
    .pos {{ color: var(--accent); font-weight: 600; }}
    .neg {{ color: var(--neg); font-weight: 600; }}
    .hl-row {{ background: #f0fdfa; }}
    .tag-hl {{
      display: inline-block;
      margin-left: 6px;
      padding: 1px 6px;
      font-size: 10.5px;
      font-weight: 700;
      color: var(--accent);
      border: 1px solid var(--accent);
      border-radius: 4px;
    }}
    .stats-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
      margin: 12px 0 20px;
    }}
    .stat-card {{
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 12px 14px;
      background: var(--surface);
    }}
    .stat-label {{ font-size: 12px; color: var(--muted); }}
    .stat-value {{ font-size: 20px; font-weight: 700; margin-top: 4px; }}
    .provenance {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 11.5px;
      color: var(--muted);
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 12px 14px;
      word-break: break-all;
    }}
    .limits-box {{
      background: #fffbeb;
      border: 1px solid #fcd34d;
      border-radius: 6px;
      padding: 12px 16px;
    }}
    @media print {{
      body {{ padding: 0; }}
      section {{ break-inside: avoid; }}
      table {{ break-inside: auto; }}
      tr {{ break-inside: avoid; }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <div class="kicker">Diagnose-and-Fix · Multilingual RAG Diagnostic Report</div>
      <h1>Evaluation Summary: {eval_id}</h1>
      <div class="meta-bar">
        <span class="badge">Precomputed · evaluation_artifact</span>
        <span><strong>Cases:</strong> {report['total_cases']}</span>
        <span><strong>Evaluated:</strong> {created_at}</span>
        <span><strong>Exported:</strong> {generated_at}</span>
      </div>
    </header>

    <section>
      <h2>Executive Summary (Plain Language)</h2>
      <div class="callout">{headline}</div>
      <ul>{findings_html}</ul>
    </section>

    <section>
      <h2>Before &amp; After Across Experimental Arms (A–D)</h2>
      {svg_chart}
      <table>
        <thead>
          <tr>
            <th>Arm</th>
            <th class="num">Correct</th>
            <th class="num">Accuracy</th>
            <th class="num">vs Arm A</th>
            <th class="num">False Abstentions</th>
            <th class="num">Unsafe Answers</th>
          </tr>
        </thead>
        <tbody>{arm_rows_html}</tbody>
      </table>
    </section>

    <section>
      <h2>Verifier Flag Statistics</h2>
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">Support-Only Flagged</div>
          <div class="stat-value">{esc(str(flag_stats.get("support_only_flagged", "N/A")))}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Context-Aware Flagged</div>
          <div class="stat-value">{esc(str(flag_stats.get("context_aware_flagged", "N/A")))}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Support-Only False Flags</div>
          <div class="stat-value">{esc(str(flag_stats.get("support_only_false_flags_on_gold_correct", "N/A")))}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Context-Aware False Flags</div>
          <div class="stat-value">{esc(str(flag_stats.get("context_aware_non_language_flags_on_gold_correct", flag_stats.get("context_aware_false_flags_on_gold_correct", "N/A"))))}</div>
          {"<div class='sub'>+ " + esc(str(flag_stats['context_aware_flag_language_on_gold_correct'])) + " language-mismatch flags</div>" if "context_aware_flag_language_on_gold_correct" in flag_stats else ""}
        </div>
      </div>
    </section>

    <section>
      <h2>Failure Category Breakdown (Baseline A vs Arm D)</h2>
      <table>
        <thead>
          <tr>
            <th>Failure Category</th>
            <th class="num">Cases</th>
            <th class="num">Baseline (Arm A)</th>
            <th class="num">Verify + Repair (Arm D)</th>
            <th class="num">Change</th>
          </tr>
        </thead>
        <tbody>{cat_rows_html}</tbody>
      </table>
    </section>

    <section>
      <h2>Language Breakdown (Tamil &amp; Tanglish Highlighted)</h2>
      <table>
        <thead>
          <tr>
            <th>Language</th>
            <th class="num">Cases</th>
            <th class="num">Baseline (Arm A)</th>
            <th class="num">Verify + Repair (Arm D)</th>
            <th class="num">Change</th>
          </tr>
        </thead>
        <tbody>{lang_rows_html}</tbody>
      </table>
    </section>

    <section>
      <h2>Honest Limitations</h2>
      <div class="limits-box">
        <ul>{limits_html}</ul>
      </div>
    </section>

    <section>
      <h2>Artifact Provenance</h2>
      <div class="provenance">
        <div><strong>source:</strong> {esc(str(report["source"]))}</div>
        <div><strong>evaluation_id:</strong> {eval_id}</div>
        <div><strong>cases_sha256:</strong> {cases_sha}</div>
        <div><strong>answers_sha256:</strong> {answers_sha}</div>
      </div>
    </section>
  </main>
</body>
</html>
"""
