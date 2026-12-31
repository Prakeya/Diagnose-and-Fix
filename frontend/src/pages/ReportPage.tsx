import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Download, FileJson2, Printer, RefreshCw } from "lucide-react";
import { fetchReport, fetchReportList, getReportDownloadUrl } from "../api/client";
import { CONTRACT_COMPARE_FIXTURE } from "../api/contractFixtures";
import type { ArmId, ReportListItem, ReportResponse } from "../api/types";
import { AccuracyMeter } from "../components/AccuracyMeter";
import { DataSourceNotice } from "../components/DataSourceNotice";
import { SourceBadge } from "../components/SourceBadge";
import { LoadingState } from "../components/StateViews";
import { useTheme } from "../context/ThemeContext";
import {
  buildReportFromCompare,
  buildStandaloneReportHtml,
  formatDeltaPp,
  formatPct,
  formatWilsonCi,
} from "../utils/reportBuilder";

const ARM_COLORS_LIGHT: Record<ArmId, string> = {
  A: "#64748B",
  B: "#2563EB",
  C: "#D97706",
  D: "#059669",
};

const ARM_COLORS_DARK: Record<ArmId, string> = {
  A: "#94A3B8",
  B: "#60A5FA",
  C: "#FBBF24",
  D: "#34D399",
};

