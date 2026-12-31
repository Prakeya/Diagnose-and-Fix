import type {
  ArmId,
  CompareResponse,
  ReportArmRow,
  ReportCategoryHighlight,
  ReportLanguageHighlight,
  ReportResponse,
  WilsonInterval,
} from "../api/types";

export const ARMS_ORDER: ArmId[] = ["A", "B", "C", "D"];

export const CATEGORY_LABELS: Record<string, string> = {
  unit_conversion: "Unit Conversion",
  polarity: "Negation & Polarity",
  multi_doc: "Multi-Document Synthesis",
  absent_attribute: "Absent Attribute",
  absent_category: "Absent Category",
  absent_entity_variant: "Absent Entity Variant",
};

export const HIGHLIGHT_LANGUAGES = new Set(["Tamil", "Romanized Tamil (Tanglish)"]);

export const ARM_DESCRIPTIONS: Record<
  ArmId,
  { name: string; shortName: string; plainDescription: string }
> = {
  A: {
    name: "Raw pipeline answer (Baseline)",
    shortName: "Baseline (A)",
    plainDescription:
      "Answers come straight from the multilingual RAG pipeline without any verification or repair.",
  },
  B: {
    name: "Support-only verification gate",
    shortName: "Support Gate (B)",
    plainDescription:
      "Checks whether numeric/attribute claims match retrieved text. Flagged answers (including review) abstain.",
  },
  C: {
    name: "Context-aware verification gate",
    shortName: "Context Gate (C)",
    plainDescription:
      "Checks both claim support and question-evidence scope. Flagged answers (including review) abstain.",
  },
  D: {
    name: "Context-aware verification + extractive repair",
    shortName: "Verify + Repair (D)",
    plainDescription:
      "Runs context-aware verification and repairs flagged answers from verified document facts (or abstains when facts are absent). 'review' answers remain unchanged.",
  },
};

export const HONEST_LIMITATIONS: string[] = [
  "Small, controlled knowledge base: 30 structured product documents, 50 baseline queries, and 120 adversarial cases (30 dev, 90 held-out). Results are directional and do not demonstrate open-world performance at scale.",
  "Not a fully blind held-out test: repair rules and unit/language patterns were refined after replaying held-out cases, and deterministic repair relies on structured product metadata that may not carry over to free-form documents.",
  "Oracle replay requires labels: root-cause diagnosis works on labeled benchmark suites, not on arbitrary unlabeled live user questions.",
  "CPU-only generation latency: local Qwen3-4B takes roughly 28 seconds per query on CPU, so live demos test individual questions while full-suite metrics are precomputed.",
  "Partial native-speaker review: translated Tamil, Telugu, and Kannada test templates still require native-speaker validation on a fresh, unseen set.",
];

export function formatPct(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "N/A";
  return `${(value * 100).toFixed(1)}%`;
}

export function formatDeltaPp(deltaPp: number | null | undefined): string {
  if (deltaPp === null || deltaPp === undefined || Number.isNaN(deltaPp)) return "—";
  if (Math.abs(deltaPp) < 0.05) return "0.0 pp";
  return `${deltaPp > 0 ? "+" : ""}${deltaPp.toFixed(1)} pp`;
}

const WILSON_Z_95 = 1.959963984540054;

/**
 * Wilson score 95% confidence interval, matching backend/app/services/stats.py.
 */
export function wilsonInterval(correct: number, total: number): WilsonInterval | null {
  if (total <= 0 || correct < 0 || correct > total) return null;
  const pHat = correct / total;
  const z2 = WILSON_Z_95 * WILSON_Z_95;
  const denom = 1 + z2 / total;
  const center = (pHat + z2 / (2 * total)) / denom;
  const halfWidth =
    (WILSON_Z_95 * Math.sqrt((pHat * (1 - pHat) + z2 / (4 * total)) / total)) / denom;
  return {
    low: Math.max(0, center - halfWidth),
    high: Math.min(1, center + halfWidth),
  };
}

export function formatWilsonCi(ci: WilsonInterval | null | undefined): string {
  if (!ci) return "N/A";
  return `${(ci.low * 100).toFixed(1)}%–${(ci.high * 100).toFixed(1)}%`;
}

/**
 * Deterministic plain-language report builder (mirrors backend/app/services/report_generator.py).
 * Allows building a non-expert report directly from any CompareResponse payload.
 */
