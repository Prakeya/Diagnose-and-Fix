import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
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
import { ArrowRight, Check, Lock, RefreshCw } from "lucide-react";
import { fetchCompare, fetchFixes, fetchReportList } from "../api/client";
import { CONTRACT_COMPARE_FIXTURE, CONTRACT_FIXES_FIXTURE } from "../api/contractFixtures";
import type { ArmId, CompareResponse, FixesResponse, ReportListItem } from "../api/types";
import { AccuracyMeter } from "../components/AccuracyMeter";
import { DataSourceNotice } from "../components/DataSourceNotice";
import { RollText } from "../components/RollText";
import { SectionHeader } from "../components/SectionHeader";
import { SourceBadge } from "../components/SourceBadge";
import { LoadingState } from "../components/StateViews";
import { useTheme } from "../context/ThemeContext";
import {
  ARMS_ORDER,
  CATEGORY_LABELS,
  HIGHLIGHT_LANGUAGES,
  formatDeltaPp,
  formatPct,
  formatWilsonCi,
  wilsonInterval,
} from "../utils/reportBuilder";

const ARM_META: Record<ArmId, { title: string; subtitle: string; light: string; dark: string }> = {
  A: { title: "Raw Baseline", subtitle: "No verifier", light: "#64748B", dark: "#94A3B8" },
  B: { title: "Support Gate", subtitle: "Support-only", light: "#2563EB", dark: "#60A5FA" },
  C: { title: "Context Gate", subtitle: "Context-aware", light: "#D97706", dark: "#FBBF24" },
  D: { title: "Verify + Repair", subtitle: "Extractive repair", light: "#059669", dark: "#34D399" },
};

type CategoryFilter = "all" | "improved" | "unchanged" | "regressed";