export function ReportPage() {
  const { theme } = useTheme();
  const isDark = theme === "dark";
  const armColor = (arm: ArmId) => (isDark ? ARM_COLORS_DARK[arm] : ARM_COLORS_LIGHT[arm]);
  const focusColor = isDark ? "#F472B6" : "#BE185D";

  const [reports, setReports] = useState<ReportListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("latest");
  const [report, setReport] = useState<ReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [usingContractSample, setUsingContractSample] = useState(false);
  const [fallbackNote, setFallbackNote] = useState<string | null>(null);

  const loadReport = useCallback((runId: string, isManual = false) => {
    const controller = new AbortController();
    if (isManual) setRefreshing(true);
    else setLoading(true);
    setFallbackNote(null);

    Promise.all([
      fetchReportList(controller.signal).catch(() => ({
        source: "evaluation_artifact" as const,
        reports: [],
      })),
      fetchReport(runId, controller.signal),
    ])
      .then(([listRes, reportRes]) => {
        setReports(listRes.reports);
        setReport(reportRes);
        setUsingContractSample(false);
        setLoading(false);
        setRefreshing(false);
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setReport(buildReportFromCompare(CONTRACT_COMPARE_FIXTURE));
        setReports([]);
        setUsingContractSample(true);
        setFallbackNote(
          `Backend /api/report/${runId} has no mounted evaluation artifact yet; compiled deterministically from docs/api_contract.md (eval_heldout_full_90).`,
        );
        setLoading(false);
        setRefreshing(false);
      });

    return () => controller.abort();
  }, []);

  useEffect(() => {
    return loadReport(selectedId, false);
  }, [loadReport, selectedId]);

  const handleDownloadHtml = () => {
    if (!report) return;
    if (!usingContractSample) {
      window.location.href = getReportDownloadUrl(report.evaluation_id, "html");
      return;
    }

    const htmlDoc = buildStandaloneReportHtml(report);
    const blob = new Blob([htmlDoc], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `diagnose-fix-report-${report.evaluation_id}.html`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  };

  const handleDownloadJson = () => {
    if (!report) return;
    if (!usingContractSample) {
      window.location.href = getReportDownloadUrl(report.evaluation_id, "json");
      return;
    }

    const jsonText = JSON.stringify(report, null, 2);
    const blob = new Blob([jsonText], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `diagnose-fix-report-${report.evaluation_id}.json`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  };

  if (loading || !report) {
    return <LoadingState message="Compiling plain-language diagnostic report…" />;
  }

  const baselineArm = report.arm_comparison.find((r) => r.arm === "A");
  const recommendedRow = report.arm_comparison.find((r) => r.arm === report.recommended_arm);

  return (
    <div className="page-gutter py-8">
      <div className="mx-auto max-w-5xl space-y-6">
        {/* Top Action Bar */}
        <div className="no-print surface-card flex flex-wrap items-center justify-between gap-3 rounded-xl px-5 py-3.5">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
            <SourceBadge source={report.source} isContractSample={usingContractSample} />
            {reports.length > 0 ? (
              <label className="inline-flex items-center gap-2 border-l border-line pl-4 text-xs text-muted">
                <span>Artifact:</span>
                <select
                  value={report.evaluation_id}
                  onChange={(e) => setSelectedId(e.target.value)}
                  className="rounded-md border border-line bg-canvas px-2.5 py-1 font-mono text-xs text-ink"
                >
                  {reports.map((item) => (
                    <option key={item.evaluation_id} value={item.evaluation_id}>
                      {item.evaluation_id} ({item.total_cases} cases)
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <span className="border-l border-line pl-4 font-mono text-ink-2">
                {report.evaluation_id}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => loadReport(selectedId, true)}
              disabled={refreshing}
              className="fx-fill inline-flex items-center gap-1.5 rounded-lg border border-line bg-canvas px-3.5 py-2 text-xs font-semibold text-ink"
            >
              <RefreshCw size={13} className={refreshing ? "animate-spin" : ""} />
              Refresh
            </button>
            <button
              type="button"
              onClick={handleDownloadJson}
              className="fx-fill inline-flex items-center gap-1.5 rounded-lg border border-line bg-canvas px-3.5 py-2 text-xs font-semibold text-ink"
            >
              <FileJson2 size={13} />
              JSON
            </button>
            <button
              type="button"
              onClick={() => window.print()}
              className="fx-fill inline-flex items-center gap-1.5 rounded-lg border border-line bg-canvas px-3.5 py-2 text-xs font-semibold text-ink"
            >
              <Printer size={13} />
              Print / Save PDF
            </button>
            <button
              type="button"
              onClick={handleDownloadHtml}
              className="fx-magnet inline-flex items-center gap-1.5 rounded-lg bg-brand px-4 py-2 text-xs font-semibold text-white"
            >
              <Download size={13} />
              Download HTML
            </button>
          </div>
        </div>

        {fallbackNote && (
          <DataSourceNotice
            message={fallbackNote}
            onRetry={() => loadReport(selectedId, true)}
            isRefreshing={refreshing}
          />
        )}

        {/* Official Printable Diagnostic Document Sheet */}
        <article className="print-sheet surface-card rounded-xl p-6 sm:p-10">
          <header className="border-b-2 border-brand pb-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="label-mono font-semibold text-brand">
                  Diagnose / Fix · Diagnostic Summary
                </p>
                <h1 className="mt-1.5 text-2xl font-bold tracking-tight text-ink sm:text-3xl">
                  Multilingual RAG Evaluation Report
                </h1>
                <p className="mt-1 text-sm text-muted">
                  Plain-language summary generated deterministically from stored artifacts — no
                  extra LLM call.
                </p>
              </div>
              <div className="border-l-2 border-l-good bg-good-soft px-3.5 py-2 text-right font-mono">
                <div className="text-[10px] tracking-wider text-muted uppercase">Recommended</div>
                <div className="text-sm font-bold text-good">Arm {report.recommended_arm}</div>
              </div>
            </div>

            <dl className="mt-5 grid grid-cols-1 gap-x-6 gap-y-2 border-l-3 border-l-warn bg-subtle px-4 py-3 font-mono text-xs sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <dt className="text-muted">Evaluation ID</dt>
                <dd className="mt-0.5 font-semibold text-ink">{report.evaluation_id}</dd>
              </div>
              <div>
                <dt className="text-muted">Data Source</dt>
                <dd className="mt-0.5 font-semibold text-ink">{report.source}</dd>
              </div>
              <div>
                <dt className="text-muted">Evaluated Cases</dt>
                <dd className="tabular mt-0.5 font-semibold text-ink">{report.total_cases}</dd>
              </div>
              <div>
                <dt className="text-muted">Created</dt>
                <dd className="mt-0.5 font-semibold text-ink">
                  {report.created_at ? report.created_at.slice(0, 10) : "Unknown"}
                </dd>
              </div>
            </dl>
          </header>

          {/* 4 Summary Boxes */}
          <section className="mt-7 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div
              className="rounded-lg border border-t-3 border-line bg-canvas p-3.5 text-center"
              style={{ borderTopColor: armColor("A") }}
            >
              <p className="text-xs text-muted">Baseline (Arm A)</p>
              <p className="tabular mt-1 text-2xl font-bold text-ink">
                {formatPct(baselineArm?.accuracy)}
              </p>
              <p className="font-mono text-[11px] text-muted">
                {baselineArm?.correct}/{baselineArm?.total} correct
              </p>
            </div>

            <div
              className="rounded-lg border border-t-3 border-line bg-canvas p-3.5 text-center"
              style={{ borderTopColor: armColor(report.recommended_arm) }}
            >
              <p className="text-xs text-muted">Best Arm (Arm {report.recommended_arm})</p>
              <p className="tabular mt-1 text-2xl font-bold text-good">
                {formatPct(recommendedRow?.accuracy)}
              </p>
              <p className="font-mono text-[11px] text-muted">
                {formatDeltaPp(recommendedRow?.delta_vs_a_pp)} vs A
              </p>
            </div>

            <div
              className="rounded-lg border border-t-3 border-line bg-canvas p-3.5 text-center"
              style={{ borderTopColor: armColor("D") }}
            >
              <p className="text-xs text-muted">Unsafe Answers</p>
              <p className="tabular mt-1 text-2xl font-bold text-ink">
                {recommendedRow?.unsafe_answers_on_abstain_expected ?? 0}
              </p>
              <p className="font-mono text-[11px] text-muted">
                down from {baselineArm?.unsafe_answers_on_abstain_expected ?? 0}
              </p>
            </div>

            <div
              className="rounded-lg border border-t-3 border-line bg-canvas p-3.5 text-center"
              style={{ borderTopColor: armColor("C") }}
            >
              <p className="text-xs text-muted">False Abstentions</p>
              <p className="tabular mt-1 text-2xl font-bold text-ink">
                {recommendedRow?.false_abstentions_on_answerable ?? 0}
              </p>
              <p className="font-mono text-[11px] text-muted">
                vs{" "}
                {report.arm_comparison.find((r) => r.arm === "C")
                  ?.false_abstentions_on_answerable ?? 0}{" "}
                in Arm C
              </p>
            </div>
          </section>

          {/* Plain-Language Executive Findings */}
          <section className="mt-8 space-y-4">
            <h2 className="border-b border-line pb-2 text-base font-bold tracking-tight text-brand">
              1. Executive Summary (Plain Language)
            </h2>
            <div className="border-l-3 border-l-good bg-good-soft px-5 py-4 text-base font-semibold text-ink">
              {report.executive_summary.headline}
            </div>
            <ol className="space-y-2.5 pl-1 text-sm leading-relaxed text-ink-2">
              {report.executive_summary.plain_findings.map((finding, idx) => (
                <li key={finding} className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-2">
                  <span className="font-mono text-xs font-bold text-brand">
                    {String(idx + 1).padStart(2, "0")}.
                  </span>
                  <span>{finding}</span>
                </li>
              ))}
            </ol>
          </section>

          {/* Arm A-D Table */}
          <section className="mt-9 space-y-4">
            <h2 className="border-b border-line pb-2 text-base font-bold tracking-tight text-brand">
              2. Before &amp; After Across Experimental Arms (A–D)
            </h2>
            <div className="overflow-x-auto rounded-lg border border-line">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="bg-subtle text-xs font-semibold text-muted uppercase">
                    <th className="px-4 py-3">Arm</th>
                    <th className="px-4 py-3">Method</th>
                    <th className="px-4 py-3 text-right">Correct</th>
                    <th className="px-4 py-3 text-right">Accuracy</th>
                    <th className="px-4 py-3 text-right">vs Arm A</th>
                    <th className="px-4 py-3 text-right">False Abst.</th>
                    <th className="px-4 py-3 text-right">Unsafe</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {report.arm_comparison.map((row) => {
                    const isRec = row.arm === report.recommended_arm;
                    return (
                      <tr key={row.arm} className={isRec ? "bg-good-soft/50" : "bg-surface"}>
                        <td className="px-4 py-3 align-top font-mono font-bold" style={{ color: armColor(row.arm) }}>
                          Arm {row.arm}
                        </td>
                        <td className="px-4 py-3 align-top">
                          <div className="font-semibold text-ink">{row.name}</div>
                          <div className="mt-0.5 text-xs text-muted">{row.plain_description}</div>
                          {row.correct_with_language !== undefined && (
                            <div className="mt-1 font-mono text-[11px] text-ink-2">
                              Language-matched: {row.correct_with_language}/{row.total} (
                              {formatPct(row.correct_with_language_accuracy)}) ·{" "}
                              {row.language_mismatches_on_answerable ?? 0} mismatches
                            </div>
                          )}
                        </td>
                        <td className="tabular px-4 py-3 text-right align-top font-mono text-xs text-ink-2">
                          {row.correct}/{row.total}
                        </td>
                        <td className="tabular px-4 py-3 text-right align-top font-mono font-bold text-ink">
                          <div>{formatPct(row.accuracy)}</div>
                          {row.wilson_95 && (
                            <div className="mt-0.5 text-[10.5px] font-normal text-muted">
                              {formatWilsonCi(row.wilson_95)}
                            </div>
                          )}
                        </td>
                        <td
                          className={`tabular px-4 py-3 text-right align-top font-mono text-xs font-semibold ${
                            (row.delta_vs_a_pp ?? 0) > 0
                              ? "text-good"
                              : (row.delta_vs_a_pp ?? 0) < 0
                                ? "text-bad"
                                : "text-muted"
                          }`}
                        >
                          {row.arm === "A" ? "—" : formatDeltaPp(row.delta_vs_a_pp)}
                        </td>
                        <td className="tabular px-4 py-3 text-right align-top font-mono text-xs text-ink-2">
                          {row.false_abstentions_on_answerable}
                        </td>
                        <td
                          className={`tabular px-4 py-3 text-right align-top font-mono text-xs font-bold ${
                            row.unsafe_answers_on_abstain_expected === 0
                              ? "text-good"
                              : "text-bad"
                          }`}
                        >
                          {row.unsafe_answers_on_abstain_expected}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {/* Category & Language Breakdowns */}
          <section className="mt-9 grid grid-cols-1 gap-8 md:grid-cols-2">
            <div className="space-y-3">
              <h2 className="border-b border-line pb-2 text-base font-bold tracking-tight text-brand">
                3. Failure Categories (Arm A → D)
              </h2>
              <div className="divide-y divide-line">
                {report.category_highlights.map((row) => (
                  <div
                    key={row.category}
                    className="grid grid-cols-[minmax(0,1fr)_5.25rem_4.5rem] items-center gap-3 py-2.5 text-xs"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex justify-between gap-2">
                        <span className="font-semibold text-ink">{row.label}</span>
                        <span className="font-mono text-muted">n={row.total}</span>
                      </div>
                      <AccuracyMeter
                        baselinePct={(row.baseline_accuracy ?? 0) * 100}
                        selectedPct={(row.arm_d_accuracy ?? 0) * 100}
                        accentColor={armColor("D")}
                      />
                    </div>
                    <div className="tabular text-right font-mono text-muted">
                      {formatPct(row.baseline_accuracy)} →{" "}
                      <strong className="text-ink">{formatPct(row.arm_d_accuracy)}</strong>
                    </div>
                    <div
                      className={`tabular text-right font-mono font-semibold ${
                        (row.delta_pp ?? 0) > 0
                          ? "text-good"
                          : (row.delta_pp ?? 0) < 0
                            ? "text-bad"
                            : "text-muted"
                      }`}
                    >
                      {formatDeltaPp(row.delta_pp)}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="space-y-3">
              <h2 className="border-b border-line pb-2 text-base font-bold tracking-tight text-brand">
                4. Languages (Tamil &amp; Tanglish First)
              </h2>
              <div className="divide-y divide-line">
                {report.language_highlights.map((row) => (
                  <div
                    key={row.language}
                    className={`grid grid-cols-[minmax(0,1fr)_5.25rem_4.5rem] items-center gap-3 px-2.5 py-2.5 text-xs ${
                      row.highlighted
                        ? "border-l-[3px] border-l-focus bg-focus-soft/55"
                        : ""
                    }`}
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-ink">{row.language}</span>
                        <span className="font-mono text-muted">n={row.total}</span>
                      </div>
                      <AccuracyMeter
                        baselinePct={(row.baseline_accuracy ?? 0) * 100}
                        selectedPct={(row.arm_d_accuracy ?? 0) * 100}
                        accentColor={row.highlighted ? focusColor : armColor("D")}
                      />
                    </div>
                    <div className="tabular text-right font-mono text-muted">
                      {formatPct(row.baseline_accuracy)} →{" "}
                      <strong className="text-ink">{formatPct(row.arm_d_accuracy)}</strong>
                    </div>
                    <div
                      className={`tabular text-right font-mono font-semibold ${
                        (row.delta_pp ?? 0) > 0
                          ? "text-good"
                          : (row.delta_pp ?? 0) < 0
                            ? "text-bad"
                            : "text-muted"
                      }`}
                    >
                      {formatDeltaPp(row.delta_pp)}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Honest Limitations */}
          <section className="mt-9 space-y-3">
            <h2 className="border-b border-line pb-2 text-base font-bold tracking-tight text-brand">
              5. Honest Limitations &amp; Scope Disclosures
            </h2>
            <div className="border-l-3 border-l-warn bg-warn-soft p-5">
              <div className="mb-2.5 flex items-center gap-2 font-mono text-xs font-bold text-warn uppercase">
                <AlertTriangle size={14} />
                Important Context for Reviewers
              </div>
              <ul className="space-y-2 text-xs leading-relaxed text-ink-2 sm:text-sm">
                {report.honest_limitations.map((limit, idx) => (
                  <li key={limit} className="grid grid-cols-[1.5rem_minmax(0,1fr)] gap-1.5">
                    <span className="font-mono font-bold text-warn">
                      {String(idx + 1).padStart(2, "0")}.
                    </span>
                    <span>{limit}</span>
                  </li>
                ))}
              </ul>
            </div>
          </section>

          {/* Provenance Footer */}
          <footer className="mt-9 border-t border-line pt-5">
            <p className="label-mono text-muted">Artifact Provenance &amp; SHA-256 Hashes</p>
            <div className="mt-2 grid grid-cols-1 gap-1.5 rounded-lg bg-subtle p-4 font-mono text-[11px] text-ink-2">
              <div>
                <strong className="text-ink">evaluation_id:</strong> {report.evaluation_id}
              </div>
              <div className="break-all">
                <strong className="text-ink">cases_sha256:</strong> {report.cases_sha256 ?? "N/A"}
              </div>
              <div className="break-all">
                <strong className="text-ink">answers_sha256:</strong>{" "}
                {report.answers_sha256 ?? "N/A"}
              </div>
            </div>
          </footer>
        </article>
      </div>
    </div>
  );
}