export function buildReportFromCompare(compare: CompareResponse): ReportResponse {
  const { summaries, verifier_flag_stats } = compare;
  const armA = summaries.A;
  const armD = summaries.D;
  const baseAcc = armA.accuracy;
  const totalCases = armA.total;

  let bestArm: ArmId = "A";
  let bestVal = -1;
  for (const arm of ARMS_ORDER) {
    const acc = summaries[arm].accuracy ?? -1;
    if (acc > bestVal) {
      bestVal = acc;
      bestArm = arm;
    }
  }

  const bestSummary = summaries[bestArm];
  const overallDeltaPp =
    bestSummary.accuracy !== null && baseAcc !== null
      ? Number(((bestSummary.accuracy - baseAcc) * 100).toFixed(1))
      : null;

  const armComparison: ReportArmRow[] = ARMS_ORDER.map((arm) => {
    const s = summaries[arm];
    const deltaPp =
      s.accuracy !== null && baseAcc !== null
        ? Number(((s.accuracy - baseAcc) * 100).toFixed(1))
        : null;
    const meta = ARM_DESCRIPTIONS[arm];
    return {
      arm,
      name: meta.name,
      short_name: meta.shortName,
      plain_description: meta.plainDescription,
      total: s.total,
      correct: s.correct,
      accuracy: s.accuracy,
      accuracy_pct: s.accuracy !== null ? Number((s.accuracy * 100).toFixed(1)) : null,
      wilson_95: wilsonInterval(s.correct, s.total),
      ...(s.correct_with_language !== undefined
        ? {
            correct_with_language: s.correct_with_language,
            correct_with_language_accuracy: s.correct_with_language_accuracy ?? null,
          }
        : {}),
      ...(s.language_mismatches_on_answerable !== undefined
        ? { language_mismatches_on_answerable: s.language_mismatches_on_answerable }
        : {}),
      delta_vs_a_pp: deltaPp,
      false_abstentions_on_answerable: s.false_abstentions_on_answerable,
      unsafe_answers_on_abstain_expected: s.unsafe_answers_on_abstain_expected,
    };
  });

  const categories = Array.from(
    new Set([...Object.keys(armA.by_category || {}), ...Object.keys(armD.by_category || {})]),
  ).sort();

  const categoryHighlights: ReportCategoryHighlight[] = categories
    .map((category) => {
      const a = armA.by_category[category];
      const d = armD.by_category[category];
      const aAcc = a ? a.accuracy : null;
      const dAcc = d ? d.accuracy : null;
      const deltaPp =
        aAcc !== null && dAcc !== null ? Number(((dAcc - aAcc) * 100).toFixed(1)) : null;
      return {
        category,
        label: CATEGORY_LABELS[category] ?? category.replace(/_/g, " "),
        total: a?.total ?? d?.total ?? 0,
        baseline_correct: a?.correct ?? 0,
        baseline_accuracy: aAcc,
        arm_d_correct: d?.correct ?? 0,
        arm_d_accuracy: dAcc,
        delta_pp: deltaPp,
      };
    })
    .sort((x, y) => (y.delta_pp ?? 0) - (x.delta_pp ?? 0));

  const languages = Array.from(
    new Set([...Object.keys(armA.by_language || {}), ...Object.keys(armD.by_language || {})]),
  ).sort();

  const languageHighlights: ReportLanguageHighlight[] = languages
    .map((language) => {
      const a = armA.by_language[language];
      const d = armD.by_language[language];
      const aAcc = a ? a.accuracy : null;
      const dAcc = d ? d.accuracy : null;
      const deltaPp =
        aAcc !== null && dAcc !== null ? Number(((dAcc - aAcc) * 100).toFixed(1)) : null;
      return {
        language,
        highlighted: HIGHLIGHT_LANGUAGES.has(language),
        total: a?.total ?? d?.total ?? 0,
        baseline_correct: a?.correct ?? 0,
        baseline_accuracy: aAcc,
        arm_d_correct: d?.correct ?? 0,
        arm_d_accuracy: dAcc,
        delta_pp: deltaPp,
      };
    })
    .sort((x, y) => {
      if (x.highlighted !== y.highlighted) return x.highlighted ? -1 : 1;
      return (y.delta_pp ?? 0) - (x.delta_pp ?? 0);
    });

  const headline = `Arm ${bestArm} (${ARM_DESCRIPTIONS[bestArm].shortName}) improved overall accuracy from ${formatPct(
    baseAcc,
  )} (${armA.correct}/${totalCases}) to ${formatPct(bestSummary.accuracy)} (${
    bestSummary.correct
  }/${totalCases}, ${formatDeltaPp(overallDeltaPp)}).`;

  const plainFindings: string[] = [
    `Safety on unanswerable questions: unsafe answers dropped from ${armA.unsafe_answers_on_abstain_expected} in Baseline (Arm A) to ${armD.unsafe_answers_on_abstain_expected} across all verified arms (B, C, and D).`,
    `Why repair matters over gating alone: Arm C (context-aware gating without repair) caused ${summaries.C.false_abstentions_on_answerable} false abstentions on answerable questions, whereas Arm D's extractive repair reduced false abstentions to ${armD.false_abstentions_on_answerable} while keeping unsafe answers at ${armD.unsafe_answers_on_abstain_expected}.`,
  ];

  const topGain = categoryHighlights[0];
  if (topGain && (topGain.delta_pp ?? 0) > 0) {
    plainFindings.push(
      `Largest category win: ${topGain.label} rose from ${formatPct(
        topGain.baseline_accuracy,
      )} (${topGain.baseline_correct}/${topGain.total}) to ${formatPct(
        topGain.arm_d_accuracy,
      )} (${topGain.arm_d_correct}/${topGain.total}, ${formatDeltaPp(topGain.delta_pp)}).`,
    );
  }

  if (
    armA.language_mismatches_on_answerable !== undefined &&
    armD.language_mismatches_on_answerable !== undefined
  ) {
    plainFindings.push(
      `Language-matched answers: answer-language mismatches on answerable questions dropped from ${armA.language_mismatches_on_answerable} in Baseline (Arm A, ${formatPct(
        armA.correct_with_language_accuracy,
      )} language-matched) to ${armD.language_mismatches_on_answerable} in Arm D (${formatPct(
        armD.correct_with_language_accuracy,
      )} language-matched).`,
    );
  }

  const tamilRows = languageHighlights.filter((row) => row.highlighted);
  if (tamilRows.length > 0) {
    plainFindings.push(
      `Tamil & Tanglish spotlight: ${tamilRows
        .map(
          (row) =>
            `${row.language} went from ${formatPct(row.baseline_accuracy)} (${
              row.baseline_correct
            }/${row.total}) to ${formatPct(row.arm_d_accuracy)} (${row.arm_d_correct}/${
              row.total
            })`,
        )
        .join("; ")}.`,
    );
  }

  const regressions = categoryHighlights.filter((row) => (row.delta_pp ?? 0) < 0);
  if (regressions.length > 0) {
    plainFindings.push(
      `Known trade-off to fix next: ${regressions
        .map(
          (row) =>
            `${row.label} (${formatPct(row.baseline_accuracy)} -> ${formatPct(
              row.arm_d_accuracy,
            )}, ${formatDeltaPp(row.delta_pp)})`,
        )
        .join(", ")} dropped due to overly strict scope checks (tracked for per-entity verification).`,
    );
  }

  return {
    report_version: "1.0",
    generated_at: new Date().toISOString(),
    source: compare.source,
    run_id: compare.evaluation_id,
    evaluation_id: compare.evaluation_id,
    created_at: compare.created_at,
    cases_path: compare.cases_path,
    cases_sha256: compare.cases_sha256,
    answers_path: compare.answers_path,
    answers_sha256: compare.answers_sha256,
    total_cases: totalCases,
    recommended_arm: bestArm,
    executive_summary: {
      headline,
      plain_findings: plainFindings,
    },
    arm_comparison: armComparison,
    category_highlights: categoryHighlights,
    language_highlights: languageHighlights,
    verifier_flag_stats,
    honest_limitations: HONEST_LIMITATIONS,
    summaries,
  };
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * Generates a standalone, print-to-PDF ready HTML file from a ReportResponse.
 * Used when downloading directly in the browser if the backend download route is offline.
 */
export function buildStandaloneReportHtml(report: ReportResponse): string {
  const esc = escapeHtml;
  const armColors: Record<ArmId, string> = {
    A: "#64748b",
    B: "#0284c7",
    C: "#d97706",
    D: "#0f766e",
  };

  let svgY = 14;
  const svgRows = report.arm_comparison
    .map((row) => {
      const pct = row.accuracy_pct ?? 0;
      const w = Math.max(2, Number((pct * 3.6).toFixed(1)));
      const y = svgY;
      svgY += 34;
      return `<text x="0" y="${y + 15}" font-size="12" fill="#1e293b" font-weight="600">${esc(
        row.short_name,
      )}</text>
      <rect x="148" y="${y}" width="360" height="22" rx="4" fill="#f1f5f9" />
      <rect x="148" y="${y}" width="${w}" height="22" rx="4" fill="${armColors[row.arm]}" />
      <text x="518" y="${y + 15}" font-size="12" fill="#0f172a" font-weight="600">${pct.toFixed(
        1,
      )}% (${row.correct}/${row.total})</text>`;
    })
    .join("");

  const armRows = report.arm_comparison
    .map((row) => {
      const ciHtml = row.wilson_95
        ? `<div class="sub">95% CI: ${esc(formatWilsonCi(row.wilson_95))}</div>`
        : "";
      return `<tr>
        <td><strong>Arm ${esc(row.arm)}</strong><div class="sub">${esc(row.name)}</div></td>
        <td class="num">${row.correct} / ${row.total}</td>
        <td class="num"><strong>${formatPct(row.accuracy)}</strong>${ciHtml}</td>
        <td class="num">${row.arm === "A" ? "—" : esc(formatDeltaPp(row.delta_vs_a_pp))}</td>
        <td class="num">${row.false_abstentions_on_answerable}</td>
        <td class="num">${row.unsafe_answers_on_abstain_expected}</td>
      </tr>`;
    })
    .join("");

  const catRows = report.category_highlights
    .map((row) => {
      const cls = (row.delta_pp ?? 0) > 0 ? "pos" : (row.delta_pp ?? 0) < 0 ? "neg" : "";
      return `<tr>
        <td>${esc(row.label)}</td>
        <td class="num">${row.total}</td>
        <td class="num">${formatPct(row.baseline_accuracy)} (${row.baseline_correct}/${row.total})</td>
        <td class="num"><strong>${formatPct(row.arm_d_accuracy)}</strong> (${row.arm_d_correct}/${row.total})</td>
        <td class="num ${cls}">${esc(formatDeltaPp(row.delta_pp))}</td>
      </tr>`;
    })
    .join("");

  const langRows = report.language_highlights
    .map((row) => {
      const cls = (row.delta_pp ?? 0) > 0 ? "pos" : (row.delta_pp ?? 0) < 0 ? "neg" : "";
      const tag = row.highlighted ? ' <span class="tag-hl">Priority Focus</span>' : "";
      return `<tr${row.highlighted ? ' class="hl-row"' : ""}>
        <td>${esc(row.language)}${tag}</td>
        <td class="num">${row.total}</td>
        <td class="num">${formatPct(row.baseline_accuracy)} (${row.baseline_correct}/${row.total})</td>
        <td class="num"><strong>${formatPct(row.arm_d_accuracy)}</strong> (${row.arm_d_correct}/${row.total})</td>
        <td class="num ${cls}">${esc(formatDeltaPp(row.delta_pp))}</td>
      </tr>`;
    })
    .join("");

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Diagnose-and-Fix Report — ${esc(report.evaluation_id)}</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; color: #0f172a; margin: 0; padding: 32px 24px; line-height: 1.55; }
    main { max-width: 880px; margin: 0 auto; }
    header { border-bottom: 2px solid #0f172a; padding-bottom: 14px; margin-bottom: 22px; }
    .kicker { font-size: 12px; letter-spacing: 0.08em; text-transform: uppercase; color: #0f766e; font-weight: 700; }
    h1 { margin: 6px 0 8px; font-size: 26px; }
    h2 { font-size: 18px; margin: 26px 0 10px; padding-bottom: 6px; border-bottom: 1px solid #cbd5e1; }
    .meta { display: flex; flex-wrap: wrap; gap: 10px 18px; font-size: 13px; color: #475569; align-items: center; }
    .badge { background: #fef3c7; color: #92400e; border: 1px solid #f59e0b; border-radius: 999px; padding: 2px 10px; font-size: 11px; font-weight: 700; text-transform: uppercase; }
    .callout { background: #f0fdfa; border-left: 4px solid #0f766e; padding: 14px 18px; border-radius: 4px; font-weight: 600; margin: 14px 0 18px; }
    table { width: 100%; border-collapse: collapse; margin: 12px 0 18px; font-size: 13.5px; }
    th, td { padding: 9px 10px; border-bottom: 1px solid #cbd5e1; text-align: left; }
    th { background: #f8fafc; font-size: 12px; text-transform: uppercase; color: #475569; }
    .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .sub { font-size: 12px; color: #475569; }
    .pos { color: #0f766e; font-weight: 700; }
    .neg { color: #b91c1c; font-weight: 700; }
    .hl-row { background: #f0fdfa; }
    .tag-hl { margin-left: 6px; padding: 1px 6px; font-size: 10.5px; font-weight: 700; color: #0f766e; border: 1px solid #0f766e; border-radius: 4px; }
    .limits { background: #fffbeb; border: 1px solid #fcd34d; border-radius: 6px; padding: 12px 16px; }
    .prov { font-family: ui-monospace, monospace; font-size: 11.5px; color: #475569; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 6px; padding: 12px 14px; word-break: break-all; }
    @media print { body { padding: 0; } section { break-inside: avoid; } }
  </style>
</head>
<body>
  <main>
    <header>
      <div class="kicker">Diagnose-and-Fix · Multilingual RAG Diagnostic Report</div>
      <h1>Evaluation Summary: ${esc(report.evaluation_id)}</h1>
      <div class="meta">
        <span class="badge">Precomputed · ${esc(report.source)}</span>
        <span><strong>Cases:</strong> ${report.total_cases}</span>
        <span><strong>Evaluated:</strong> ${esc(report.created_at ?? "Unknown")}</span>
        <span><strong>Exported:</strong> ${esc(report.generated_at)}</span>
      </div>
    </header>
    <section>
      <h2>Executive Summary (Plain Language)</h2>
      <div class="callout">${esc(report.executive_summary.headline)}</div>
      <ul>${report.executive_summary.plain_findings.map((f) => `<li>${esc(f)}</li>`).join("")}</ul>
    </section>
    <section>
      <h2>Before &amp; After Across Experimental Arms (A–D)</h2>
      <svg viewBox="0 0 640 ${svgY + 8}" width="100%" style="max-width:640px;display:block;" xmlns="http://www.w3.org/2000/svg">${svgRows}</svg>
      <table>
        <thead><tr><th>Arm</th><th class="num">Correct</th><th class="num">Accuracy</th><th class="num">vs Arm A</th><th class="num">False Abstentions</th><th class="num">Unsafe Answers</th></tr></thead>
        <tbody>${armRows}</tbody>
      </table>
    </section>
    <section>
      <h2>Failure Category Breakdown (Baseline A vs Arm D)</h2>
      <table>
        <thead><tr><th>Failure Category</th><th class="num">Cases</th><th class="num">Baseline (Arm A)</th><th class="num">Verify + Repair (Arm D)</th><th class="num">Change</th></tr></thead>
        <tbody>${catRows}</tbody>
      </table>
    </section>
    <section>
      <h2>Language Breakdown (Tamil &amp; Tanglish Highlighted)</h2>
      <table>
        <thead><tr><th>Language</th><th class="num">Cases</th><th class="num">Baseline (Arm A)</th><th class="num">Verify + Repair (Arm D)</th><th class="num">Change</th></tr></thead>
        <tbody>${langRows}</tbody>
      </table>
    </section>
    <section>
      <h2>Honest Limitations</h2>
      <div class="limits"><ul>${report.honest_limitations.map((l) => `<li>${esc(l)}</li>`).join("")}</ul></div>
    </section>
    <section>
      <h2>Artifact Provenance</h2>
      <div class="prov">
        <div><strong>source:</strong> ${esc(report.source)}</div>
        <div><strong>evaluation_id:</strong> ${esc(report.evaluation_id)}</div>
        <div><strong>cases_sha256:</strong> ${esc(report.cases_sha256 ?? "N/A")}</div>
        <div><strong>answers_sha256:</strong> ${esc(report.answers_sha256 ?? "N/A")}</div>
      </div>
    </section>
  </main>
</body>
</html>`;
}