export function FixPage() {
  const { theme } = useTheme();
  const isDark = theme === "dark";

  const [reports, setReports] = useState<ReportListItem[]>([]);
  const [selectedEvaluationId, setSelectedEvaluationId] = useState<string | undefined>(undefined);
  const [compare, setCompare] = useState<CompareResponse | null>(null);
  const [fixes, setFixes] = useState<FixesResponse | null>(null);
  const [selectedArm, setSelectedArm] = useState<ArmId>("D");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [usingContractSample, setUsingContractSample] = useState(false);
  const [fallbackNote, setFallbackNote] = useState<string | null>(null);

  const [catFilter, setCatFilter] = useState<CategoryFilter>("all");
  const [catView, setCatView] = useState<"list" | "chart">("list");
  const [tamilOnly, setTamilOnly] = useState(false);

  const armColor = (arm: ArmId) => (isDark ? ARM_META[arm].dark : ARM_META[arm].light);
  const focusColor = isDark ? "#F472B6" : "#BE185D";
  const gridStroke = isDark ? "#2C2C35" : "#E2DFD7";
  const axisTick = isDark ? "#908E88" : "#6C6B74";
  const tooltipStyle = {
    backgroundColor: isDark ? "#18181D" : "#FFFFFF",
    border: `1px solid ${gridStroke}`,
    borderRadius: "8px",
    color: isDark ? "#F3F1EC" : "#16161A",
    fontSize: "12px",
    fontFamily: "var(--font-mono)",
    boxShadow: "var(--df-shadow-md)",
  };

  const loadData = useCallback((evaluationId?: string, isManual = false) => {
    const controller = new AbortController();
    if (isManual) setRefreshing(true);
    else setLoading(true);
    setFallbackNote(null);

    Promise.allSettled([
      fetchCompare(evaluationId, controller.signal),
      fetchFixes(controller.signal),
      fetchReportList(controller.signal),
    ]).then(([compareResult, fixesResult, reportsResult]) => {
      if (controller.signal.aborted) return;

      const liveFixes = fixesResult.status === "fulfilled" ? fixesResult.value : null;
      setFixes(liveFixes ?? CONTRACT_FIXES_FIXTURE);

      if (reportsResult.status === "fulfilled") {
        setReports(reportsResult.value.reports);
      } else {
        setReports([]);
      }

      if (compareResult.status === "fulfilled") {
        setCompare(compareResult.value);
        setUsingContractSample(false);
        setFallbackNote(null);
      } else {
        setCompare(CONTRACT_COMPARE_FIXTURE);
        setUsingContractSample(true);
        setFallbackNote(
          liveFixes
            ? "Backend /api/fixes is live, but no evaluation artifacts are mounted under artifacts/part_b/ yet; displaying the docs/api_contract.md fixture (eval_heldout_full_90)."
            : "Backend API is offline; displaying contract fixtures from docs/api_contract.md (eval_heldout_full_90).",
        );
      }

      setLoading(false);
      setRefreshing(false);
    });

    return () => controller.abort();
  }, []);

  useEffect(() => {
    return loadData(selectedEvaluationId, false);
  }, [loadData, selectedEvaluationId]);

  const armDetails = useMemo(() => {
    if (!fixes) return null;
    const map: Record<
      ArmId,
      {
        name: string;
        description: string;
        verifierType: string;
        whenFlagged: string;
        repairReasons: string[];
      }
    > = {
      A: {
        name: fixes.baseline.name,
        description: fixes.baseline.description,
        verifierType: "none",
        whenFlagged: "none",
        repairReasons: [],
      },
      B: {
        name: "",
        description: "",
        verifierType: "support_only",
        whenFlagged: "replace_with_abstention",
        repairReasons: [],
      },
      C: {
        name: "",
        description: "",
        verifierType: "context_aware",
        whenFlagged: "replace_with_abstention",
        repairReasons: [],
      },
      D: {
        name: "",
        description: "",
        verifierType: "context_aware",
        whenFlagged: "extractive_repair",
        repairReasons: [],
      },
    };
    for (const f of fixes.fixes) {
      map[f.arm] = {
        name: f.name,
        description: f.description,
        verifierType: f.verifier_type ?? "none",
        whenFlagged: f.when_flagged ?? "none",
        repairReasons: f.repair_reasons,
      };
    }
    return map;
  }, [fixes]);

  if (loading || !compare || !fixes || !armDetails) {
    return <LoadingState message="Loading frozen arm evaluations…" />;
  }

  const baselineSummary = compare.summaries.A;
  const selectedSummary = compare.summaries[selectedArm];
  const selectedColor = armColor(selectedArm);
  const selectedSpec = armDetails[selectedArm];

  const accDeltaPp =
    selectedSummary.accuracy !== null && baselineSummary.accuracy !== null
      ? Number(((selectedSummary.accuracy - baselineSummary.accuracy) * 100).toFixed(1))
      : null;
  const selectedCi = wilsonInterval(selectedSummary.correct, selectedSummary.total);

  const overallChartData = ARMS_ORDER.map((arm) => {
    const s = compare.summaries[arm];
    return {
      arm: `Arm ${arm}`,
      armId: arm,
      accuracyPct: s.accuracy !== null ? Number((s.accuracy * 100).toFixed(1)) : 0,
    };
  });

  const allCategoryRows = Array.from(
    new Set([
      ...Object.keys(baselineSummary.by_category || {}),
      ...Object.keys(selectedSummary.by_category || {}),
    ]),
  )
    .map((key) => {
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
    })
    .sort((x, y) => y.deltaPp - x.deltaPp || x.label.localeCompare(y.label));

  const visibleCategoryRows = allCategoryRows.filter((row) => {
    if (catFilter === "improved") return row.deltaPp > 0;
    if (catFilter === "unchanged") return row.deltaPp === 0;
    if (catFilter === "regressed") return row.deltaPp < 0;
    return true;
  });

  const allLanguageRows = Array.from(
    new Set([
      ...Object.keys(baselineSummary.by_language || {}),
      ...Object.keys(selectedSummary.by_language || {}),
    ]),
  )
    .sort((a, b) => {
      const aHl = HIGHLIGHT_LANGUAGES.has(a);
      const bHl = HIGHLIGHT_LANGUAGES.has(b);
      if (aHl !== bHl) return aHl ? -1 : 1;
      return a.localeCompare(b);
    })
    .map((lang) => {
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

  const visibleLanguageRows = tamilOnly
    ? allLanguageRows.filter((r) => r.highlighted)
    : allLanguageRows;

  return (
    <div className="page-gutter py-8">
      <div className="mx-auto max-w-7xl space-y-8">
        {/* 1. Compact Workbench Masthead (clean horizontal metadata bar, zero badge clutter) */}
        <section className="surface-card rounded-xl p-6 sm:p-7" aria-labelledby="fix-page-title">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
                <SourceBadge source={compare.source} isContractSample={usingContractSample} />
                {reports.length > 0 ? (
                  <label className="inline-flex items-center gap-2 border-l border-line pl-4 text-xs text-muted">
                    <span>Artifact:</span>
                    <select
                      value={compare.evaluation_id}
                      onChange={(e) => setSelectedEvaluationId(e.target.value)}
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
                    {compare.evaluation_id}
                  </span>
                )}
                <span className="border-l border-line pl-4 font-mono text-muted">
                  {baselineSummary.total} cases
                </span>
              </div>
              <div>
                <h1
                  id="fix-page-title"
                  className="text-2xl font-bold tracking-tight text-ink sm:text-3xl"
                >
                  Verification &amp; Repair Workbench
                </h1>
                <p className="mt-1.5 max-w-2xl text-sm text-ink-2">
                  Compare the four frozen experimental arms (A–D) against the unverified baseline
                  for accuracy, abstention trade-offs, failure categories, and Tamil/Tanglish results.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() => loadData(selectedEvaluationId, true)}
                disabled={refreshing}
                className="fx-fill inline-flex items-center gap-2 rounded-lg border border-line bg-canvas px-4 py-2.5 text-sm font-semibold text-ink"
              >
                <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />
                {refreshing ? "Syncing…" : "Sync API"}
              </button>
              <Link
                to="/report"
                className="fx-magnet inline-flex items-center gap-2 rounded-lg bg-brand px-5 py-2.5 text-sm font-semibold text-white"
              >
                Doctor&apos;s Report
                <ArrowRight size={15} />
              </Link>
            </div>
          </div>

          {fallbackNote && (
            <div className="mt-5">
              <DataSourceNotice
                message={fallbackNote}
                onRetry={() => loadData(selectedEvaluationId, true)}
                isRefreshing={refreshing}
              />
            </div>
          )}
        </section>

        {/* 2. Four Frozen Arm Selector Cards (no pill badges — hairline mini stat footer) */}
        <section aria-label="Select experimental arm">
          <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-sm font-bold tracking-tight text-ink">
              Measured arms — select one to compare against Arm A
            </h2>
            <span className="inline-flex items-center gap-1.5 font-mono text-xs text-muted">
              <Lock size={11} />
              custom_fixes: {String(fixes.custom_fixes.supported)}
            </span>
          </div>

          <div
            role="radiogroup"
            aria-label="Experimental arm selector"
            className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
          >
            {ARMS_ORDER.map((arm) => {
              const s = compare.summaries[arm];
              const color = armColor(arm);
              const isSelected = arm === selectedArm;
              const delta =
                s.accuracy !== null && baselineSummary.accuracy !== null
                  ? Number(((s.accuracy - baselineSummary.accuracy) * 100).toFixed(1))
                  : null;

              return (
                <button
                  key={arm}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  onClick={() => setSelectedArm(arm)}
                  style={{
                    borderTopColor: color,
                    boxShadow: isSelected
                      ? `0 0 0 1.5px ${color}, var(--df-shadow-md)`
                      : "var(--df-shadow)",
                  }}
                  className="flex flex-col justify-between rounded-xl border border-t-4 border-line bg-surface p-4 text-left transition-all hover:bg-hover"
                >
                  <div className="flex w-full items-start justify-between gap-2">
                    <div>
                      <span className="font-mono text-xs font-bold" style={{ color }}>
                        ARM {arm}
                      </span>
                      <p className="text-sm font-bold text-ink">{ARM_META[arm].title}</p>
                      <p className="text-xs text-muted">{ARM_META[arm].subtitle}</p>
                    </div>
                    {isSelected && (
                      <span
                        aria-hidden="true"
                        className="flex h-5 w-5 items-center justify-center rounded-sm text-white"
                        style={{ backgroundColor: color }}
                      >
                        <Check size={12} strokeWidth={3} />
                      </span>
                    )}
                  </div>

                  <div className="my-4 flex items-baseline justify-between gap-2">
                    <span className="tabular text-3xl font-extrabold tracking-tight text-ink">
                      {formatPct(s.accuracy)}
                    </span>
                    <span
                      className={`tabular font-mono text-xs font-semibold ${
                        arm === "A"
                          ? "text-muted"
                          : (delta ?? 0) > 0
                            ? "text-good"
                            : (delta ?? 0) < 0
                              ? "text-bad"
                              : "text-muted"
                      }`}
                    >
                      {arm === "A" ? "baseline" : formatDeltaPp(delta)}
                    </span>
                  </div>

                  <dl className="grid grid-cols-3 divide-x divide-line border-t border-line pt-2.5 font-mono text-[11px]">
                    <div className="pr-2">
                      <dt className="text-muted">OK</dt>
                      <dd className="tabular font-semibold text-ink">
                        {s.correct}/{s.total}
                      </dd>
                    </div>
                    <div className="px-2">
                      <dt className="text-muted">Unsafe</dt>
                      <dd
                        className={`tabular font-semibold ${
                          s.unsafe_answers_on_abstain_expected === 0 ? "text-good" : "text-bad"
                        }`}
                      >
                        {s.unsafe_answers_on_abstain_expected}
                      </dd>
                    </div>
                    <div className="pl-2">
                      <dt className="text-muted">Abst.</dt>
                      <dd className="tabular font-semibold text-ink">
                        {s.false_abstentions_on_answerable}
                      </dd>
                    </div>
                  </dl>
                </button>
              );
            })}
          </div>
        </section>

        {/* 3. Four-Column Summary Strip */}
        <section aria-label="Before and after key metrics" className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <div
            className="surface-card rounded-xl border-t-3 p-4 sm:p-5"
            style={{ borderTopColor: selectedColor }}
          >
            <p className="text-xs font-medium text-muted">Accuracy (Arm A → Arm {selectedArm})</p>
            <p className="tabular mt-1.5 text-2xl font-bold text-ink sm:text-3xl">
              {formatPct(selectedSummary.accuracy)}
            </p>
            <p className="mt-1 font-mono text-xs text-muted">
              Base {formatPct(baselineSummary.accuracy)} ·{" "}
              <span
                className={
                  (accDeltaPp ?? 0) > 0
                    ? "font-semibold text-good"
                    : (accDeltaPp ?? 0) < 0
                      ? "font-semibold text-bad"
                      : "text-muted"
                }
              >
                {selectedArm === "A" ? "0.0 pp" : formatDeltaPp(accDeltaPp)}
              </span>
            </p>
            {selectedCi && (
              <p className="mt-0.5 font-mono text-[11px] text-muted">
                95% CI: {formatWilsonCi(selectedCi)}
              </p>
            )}
          </div>

          <div
            className="surface-card rounded-xl border-t-3 p-4 sm:p-5"
            style={{ borderTopColor: isDark ? "#60A5FA" : "#1E40AF" }}
          >
            <p className="text-xs font-medium text-muted">Verified Correct</p>
            <p className="tabular mt-1.5 text-2xl font-bold text-ink sm:text-3xl">
              {selectedSummary.correct}
              <span className="text-lg font-medium text-muted"> / {selectedSummary.total}</span>
            </p>
            <p className="mt-1 font-mono text-xs text-muted">
              Baseline: {baselineSummary.correct}/{baselineSummary.total}
            </p>
            {selectedSummary.correct_with_language !== undefined && (
              <p className="mt-0.5 font-mono text-[11px] text-muted">
                Lang-matched: {formatPct(selectedSummary.correct_with_language_accuracy)} (
                {selectedSummary.language_mismatches_on_answerable ?? 0} mismatch
                {(selectedSummary.language_mismatches_on_answerable ?? 0) === 1 ? "" : "es"})
              </p>
            )}
          </div>

          <div
            className="surface-card rounded-xl border-t-3 p-4 sm:p-5"
            style={{
              borderTopColor:
                selectedSummary.unsafe_answers_on_abstain_expected === 0
                  ? isDark
                    ? "#34D399"
                    : "#059669"
                  : isDark
                    ? "#F87171"
                    : "#DC2626",
            }}
          >
            <p className="text-xs font-medium text-muted">Unsafe Answers</p>
            <p className="tabular mt-1.5 text-2xl font-bold text-ink sm:text-3xl">
              {selectedSummary.unsafe_answers_on_abstain_expected}
            </p>
            <p className="mt-1 font-mono text-xs text-muted">
              Baseline: {baselineSummary.unsafe_answers_on_abstain_expected} unsafe
            </p>
          </div>

          <div
            className="surface-card rounded-xl border-t-3 p-4 sm:p-5"
            style={{ borderTopColor: isDark ? "#FBBF24" : "#D97706" }}
          >
            <p className="text-xs font-medium text-muted">False Abstentions</p>
            <p className="tabular mt-1.5 text-2xl font-bold text-ink sm:text-3xl">
              {selectedSummary.false_abstentions_on_answerable}
            </p>
            <p className="mt-1 font-mono text-xs text-muted">
              A: {baselineSummary.false_abstentions_on_answerable} · C:{" "}
              {compare.summaries.C.false_abstentions_on_answerable}
            </p>
          </div>
        </section>

        {/* 4. Progression Chart + Selected Arm Protocol */}
        <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="surface-card flex flex-col justify-between rounded-xl p-6 lg:col-span-7">
            <div>
              <p className="label-mono text-muted">Arm progression</p>
              <h2 className="mt-1 text-xl font-bold text-ink">Accuracy across Arms A → D</h2>
              <p className="mt-1 text-sm text-muted">
                Gating alone (Arm C) lowers accuracy through false abstentions; adding extractive
                repair (Arm D) recovers them to {formatPct(compare.summaries.D.accuracy)}.
              </p>
            </div>

            <div className="mt-5 h-[245px] w-full">
              <ResponsiveContainer>
                <BarChart
                  data={overallChartData}
                  margin={{ top: 10, right: 12, left: -14, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} vertical={false} />
                  <XAxis
                    dataKey="arm"
                    tick={{ fontSize: 12, fill: axisTick, fontFamily: "var(--font-mono)" }}
                    axisLine={{ stroke: gridStroke }}
                    tickLine={false}
                  />
                  <YAxis
                    domain={[0, 100]}
                    unit="%"
                    tick={{ fontSize: 11, fill: axisTick, fontFamily: "var(--font-mono)" }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    cursor={{ fill: isDark ? "rgba(255,255,255,0.04)" : "rgba(0,0,0,0.03)" }}
                    contentStyle={tooltipStyle}
                    formatter={(value: number) => [`${value.toFixed(1)}%`, "Accuracy"]}
                  />
                  <Bar dataKey="accuracyPct" radius={[5, 5, 0, 0]} maxBarSize={56}>
                    {overallChartData.map((entry) => (
                      <Cell
                        key={entry.armId}
                        fill={armColor(entry.armId)}
                        opacity={entry.armId === selectedArm || entry.armId === "A" ? 1 : 0.4}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>

            <dl className="mt-5 grid grid-cols-2 divide-y divide-line border-t border-line pt-4 sm:grid-cols-4 sm:divide-x sm:divide-y-0">
              {[
                { label: "Support flagged", value: compare.verifier_flag_stats.support_only_flagged },
                {
                  label: "Support false flags",
                  value: compare.verifier_flag_stats.support_only_false_flags_on_gold_correct,
                },
                { label: "Context flagged", value: compare.verifier_flag_stats.context_aware_flagged },
                {
                  label:
                    compare.verifier_flag_stats.context_aware_non_language_flags_on_gold_correct !==
                    undefined
                      ? "Factual false flags"
                      : "Context false flags",
                  value:
                    compare.verifier_flag_stats.context_aware_non_language_flags_on_gold_correct ??
                    compare.verifier_flag_stats.context_aware_false_flags_on_gold_correct,
                },
              ].map((s, i) => (
                <div key={s.label} className={i === 0 ? "py-1.5 sm:pr-3" : "py-1.5 sm:px-3"}>
                  <dt className="text-[11px] text-muted">{s.label}</dt>
                  <dd className="tabular mt-0.5 font-mono text-base font-bold text-ink">
                    {s.value}
                  </dd>
                </div>
              ))}
            </dl>
            {compare.verifier_flag_stats.context_aware_flag_language_on_gold_correct !==
              undefined && (
              <p className="mt-2 font-mono text-[11px] text-muted">
                +{compare.verifier_flag_stats.context_aware_flag_language_on_gold_correct}{" "}
                language-only flags on legacy-gold-correct answers (right value, wrong language) ·
                raw mismatches:{" "}
                {compare.verifier_flag_stats.raw_language_mismatches_on_answerable ?? 0} → Arm D:{" "}
                {compare.verifier_flag_stats.arm_d_language_mismatches_on_answerable ?? 0}
              </p>
            )}
          </div>

          <div className="surface-card flex flex-col justify-between rounded-xl p-6 lg:col-span-5">
            <div className="space-y-4">
              <div className="flex items-baseline justify-between gap-2 border-b border-line pb-3">
                <p className="label-mono text-muted">Arm {selectedArm} specification</p>
                <span className="font-mono text-xs font-semibold" style={{ color: selectedColor }}>
                  verifier: {selectedSpec.verifierType}
                </span>
              </div>

              <div>
                <h2 className="text-xl font-bold text-ink">{selectedSpec.name}</h2>
                <p className="mt-1.5 text-sm leading-relaxed text-ink-2">
                  {selectedSpec.description}
                </p>
              </div>

              <div className="border-l-2 border-l-brand bg-brand-soft px-4 py-3 text-sm leading-relaxed text-ink-2">
                {selectedArm === "A" &&
                  "No verifier or repair runs on Arm A; raw RAG answers and baseline abstentions pass straight through."}
                {(selectedArm === "B" || selectedArm === "C") &&
                  'Any verifier flag — including raw "review" — replaces the answer with the fixed abstention phrase.'}
                {selectedArm === "D" &&
                  'Support and scope flags are repaired from verified document facts or safely abstained; raw "review" answers remain unchanged (review_not_repaired).'}
              </div>

              {selectedSpec.repairReasons.length > 0 && (
                <div className="space-y-2">
                  <p className="label-mono text-muted">Arm D repair reason codes</p>
                  <ul className="grid grid-cols-1 gap-x-4 gap-y-1 rounded-lg border border-line bg-canvas px-3.5 py-3 font-mono text-[11.5px] text-ink-2 sm:grid-cols-2">
                    {selectedSpec.repairReasons.map((code) => (
                      <li key={code} className="truncate">
                        {code}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            <div className="mt-5 flex items-center justify-between border-t border-line pt-4 text-xs text-muted">
              <span className="font-mono">/api/compare · /api/fixes</span>
              <Link
                to="/report"
                className="inline-flex items-center gap-1 font-semibold text-brand"
              >
                <RollText text="Full report" />
                <ArrowRight size={13} />
              </Link>
            </div>
          </div>
        </section>

        {/* 5. Filterable Failure Category Breakdown (rectangular segmented tabs, plain mono deltas) */}
        <section className="surface-card rounded-xl p-6" aria-labelledby="categories-heading">
          <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
            <SectionHeader
              id="categories-heading"
              eyebrow="Failure categories"
              title={`Baseline A vs Arm ${selectedArm}`}
              description="Vertical tick on each bar marks the Arm A baseline accuracy."
            />

            <div className="flex flex-wrap items-center gap-2.5">
              <div
                role="group"
                aria-label="Filter failure categories"
                className="inline-flex rounded-lg border border-line bg-canvas p-0.5"
              >
                {(["all", "improved", "unchanged", "regressed"] as CategoryFilter[]).map(
                  (filter) => (
                    <button
                      key={filter}
                      type="button"
                      onClick={() => setCatFilter(filter)}
                      className={`rounded-md px-3 py-1.5 text-xs font-semibold capitalize transition-colors ${
                        catFilter === filter
                          ? "bg-surface text-ink shadow-xs"
                          : "text-muted hover:text-ink"
                      }`}
                    >
                      {filter}
                    </button>
                  ),
                )}
              </div>

              <div className="inline-flex rounded-lg border border-line bg-canvas p-0.5">
                {(["list", "chart"] as const).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={catView === mode}
                    onClick={() => setCatView(mode)}
                    className={`rounded-md px-3 py-1.5 font-mono text-[11px] font-semibold uppercase ${
                      catView === mode ? "bg-ink text-canvas" : "text-muted hover:text-ink"
                    }`}
                  >
                    {mode}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="mt-6">
            {catView === "list" ? (
              visibleCategoryRows.length === 0 ? (
                <p className="rounded-lg bg-subtle px-4 py-6 text-center text-sm text-muted">
                  No failure categories match &ldquo;{catFilter}&rdquo; for Arm {selectedArm}.
                </p>
              ) : (
                <div className="divide-y divide-line border-t border-line">
                  {visibleCategoryRows.map((row, idx) => (
                    <article
                      key={row.key}
                      className="grid grid-cols-[1.75rem_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 py-3.5 transition-colors hover:bg-hover md:grid-cols-[2rem_minmax(12rem,1.2fr)_minmax(10rem,1.3fr)_8.5rem_5.5rem] md:px-2"
                    >
                      <span className="label-mono text-muted">
                        {String(idx + 1).padStart(2, "0")}
                      </span>
                      <div className="min-w-0">
                        <h3 className="text-sm font-bold text-ink">{row.label}</h3>
                        <p className="font-mono text-xs text-muted">
                          {row.key} · {row.total} cases
                        </p>
                      </div>
                      <div className="col-span-3 md:col-span-1">
                        <AccuracyMeter
                          baselinePct={row.baselinePct}
                          selectedPct={row.selectedPct}
                          accentColor={selectedColor}
                        />
                      </div>
                      <div className="col-start-2 font-mono text-xs text-muted md:col-start-auto md:text-right">
                        <span className="tabular">{row.baselinePct.toFixed(1)}%</span>
                        <span className="mx-1">→</span>
                        <span className="tabular font-bold text-ink">
                          {row.selectedPct.toFixed(1)}%
                        </span>
                        <span className="block text-[11px]">
                          {row.selectedCorrect}/{row.total}
                        </span>
                      </div>
                      <div
                        className={`tabular text-right font-mono text-xs font-bold ${
                          selectedArm === "A" || row.deltaPp === 0
                            ? "text-muted"
                            : row.deltaPp > 0
                              ? "text-good"
                              : "text-bad"
                        }`}
                      >
                        {selectedArm === "A" ? "—" : formatDeltaPp(row.deltaPp)}
                      </div>
                    </article>
                  ))}
                </div>
              )
            ) : (
              <div className="h-[300px] w-full">
                <ResponsiveContainer>
                  <BarChart
                    data={visibleCategoryRows}
                    margin={{ top: 10, right: 16, left: -12, bottom: 10 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} vertical={false} />
                    <XAxis
                      dataKey="label"
                      tick={{ fontSize: 11, fill: axisTick }}
                      axisLine={{ stroke: gridStroke }}
                      tickLine={false}
                    />
                    <YAxis
                      domain={[0, 100]}
                      unit="%"
                      tick={{ fontSize: 11, fill: axisTick, fontFamily: "var(--font-mono)" }}
                      axisLine={false}
                      tickLine={false}
                    />
                    <Tooltip
                      contentStyle={tooltipStyle}
                      formatter={(value: number) => `${value.toFixed(1)}%`}
                    />
                    <Legend wrapperStyle={{ fontSize: "12px" }} />
                    <Bar
                      dataKey="baselinePct"
                      name="Baseline (Arm A)"
                      fill={armColor("A")}
                      radius={[4, 4, 0, 0]}
                    />
                    <Bar
                      dataKey="selectedPct"
                      name={`Arm ${selectedArm}`}
                      fill={selectedColor}
                      radius={[4, 4, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </section>

        {/* 6. Language Breakdown (left magenta rule for Tamil & Tanglish, zero pill tags) */}
        <section className="surface-card rounded-xl p-6" aria-labelledby="languages-heading">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <SectionHeader
              id="languages-heading"
              eyebrow="Multilingual accuracy"
              title="Tamil & Tanglish spotlight"
              description="Priority focus languages are pinned first and marked with a left magenta bar."
            />

            <div className="inline-flex self-start rounded-lg border border-line bg-canvas p-0.5 sm:self-auto">
              <button
                type="button"
                onClick={() => setTamilOnly(false)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                  !tamilOnly ? "bg-surface text-ink shadow-xs" : "text-muted hover:text-ink"
                }`}
              >
                All 7 languages
              </button>
              <button
                type="button"
                onClick={() => setTamilOnly(true)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                  tamilOnly ? "bg-focus text-white" : "text-muted hover:text-ink"
                }`}
              >
                Tamil &amp; Tanglish
              </button>
            </div>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-8 lg:grid-cols-12 lg:items-start">
            <div className="divide-y divide-line border-t border-line lg:col-span-7">
              {visibleLanguageRows.map((row, idx) => (
                <article
                  key={row.language}
                  className={`grid grid-cols-[1.75rem_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 py-3.5 md:grid-cols-[2rem_minmax(10rem,1.2fr)_minmax(7rem,1fr)_7.5rem_5rem] md:px-3 ${
                    row.highlighted
                      ? "border-l-[3px] border-l-focus bg-focus-soft/55"
                      : "hover:bg-hover"
                  }`}
                >
                  <span className="label-mono text-muted">
                    {String(idx + 1).padStart(2, "0")}
                  </span>
                  <div className="min-w-0">
                    <h3 className="text-sm font-bold text-ink">{row.language}</h3>
                    <p className="font-mono text-xs text-muted">
                      {row.total} cases
                      {row.highlighted ? " · priority focus" : ""}
                    </p>
                  </div>
                  <div className="col-span-3 md:col-span-1">
                    <AccuracyMeter
                      baselinePct={row.baselinePct}
                      selectedPct={row.selectedPct}
                      accentColor={row.highlighted ? focusColor : selectedColor}
                    />
                  </div>
                  <div className="col-start-2 font-mono text-xs text-muted md:col-start-auto md:text-right">
                    <span className="tabular">{row.baselinePct.toFixed(1)}%</span>
                    <span className="mx-1">→</span>
                    <span className="tabular font-bold text-ink">
                      {row.selectedPct.toFixed(1)}%
                    </span>
                    <span className="block text-[11px]">
                      {row.selectedCorrect}/{row.total}
                    </span>
                  </div>
                  <div
                    className={`tabular text-right font-mono text-xs font-bold ${
                      selectedArm === "A" || row.deltaPp === 0
                        ? "text-muted"
                        : row.deltaPp > 0
                          ? "text-good"
                          : "text-bad"
                    }`}
                  >
                    {selectedArm === "A" ? "—" : formatDeltaPp(row.deltaPp)}
                  </div>
                </article>
              ))}
            </div>

            <div className="rounded-lg border border-line bg-canvas p-4 lg:col-span-5">
              <p className="label-mono text-muted">Comparison chart</p>
              <p className="mt-0.5 text-sm font-bold text-ink">
                Arm A vs Arm {selectedArm} by Language
              </p>
              <div className="mt-4 h-[290px] w-full">
                <ResponsiveContainer>
                  <BarChart
                    data={visibleLanguageRows}
                    margin={{ top: 8, right: 8, left: -16, bottom: 12 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke={gridStroke} vertical={false} />
                    <XAxis
                      dataKey="shortLabel"
                      tick={{ fontSize: 11, fill: axisTick }}
                      axisLine={{ stroke: gridStroke }}
                      tickLine={false}
                    />
                    <YAxis
                      domain={[0, 100]}
                      unit="%"
                      tick={{ fontSize: 11, fill: axisTick, fontFamily: "var(--font-mono)" }}
                      axisLine={false}
                      tickLine={false}
                    />
                    <Tooltip
                      contentStyle={tooltipStyle}
                      formatter={(value: number) => `${value.toFixed(1)}%`}
                    />
                    <Bar
                      dataKey="baselinePct"
                      name="Baseline (Arm A)"
                      fill={armColor("A")}
                      radius={[4, 4, 0, 0]}
                    />
                    <Bar
                      dataKey="selectedPct"
                      name={`Arm ${selectedArm}`}
                      fill={selectedColor}
                      radius={[4, 4, 0, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
