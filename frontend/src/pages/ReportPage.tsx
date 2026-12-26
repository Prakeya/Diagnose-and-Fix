import { useCallback, useEffect, useState } from "react";
import { Download, Info, Printer, RefreshCw } from "lucide-react";
import { fetchReport, fetchReportList, getReportDownloadUrl } from "../api/client";
import { CONTRACT_COMPARE_FIXTURE } from "../api/contractFixtures";
import type { ReportListItem, ReportResponse } from "../api/types";
import { SourceBadge } from "../components/SourceBadge";
import { LoadingState } from "../components/StateViews";
import {
  buildReportFromCompare,
  buildStandaloneReportHtml,
  formatDeltaPp,
  formatPct,
} from "../utils/reportBuilder";

export function ReportPage() {
  const [reports, setReports] = useState<ReportListItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("latest");
  const [report, setReport] = useState<ReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [usingContractSample, setUsingContractSample] = useState(false);
  const [fallbackNote, setFallbackNote] = useState<string | null>(null);

  const loadReport = useCallback((runId: string) => {
    const controller = new AbortController();
    setLoading(true);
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
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        const sampleReport = buildReportFromCompare(CONTRACT_COMPARE_FIXTURE);
        setReport(sampleReport);
        setReports([]);
        setUsingContractSample(true);
        setFallbackNote(
          `Backend /api/report/${runId} has no mounted evaluation artifact yet (${err instanceof Error ? err.message : "offline"}). Generating the report deterministically from the docs/api_contract.md fixture (eval_heldout_full_90).`,
        );
        setLoading(false);
      });

    return () => controller.abort();
  }, []);

  useEffect(() => {
    const cleanup = loadReport(selectedId);
    return cleanup;
  }, [loadReport, selectedId]);

  const handleDownloadHtml = () => {
    if (!report) return;

    if (!usingContractSample) {
      window.location.href = getReportDownloadUrl(report.evaluation_id);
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

  if (loading || !report) {
    return <LoadingState message="Preparing diagnostic report..." />;
  }

  return (
    <>
      {/* Toolbar */}
      <div
        className="card no-print"
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "12px",
          padding: "14px 18px",
        }}
      >
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "10px" }}>
          <SourceBadge source={report.source} isContractSample={usingContractSample} />
          {reports.length > 0 ? (
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
              <span style={{ color: "#64748b", fontWeight: 600 }}>Evaluation:</span>
              <select
                value={report.evaluation_id}
                onChange={(e) => setSelectedId(e.target.value)}
                className="btn"
                style={{ padding: "5px 10px" }}
              >
                {reports.map((item) => (
                  <option key={item.evaluation_id} value={item.evaluation_id}>
                    {item.evaluation_id} ({item.total_cases} cases)
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <span className="pill mono">{report.evaluation_id}</span>
          )}
        </div>

        <div style={{ display: "flex", flexWrap: "wrap", gap: "8px" }}>
          <button type="button" className="btn" onClick={() => loadReport(selectedId)}>
            <RefreshCw size={14} />
            Refresh
          </button>
          <button type="button" className="btn" onClick={() => window.print()}>
            <Printer size={14} />
            Print / Save PDF
          </button>
          <button type="button" className="btn btn-primary" onClick={handleDownloadHtml}>
            <Download size={14} />
            Download HTML Report
          </button>
        </div>
      </div>

      {fallbackNote && (
        <div className="banner warn no-print" role="status">
          <Info size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>{fallbackNote}</div>
        </div>
      )}

      {/* Executive Summary */}
      <section className="card">
        <div className="card-header">
          <div>
            <div className="kpi-label" style={{ color: "#0f766e" }}>
              Doctor&apos;s Report · Plain-Language Summary
            </div>
            <h2 className="card-title" style={{ fontSize: 20, marginTop: 4 }}>
              Multilingual RAG Diagnostic Report: {report.evaluation_id}
            </h2>
            <p className="card-desc">
              {report.total_cases} cases evaluated · Recommended arm:{" "}
              <strong>Arm {report.recommended_arm}</strong> · Created:{" "}
              <span className="mono">{report.created_at ?? "Unknown"}</span>
            </p>
          </div>
          <SourceBadge source={report.source} isContractSample={usingContractSample} />
        </div>

        <div className="report-headline">{report.executive_summary.headline}</div>

        <ul className="report-list">
          {report.executive_summary.plain_findings.map((finding) => (
            <li key={finding}>{finding}</li>
          ))}
        </ul>
      </section>

      {/* Arm Comparison Table */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Before &amp; After Across Arms A–D</h2>
            <p className="card-desc">
              Every figure below comes directly from the stored evaluation artifact.
            </p>
          </div>
        </div>

        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Arm</th>
                <th>What It Does</th>
                <th className="num">Correct</th>
                <th className="num">Accuracy</th>
                <th className="num">vs Arm A</th>
                <th className="num">False Abstentions</th>
                <th className="num">Unsafe Answers</th>
              </tr>
            </thead>
            <tbody>
              {report.arm_comparison.map((row) => (
                <tr
                  key={row.arm}
                  className={row.arm === report.recommended_arm ? "highlight-row" : undefined}
                >
                  <td>
                    <strong>Arm {row.arm}</strong>
                    <div style={{ fontSize: 12, color: "#64748b" }}>{row.name}</div>
                  </td>
                  <td style={{ fontSize: 12.5, color: "#334155", maxWidth: 320 }}>
                    {row.plain_description}
                  </td>
                  <td className="num">
                    {row.correct}/{row.total}
                  </td>
                  <td className="num">
                    <strong>{formatPct(row.accuracy)}</strong>
                  </td>
                  <td
                    className={`num ${
                      (row.delta_vs_a_pp ?? 0) > 0
                        ? "delta-pos"
                        : (row.delta_vs_a_pp ?? 0) < 0
                          ? "delta-neg"
                          : "delta-neutral"
                    }`}
                  >
                    {row.arm === "A" ? "—" : formatDeltaPp(row.delta_vs_a_pp)}
                  </td>
                  <td className="num">{row.false_abstentions_on_answerable}</td>
                  <td className="num">{row.unsafe_answers_on_abstain_expected}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Category & Language Breakdowns */}
      <div className="two-col-grid">
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Failure Categories (Arm A → Arm D)</h2>
              <p className="card-desc">Sorted by largest accuracy gain.</p>
            </div>
          </div>
          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Category</th>
                  <th className="num">Arm A</th>
                  <th className="num">Arm D</th>
                  <th className="num">Delta</th>
                </tr>
              </thead>
              <tbody>
                {report.category_highlights.map((row) => (
                  <tr key={row.category}>
                    <td>
                      <strong>{row.label}</strong>
                      <div style={{ fontSize: 11.5, color: "#64748b" }}>n = {row.total}</div>
                    </td>
                    <td className="num">{formatPct(row.baseline_accuracy)}</td>
                    <td className="num">
                      <strong>{formatPct(row.arm_d_accuracy)}</strong>
                    </td>
                    <td
                      className={`num ${
                        (row.delta_pp ?? 0) > 0
                          ? "delta-pos"
                          : (row.delta_pp ?? 0) < 0
                            ? "delta-neg"
                            : "delta-neutral"
                      }`}
                    >
                      {formatDeltaPp(row.delta_pp)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Languages (Arm A → Arm D)</h2>
              <p className="card-desc">Tamil and Tanglish pinned at top.</p>
            </div>
          </div>
          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Language</th>
                  <th className="num">Arm A</th>
                  <th className="num">Arm D</th>
                  <th className="num">Delta</th>
                </tr>
              </thead>
              <tbody>
                {report.language_highlights.map((row) => (
                  <tr key={row.language} className={row.highlighted ? "highlight-row" : undefined}>
                    <td>
                      <strong>{row.language}</strong>
                      {row.highlighted && (
                        <span className="pill teal" style={{ marginLeft: 6 }}>
                          Focus
                        </span>
                      )}
                      <div style={{ fontSize: 11.5, color: "#64748b" }}>n = {row.total}</div>
                    </td>
                    <td className="num">{formatPct(row.baseline_accuracy)}</td>
                    <td className="num">
                      <strong>{formatPct(row.arm_d_accuracy)}</strong>
                    </td>
                    <td
                      className={`num ${
                        (row.delta_pp ?? 0) > 0
                          ? "delta-pos"
                          : (row.delta_pp ?? 0) < 0
                            ? "delta-neg"
                            : "delta-neutral"
                      }`}
                    >
                      {formatDeltaPp(row.delta_pp)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Honest Limitations */}
      <section className="card" style={{ borderColor: "#fcd34d", background: "#fffbeb" }}>
        <div className="card-header">
          <div>
            <h2 className="card-title">Honest Limitations &amp; Scope</h2>
            <p className="card-desc" style={{ color: "#78350f" }}>
              Required disclosures so stakeholders interpret these numbers accurately.
            </p>
          </div>
        </div>
        <ul className="report-list" style={{ color: "#78350f" }}>
          {report.honest_limitations.map((limit) => (
            <li key={limit}>{limit}</li>
          ))}
        </ul>
      </section>

      {/* Provenance */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Artifact Provenance &amp; Hashes</h2>
            <p className="card-desc">
              Cryptographic traceability back to the exact benchmark inputs and baseline answers.
            </p>
          </div>
        </div>
        <div className="provenance-box">
          <div>
            <strong>source:</strong> {report.source}
          </div>
          <div>
            <strong>evaluation_id:</strong> {report.evaluation_id}
          </div>
          <div>
            <strong>cases_sha256:</strong> {report.cases_sha256 ?? "N/A"}
          </div>
          <div>
            <strong>answers_sha256:</strong> {report.answers_sha256 ?? "N/A"}
          </div>
        </div>
      </section>
    </>
  );
}
