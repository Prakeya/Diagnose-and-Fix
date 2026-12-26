import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Info, RefreshCw, ShieldCheck } from "lucide-react";
import { fetchCompare, fetchFixes } from "../api/client";
import { CONTRACT_COMPARE_FIXTURE, CONTRACT_FIXES_FIXTURE } from "../api/contractFixtures";
import type { ArmId, CompareResponse, FixesResponse } from "../api/types";
import { SourceBadge } from "../components/SourceBadge";
import { LoadingState } from "../components/StateViews";
import {
  ARMS_ORDER,
  CATEGORY_LABELS,
  HIGHLIGHT_LANGUAGES,
  formatDeltaPp,
  formatPct,
} from "../utils/reportBuilder";

const ARM_COLORS: Record<ArmId, string> = {
  A: "#64748b",
  B: "#0284c7",
  C: "#d97706",
  D: "#0f766e",
};

export function FixPage() {
  const [compare, setCompare] = useState<CompareResponse | null>(null);
  const [fixes, setFixes] = useState<FixesResponse | null>(null);
  const [selectedArm, setSelectedArm] = useState<ArmId>("D");
  const [loading, setLoading] = useState(true);
  const [usingContractSample, setUsingContractSample] = useState(false);
  const [fallbackNote, setFallbackNote] = useState<string | null>(null);

  const loadData = useCallback(() => {
    const controller = new AbortController();
    setLoading(true);
    setFallbackNote(null);

    Promise.all([fetchCompare(undefined, controller.signal), fetchFixes(controller.signal)])
      .then(([compareRes, fixesRes]) => {
        setCompare(compareRes);
        setFixes(fixesRes);
        setUsingContractSample(false);
        setLoading(false);
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        setCompare(CONTRACT_COMPARE_FIXTURE);
        setFixes(CONTRACT_FIXES_FIXTURE);
        setUsingContractSample(true);
        setFallbackNote(
          `Live /api/compare or /api/fixes endpoint is not available yet (${err instanceof Error ? err.message : "network error"}). Displaying the exact contract fixture from docs/api_contract.md (eval_heldout_full_90).`,
        );
        setLoading(false);
      });

    return () => controller.abort();
  }, []);

  useEffect(() => {
    const cleanup = loadData();
    return cleanup;
  }, [loadData]);

  const armMetaMap = useMemo(() => {
    if (!fixes) return null;
    const map: Record<
      ArmId,
      {
        name: string;
        description: string;
        verifierType: string;
        whenFlagged: string;
        verifierActions: string[];
        repairReasons: string[];
      }
    > = {
      A: {
        name: fixes.baseline.name,
        description: fixes.baseline.description,
        verifierType: "none",
        whenFlagged: "none",
        verifierActions: [],
        repairReasons: [],
      },
      B: {
        name: "",
        description: "",
        verifierType: "support_only",
        whenFlagged: "replace_with_abstention",
        verifierActions: [],
        repairReasons: [],
      },
      C: {
        name: "",
        description: "",
        verifierType: "context_aware",
        whenFlagged: "replace_with_abstention",
        verifierActions: [],
        repairReasons: [],
      },
      D: {
        name: "",
        description: "",
        verifierType: "context_aware",
        whenFlagged: "extractive_repair",
        verifierActions: [],
        repairReasons: [],
      },
    };
    for (const fix of fixes.fixes) {
      map[fix.arm] = {
        name: fix.name,
        description: fix.description,
        verifierType: fix.verifier_type ?? "none",
        whenFlagged: fix.when_flagged ?? "none",
        verifierActions: fix.verifier_actions,
        repairReasons: fix.repair_reasons,
      };
    }
    return map;
  }, [fixes]);

  if (loading || !compare || !fixes || !armMetaMap) {
    return <LoadingState message="Loading arm comparison and fix definitions..." />;
  }

  const baselineSummary = compare.summaries.A;
  const selectedSummary = compare.summaries[selectedArm];
  const accDeltaPp =
    selectedSummary.accuracy !== null && baselineSummary.accuracy !== null
      ? Number(((selectedSummary.accuracy - baselineSummary.accuracy) * 100).toFixed(1))
      : null;

  const overallChartData = ARMS_ORDER.map((arm) => {
    const s = compare.summaries[arm];
    return {
      arm: `Arm ${arm}`,
      armId: arm,
      accuracyPct: s.accuracy !== null ? Number((s.accuracy * 100).toFixed(1)) : 0,
      correct: s.correct,
      total: s.total,
    };
  });

  const categories = Array.from(
    new Set([
      ...Object.keys(baselineSummary.by_category || {}),
      ...Object.keys(selectedSummary.by_category || {}),
    ]),
  ).sort();

  const categoryRows = categories.map((key) => {
    const a = baselineSummary.by_category[key];
    const sel = selectedSummary.by_category[key];
    const basePct = a ? Number((a.accuracy * 100).toFixed(1)) : 0;
    const selPct = sel ? Number((sel.accuracy * 100).toFixed(1)) : 0;
    return {
      key,
      label: CATEGORY_LABELS[key] ?? key.replace(/_/g, " "),
      total: a?.total ?? sel?.total ?? 0,
      baselineCorrect: a?.correct ?? 0,
      selectedCorrect: sel?.correct ?? 0,
      baselinePct: basePct,
      selectedPct: selPct,
      deltaPp: Number((selPct - basePct).toFixed(1)),
    };
  });

  const languages = Array.from(
    new Set([
      ...Object.keys(baselineSummary.by_language || {}),
      ...Object.keys(selectedSummary.by_language || {}),
    ]),
  ).sort((a, b) => {
    const aHl = HIGHLIGHT_LANGUAGES.has(a);
    const bHl = HIGHLIGHT_LANGUAGES.has(b);
    if (aHl !== bHl) return aHl ? -1 : 1;
    return a.localeCompare(b);
  });

  const languageRows = languages.map((lang) => {
    const a = baselineSummary.by_language[lang];
    const sel = selectedSummary.by_language[lang];
    const basePct = a ? Number((a.accuracy * 100).toFixed(1)) : 0;
    const selPct = sel ? Number((sel.accuracy * 100).toFixed(1)) : 0;
    return {
      language: lang,
      shortLabel: lang === "Romanized Tamil (Tanglish)" ? "Tanglish" : lang,
      highlighted: HIGHLIGHT_LANGUAGES.has(lang),
      total: a?.total ?? sel?.total ?? 0,
      baselineCorrect: a?.correct ?? 0,
      selectedCorrect: sel?.correct ?? 0,
      baselinePct: basePct,
      selectedPct: selPct,
      deltaPp: Number((selPct - basePct).toFixed(1)),
    };
  });

  const selectedMeta = armMetaMap[selectedArm];

  return (
    <>
      <div
        className="card"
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
          <SourceBadge source={compare.source} isContractSample={usingContractSample} />
          <span className="pill mono">{compare.evaluation_id}</span>
          <span className="pill">{baselineSummary.total} evaluated cases</span>
        </div>
        <button type="button" className="btn" onClick={loadData}>
          <RefreshCw size={14} />
          Refresh from API
        </button>
      </div>

      {fallbackNote && (
        <div className="banner warn" role="status">
          <Info size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>{fallbackNote}</div>
        </div>
      )}

      {/* Frozen Arm Selector (A-D) */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Select Measured Fix Arm (A through D)</h2>
            <p className="card-desc">
              Each arm is a fixed, frozen configuration evaluated on the same baseline answers.
              Custom free-form fix combinations are disabled (
              <span className="mono">custom_fixes.supported: {String(fixes.custom_fixes.supported)}</span>
              ) so every metric matches the reported evaluation tables.
            </p>
          </div>
        </div>

        <div className="arm-selector-grid" role="radiogroup" aria-label="Experimental arm selector">
          {ARMS_ORDER.map((arm) => {
            const summary = compare.summaries[arm];
            const meta = armMetaMap[arm];
            const isSelected = arm === selectedArm;
            return (
              <button
                key={arm}
                type="button"
                role="radio"
                aria-checked={isSelected}
                className={`arm-card ${isSelected ? "selected" : ""}`}
                onClick={() => setSelectedArm(arm)}
              >
                <div className="arm-card-top">
                  <span className="arm-letter">Arm {arm}</span>
                  <span className="arm-acc">{formatPct(summary.accuracy)}</span>
                </div>
                <div className="arm-name">{meta.name}</div>
                <div className="arm-desc">{meta.description}</div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: "6px", marginTop: "auto" }}>
                  <span className="pill">
                    {summary.correct}/{summary.total} correct
                  </span>
                  <span
                    className={`pill ${
                      summary.unsafe_answers_on_abstain_expected === 0 ? "teal" : "danger"
                    }`}
                  >
                    {summary.unsafe_answers_on_abstain_expected} unsafe
                  </span>
                </div>
              </button>
            );
          })}
        </div>

        <div className="banner info" style={{ marginTop: "14px" }}>
          <ShieldCheck size={18} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <strong>Selected Arm {selectedArm} behavior:</strong>{" "}
            {selectedArm === "A" && "Raw pipeline answer without verifier or repair."}
            {(selectedArm === "B" || selectedArm === "C") &&
              `Runs ${selectedMeta.verifierType.replace("_", "-")} verifier. Every flagged answer — including raw "review" — is replaced with the fixed abstention phrase.`}
            {selectedArm === "D" &&
              'Runs context-aware verifier + ExtractiveRepair. Flagged support/scope errors are repaired from verified document metadata or safely abstained, while raw "review" answers are left unchanged (repair_reason: "review_not_repaired").'}
          </div>
        </div>
      </section>

      {/* Before vs After KPIs */}
      <section className="kpi-grid" aria-label="Before and after key metrics">
        <div className="kpi-card">
          <div className="kpi-label">Accuracy (Arm A → Arm {selectedArm})</div>
          <div className="kpi-value">{formatPct(selectedSummary.accuracy)}</div>
          <div className="kpi-sub">
            Baseline Arm A: {formatPct(baselineSummary.accuracy)} ·{" "}
            <span
              className={
                (accDeltaPp ?? 0) > 0
                  ? "delta-pos"
                  : (accDeltaPp ?? 0) < 0
                    ? "delta-neg"
                    : "delta-neutral"
              }
            >
              {selectedArm === "A" ? "Baseline" : formatDeltaPp(accDeltaPp)}
            </span>
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Correct Answers</div>
          <div className="kpi-value">
            {selectedSummary.correct} / {selectedSummary.total}
          </div>
          <div className="kpi-sub">
            Baseline Arm A: {baselineSummary.correct} / {baselineSummary.total}
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">Unsafe Answers (Should Abstain)</div>
          <div className="kpi-value">{selectedSummary.unsafe_answers_on_abstain_expected}</div>
          <div className="kpi-sub">
            Baseline Arm A: {baselineSummary.unsafe_answers_on_abstain_expected} unsafe
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-label">False Abstentions (Answerable)</div>
          <div className="kpi-value">{selectedSummary.false_abstentions_on_answerable}</div>
          <div className="kpi-sub">
            Baseline Arm A: {baselineSummary.false_abstentions_on_answerable} · Arm C:{" "}
            {compare.summaries.C.false_abstentions_on_answerable}
          </div>
        </div>
      </section>

      {/* Overall A-D Bar Chart + Verifier Flag Stats */}
      <div className="two-col-grid">
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Overall Accuracy Across All Arms (A–D)</h2>
              <p className="card-desc">
                Side-by-side accuracy (%) across the four frozen arms. Click any arm card above to
                compare against Arm A below.
              </p>
            </div>
          </div>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={overallChartData} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="arm" tick={{ fontSize: 12, fill: "#334155" }} />
                <YAxis
                  domain={[0, 100]}
                  unit="%"
                  tick={{ fontSize: 12, fill: "#334155" }}
                  width={46}
                />
                <Tooltip
                  formatter={(value: number) => [`${value.toFixed(1)}%`, "Accuracy"]}
                />
                <Bar dataKey="accuracyPct" radius={[6, 6, 0, 0]} maxBarSize={56}>
                  {overallChartData.map((entry) => (
                    <Cell
                      key={entry.armId}
                      fill={ARM_COLORS[entry.armId]}
                      opacity={entry.armId === selectedArm || entry.armId === "A" ? 1 : 0.45}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Verifier Flag Statistics &amp; Contract Metadata</h2>
              <p className="card-desc">
                Exact flag counts from <span className="mono">verifier_flag_stats</span> and
                implemented reason codes from <span className="mono">/api/fixes</span>.
              </p>
            </div>
          </div>

          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th className="num">Count</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Support-only verifier flagged (Arm B)</td>
                  <td className="num mono">{compare.verifier_flag_stats.support_only_flagged}</td>
                </tr>
                <tr>
                  <td>Support-only false flags on gold-correct answers</td>
                  <td className="num mono">
                    {compare.verifier_flag_stats.support_only_false_flags_on_gold_correct}
                  </td>
                </tr>
                <tr>
                  <td>Context-aware verifier flagged (Arms C &amp; D)</td>
                  <td className="num mono">{compare.verifier_flag_stats.context_aware_flagged}</td>
                </tr>
                <tr>
                  <td>Context-aware false flags on gold-correct answers</td>
                  <td className="num mono">
                    {compare.verifier_flag_stats.context_aware_false_flags_on_gold_correct}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          {selectedMeta.repairReasons.length > 0 && (
            <div style={{ marginTop: "14px" }}>
              <div className="kpi-label" style={{ marginBottom: "8px" }}>
                Arm D Repair Reason Codes
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "6px" }}>
                {selectedMeta.repairReasons.map((code) => (
                  <span key={code} className="pill mono">
                    {code}
                  </span>
                ))}
              </div>
            </div>
          )}
        </section>
      </div>

      {/* By Failure Category */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              Accuracy by Failure Type: Baseline (Arm A) vs Arm {selectedArm}
            </h2>
            <p className="card-desc">
              Shows exactly which failure modes improved and where scope checks still over-flag
              (such as multi-document synthesis).
            </p>
          </div>
        </div>

        <div style={{ width: "100%", height: 280, marginBottom: "18px" }}>
          <ResponsiveContainer>
            <BarChart data={categoryRows} margin={{ top: 10, right: 16, left: 0, bottom: 10 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="label" tick={{ fontSize: 11.5, fill: "#334155" }} />
              <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 12, fill: "#334155" }} width={46} />
              <Tooltip formatter={(value: number) => `${value.toFixed(1)}%`} />
              <Legend />
              <Bar dataKey="baselinePct" name="Baseline (Arm A)" fill="#94a3b8" radius={[4, 4, 0, 0]} />
              <Bar
                dataKey="selectedPct"
                name={`Selected (Arm ${selectedArm})`}
                fill={ARM_COLORS[selectedArm]}
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Failure Category</th>
                <th className="num">Cases</th>
                <th className="num">Baseline (Arm A)</th>
                <th className="num">Arm {selectedArm}</th>
                <th className="num">Change</th>
              </tr>
            </thead>
            <tbody>
              {categoryRows.map((row) => (
                <tr key={row.key}>
                  <td>
                    <strong>{row.label}</strong>{" "}
                    <span className="mono" style={{ fontSize: 11.5, color: "#64748b" }}>
                      ({row.key})
                    </span>
                  </td>
                  <td className="num">{row.total}</td>
                  <td className="num">
                    {row.baselinePct.toFixed(1)}% ({row.baselineCorrect}/{row.total})
                  </td>
                  <td className="num">
                    <strong>{row.selectedPct.toFixed(1)}%</strong> ({row.selectedCorrect}/
                    {row.total})
                  </td>
                  <td
                    className={`num ${
                      row.deltaPp > 0
                        ? "delta-pos"
                        : row.deltaPp < 0
                          ? "delta-neg"
                          : "delta-neutral"
                    }`}
                  >
                    {selectedArm === "A" ? "—" : formatDeltaPp(row.deltaPp)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* By Language (Tamil & Tanglish Highlighted) */}
      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              Accuracy by Language: Baseline (Arm A) vs Arm {selectedArm}
            </h2>
            <p className="card-desc">
              Tamil and Romanized Tamil (Tanglish) are highlighted as primary focus languages.
            </p>
          </div>
          <span className="pill teal">Tamil &amp; Tanglish Spotlight</span>
        </div>

        <div style={{ width: "100%", height: 280, marginBottom: "18px" }}>
          <ResponsiveContainer>
            <BarChart data={languageRows} margin={{ top: 10, right: 16, left: 0, bottom: 10 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="shortLabel" tick={{ fontSize: 12, fill: "#334155" }} />
              <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 12, fill: "#334155" }} width={46} />
              <Tooltip formatter={(value: number) => `${value.toFixed(1)}%`} />
              <Legend />
              <Bar dataKey="baselinePct" name="Baseline (Arm A)" fill="#94a3b8" radius={[4, 4, 0, 0]} />
              <Bar
                dataKey="selectedPct"
                name={`Selected (Arm ${selectedArm})`}
                fill={ARM_COLORS[selectedArm]}
                radius={[4, 4, 0, 0]}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Language</th>
                <th className="num">Cases</th>
                <th className="num">Baseline (Arm A)</th>
                <th className="num">Arm {selectedArm}</th>
                <th className="num">Change</th>
              </tr>
            </thead>
            <tbody>
              {languageRows.map((row) => (
                <tr key={row.language} className={row.highlighted ? "highlight-row" : undefined}>
                  <td>
                    <strong>{row.language}</strong>
                    {row.highlighted && (
                      <span className="pill teal" style={{ marginLeft: 8 }}>
                        Priority Focus
                      </span>
                    )}
                  </td>
                  <td className="num">{row.total}</td>
                  <td className="num">
                    {row.baselinePct.toFixed(1)}% ({row.baselineCorrect}/{row.total})
                  </td>
                  <td className="num">
                    <strong>{row.selectedPct.toFixed(1)}%</strong> ({row.selectedCorrect}/
                    {row.total})
                  </td>
                  <td
                    className={`num ${
                      row.deltaPp > 0
                        ? "delta-pos"
                        : row.deltaPp < 0
                          ? "delta-neg"
                          : "delta-neutral"
                    }`}
                  >
                    {selectedArm === "A" ? "—" : formatDeltaPp(row.deltaPp)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
