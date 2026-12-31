import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Filter, RefreshCw, Sparkles, X } from "lucide-react";
import {
  fetchBaselineDiagnoses,
  fetchCaseDiagnosis,
  fetchCases,
  fetchLatestLiveBenchmark,
  fetchRunSummary,
  fetchSuites,
} from "../api/client";
import {
  CONTRACT_EXAMPLE_DIAGNOSIS,
  CONTRACT_SUITES_FIXTURE,
  buildContractRunSummary,
} from "../api/diagnoseFixtures";
import type {
  ArmId,
  BaselineDiagnosesResponse,
  CaseDiagnosisResponse,
  CaseRecordItem,
  LiveBenchmarkResponse,
  RunSummaryResponse,
  SuiteItem,
} from "../api/types";
import { CaseDiagnosisPanel } from "../components/CaseDiagnosisPanel";
import { DataSourceNotice } from "../components/DataSourceNotice";
import { RollText } from "../components/RollText";
import { SectionHeader } from "../components/SectionHeader";
import { SourceBadge } from "../components/SourceBadge";
import { EmptyState, LoadingState } from "../components/StateViews";
import { WilsonBar } from "../components/WilsonBar";
import { useTheme } from "../context/ThemeContext";
import {
  ARMS_ORDER,
  CATEGORY_LABELS,
  HIGHLIGHT_LANGUAGES,
  formatPct,
} from "../utils/reportBuilder";

const ARM_COLORS: Record<ArmId, { light: string; dark: string; label: string }> = {
  A: { light: "#64748B", dark: "#94A3B8", label: "Baseline" },
  B: { light: "#2563EB", dark: "#60A5FA", label: "Support Gate" },
  C: { light: "#D97706", dark: "#FBBF24", label: "Context Gate" },
  D: { light: "#059669", dark: "#34D399", label: "Verify + Repair" },
};

function formatWilson(interval: { low: number; high: number } | null): string {
  if (!interval) return "—";
  return `${(interval.low * 100).toFixed(1)}% – ${(interval.high * 100).toFixed(1)}%`;
}

function cellHeatClass(accuracy: number | null): string {
  if (accuracy === null) return "bg-subtle text-muted border-line";
  if (accuracy >= 0.9) return "bg-good-soft text-good border-good-border";
  if (accuracy >= 0.7) return "bg-warn-soft text-warn border-warn-border";
  return "bg-bad-soft text-bad border-bad-border";
}

export function DiagnosePage() {
  const { theme } = useTheme();
  const isDark = theme === "dark";

  const [selectedArm, setSelectedArm] = useState<ArmId>("A");
  const [suites, setSuites] = useState<SuiteItem[]>([]);
  const [summary, setSummary] = useState<RunSummaryResponse | null>(null);
  const [cases, setCases] = useState<CaseRecordItem[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [selectedDiagnosis, setSelectedDiagnosis] = useState<CaseDiagnosisResponse | null>(null);
  const [baselineDiag, setBaselineDiag] = useState<BaselineDiagnosesResponse | null>(null);
  const [liveBench, setLiveBench] = useState<LiveBenchmarkResponse | null>(null);

  const [filterCategory, setFilterCategory] = useState<string | null>(null);
  const [filterLanguage, setFilterLanguage] = useState<string | null>(null);
  const [onlyFailures, setOnlyFailures] = useState(true);
  const [tamilOnly, setTamilOnly] = useState(false);

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [casesLoading, setCasesLoading] = useState(false);
  const [diagnosisLoading, setDiagnosisLoading] = useState(false);
  const [usingContractSample, setUsingContractSample] = useState(false);
  const [noticeMessage, setNoticeMessage] = useState<string | null>(null);

  const armColor = (arm: ArmId) => (isDark ? ARM_COLORS[arm].dark : ARM_COLORS[arm].light);
  const focusColor = isDark ? "#F472B6" : "#BE185D";

  // Load suite availability and arm summary (with honest fallback to docs/api_contract.md).
  const loadSummary = useCallback((arm: ArmId, isManual = false) => {
    const controller = new AbortController();
    if (isManual) setRefreshing(true);
    else setLoading(true);

    Promise.all([
      fetchSuites(controller.signal).catch(() => null),
      fetchBaselineDiagnoses(controller.signal).catch(() => null),
      fetchLatestLiveBenchmark(controller.signal).catch(() => null),
      fetchRunSummary("latest", arm, controller.signal),
    ])
      .then(([suitesRes, baselineRes, liveRes, summaryRes]) => {
        if (controller.signal.aborted) return;
        setSuites(suitesRes ? suitesRes.suites : CONTRACT_SUITES_FIXTURE);
        setBaselineDiag(baselineRes);
        setLiveBench(liveRes);
        setSummary(summaryRes);
        setUsingContractSample(false);
        setNoticeMessage(
          summaryRes.records_available
            ? null
            : "Evaluation artifact loaded, but per-case records are missing — matrix cells and case inspector are paused until full records are included.",
        );
        setLoading(false);
        setRefreshing(false);
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setSuites(CONTRACT_SUITES_FIXTURE);
        setSummary(buildContractRunSummary(arm));
        setUsingContractSample(true);
        setNoticeMessage(
          "No evaluation artifact is mounted under artifacts/part_b/ yet; showing real aggregate numbers and Wilson 95% intervals from docs/api_contract.md (eval_heldout_full_90). Matrix intersections and case replay switch on automatically once records are present.",
        );
        setLoading(false);
        setRefreshing(false);
      });

    return () => controller.abort();
  }, []);

  useEffect(() => {
    return loadSummary(selectedArm, false);
  }, [selectedArm, loadSummary]);

  // Load filtered per-case list only when the backend reports real per-case records.
  useEffect(() => {
    if (!summary || !summary.records_available || usingContractSample) {
      setCases([]);
      setSelectedCaseId(null);
      return;
    }

    const controller = new AbortController();
    setCasesLoading(true);

    fetchCases(
      {
        evaluationId: summary.evaluation_id,
        category: filterCategory,
        language: filterLanguage,
        arm: selectedArm,
        onlyFailures,
      },
      controller.signal,
    )
      .then((res) => {
        if (controller.signal.aborted) return;
        setCases(res.cases);
        setSelectedCaseId((prev) =>
          prev && res.cases.some((c) => c.case_id === prev)
            ? prev
            : (res.cases[0]?.case_id ?? null),
        );
        setCasesLoading(false);
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setCases([]);
        setCasesLoading(false);
      });

    return () => controller.abort();
  }, [summary, usingContractSample, filterCategory, filterLanguage, selectedArm, onlyFailures]);

  // Load diagnosis for the currently selected case.
  useEffect(() => {
    if (!selectedCaseId || !summary || !summary.records_available || usingContractSample) {
      setSelectedDiagnosis(null);
      return;
    }

    const controller = new AbortController();
    setDiagnosisLoading(true);

    fetchCaseDiagnosis(selectedCaseId, summary.evaluation_id, controller.signal)
      .then((diag) => {
        if (controller.signal.aborted) return;
        setSelectedDiagnosis(diag);
        setDiagnosisLoading(false);
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setSelectedDiagnosis(null);
        setDiagnosisLoading(false);
      });

    return () => controller.abort();
  }, [selectedCaseId, summary, usingContractSample]);

  const categories = useMemo(
    () => (summary ? Object.keys(summary.by_category).sort() : []),
    [summary],
  );

  const languages = useMemo(() => {
    if (!summary) return [];
    const all = Object.keys(summary.by_language);
    // Keep Tamil & Tanglish together at the front so judges spot them immediately.
    return all.sort((a, b) => {
      const aHi = HIGHLIGHT_LANGUAGES.has(a) ? 0 : 1;
      const bHi = HIGHLIGHT_LANGUAGES.has(b) ? 0 : 1;
      if (aHi !== bHi) return aHi - bHi;
      return a.localeCompare(b);
    });
  }, [summary]);

  const visibleLanguages = useMemo(
    () => (tamilOnly ? languages.filter((lang) => HIGHLIGHT_LANGUAGES.has(lang)) : languages),
    [languages, tamilOnly],
  );

  const clearFilters = () => {
    setFilterCategory(null);
    setFilterLanguage(null);
  };

  if (loading || !summary) {
    return <LoadingState message="Loading failure diagnostics…" />;
  }

  const tamilBucket = summary.by_language["Tamil"];
  const tanglishBucket = summary.by_language["Romanized Tamil (Tanglish)"];
  const hasMatrix = summary.records_available && summary.matrix !== null;
  const activeFilterCount = (filterCategory ? 1 : 0) + (filterLanguage ? 1 : 0);

  return (
    <div className="page-gutter py-8">
      <div className="mx-auto max-w-7xl space-y-8">
        {/* Hero header + Arm selector */}
        <section
          className="surface-card rounded-xl p-6 sm:p-7"
          aria-labelledby="diagnose-page-title"
        >
          <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
                <SourceBadge source={summary.source} isContractSample={usingContractSample} />
                <span className="border-l border-line pl-4 font-mono text-muted">
                  {summary.evaluation_id}
                </span>
                <span className="border-l border-line pl-4 font-mono text-muted">
                  {summary.total} cases
                </span>
              </div>

              <div>
                <h1
                  id="diagnose-page-title"
                  className="text-2xl font-bold tracking-tight text-ink sm:text-3xl"
                >
                  Failure Diagnosis &amp; Oracle Replay
                </h1>
                <p className="mt-1.5 max-w-2xl text-sm text-ink-2">
                  Inspect where the multilingual RAG pipeline fails across failure types and
                  languages, with 95% Wilson confidence intervals and Tamil / Tanglish spotlighted.
                </p>
              </div>

              {/* Suite availability chips */}
              <div className="flex flex-wrap items-center gap-2 pt-1">
                {suites.map((suite) => (
                  <span
                    key={suite.id}
                    title={suite.description}
                    className={
                      suite.available
                        ? "inline-flex items-center gap-1.5 rounded-md border border-good-border bg-good-soft px-2.5 py-1 font-mono text-[11px] font-semibold text-good"
                        : "inline-flex items-center gap-1.5 rounded-md border border-line bg-subtle px-2.5 py-1 font-mono text-[11px] text-muted"
                    }
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${suite.available ? "bg-good" : "bg-muted/60"}`}
                    />
                    {suite.name}
                    {!suite.available && " (not mounted)"}
                  </span>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              {/* Arm selector */}
              <div
                className="inline-flex rounded-lg border border-line bg-canvas p-1"
                role="tablist"
                aria-label="Inspect evaluation arm"
              >
                {ARMS_ORDER.map((arm) => {
                  const active = selectedArm === arm;
                  return (
                    <button
                      key={arm}
                      type="button"
                      role="tab"
                      aria-selected={active}
                      onClick={() => setSelectedArm(arm)}
                      className={
                        active
                          ? "rounded-md bg-surface px-3 py-1.5 font-mono text-xs font-bold text-ink shadow-xs"
                          : "rounded-md px-3 py-1.5 font-mono text-xs font-medium text-muted transition-colors hover:text-ink"
                      }
                    >
                      Arm {arm}
                    </button>
                  );
                })}
              </div>

              <button
                type="button"
                onClick={() => loadSummary(selectedArm, true)}
                disabled={refreshing}
                className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-canvas px-3 py-2 font-mono text-xs font-semibold text-ink-2 transition-colors hover:text-ink disabled:opacity-60"
                title="Reload from API"
              >
                <RefreshCw size={13} className={refreshing ? "animate-spin" : ""} />
                <RollText text={refreshing ? "Syncing…" : "Refresh"} />
              </button>

              <Link
                to="/fix"
                className="fx-magnet inline-flex items-center gap-2 rounded-lg bg-brand px-4 py-2 text-xs font-semibold text-white"
              >
                Fix Workbench
                <ArrowRight size={14} />
              </Link>
            </div>
          </div>
        </section>

        {/* Honest provenance notice */}
        {noticeMessage && (
          <DataSourceNotice
            message={noticeMessage}
            onRetry={() => loadSummary(selectedArm, true)}
            isRefreshing={refreshing}
          />
        )}

        {/* Completed Live Hybrid Benchmark vs Legacy Deterministic */}
        {liveBench && (
          <section className="surface-card rounded-xl p-6" aria-labelledby="live-hybrid-heading">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <SectionHeader
                id="live-hybrid-heading"
                eyebrow={`Live benchmark · ${liveBench.run_id}`}
                title="Hybrid semantic live run vs deterministic legacy"
                description={`${liveBench.completed_ok ?? 0}/${liveBench.expected_executions ?? 0} completed live runs on Qwen3-4B + bge-m3. Legacy numbers are derived offline on the identical raw answers.`}
              />
              <span className="border-l-2 border-l-good bg-good-soft px-2.5 py-1 font-mono text-[11px] font-semibold tracking-wider text-good">
                STORED LIVE RUN
              </span>
            </div>

            <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {ARMS_ORDER.map((arm) => {
                const entry = liveBench.arms[arm];
                if (!entry) return null;
                return (
                  <div
                    key={arm}
                    className="rounded-lg border border-line bg-canvas p-4"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-bold text-ink">
                        Arm {arm} · {ARM_COLORS[arm].label}
                      </span>
                      <span className="font-mono text-[10px] text-muted">
                        n={entry.completed_ok ?? 0}
                      </span>
                    </div>
                    <p
                      className="mt-2 font-mono text-2xl font-bold tracking-tight"
                      style={{ color: armColor(arm) }}
                    >
                      {formatPct(entry.accuracy)}
                    </p>
                    <p className="mt-1 font-mono text-[11px] text-ink-2">
                      Legacy: {formatPct(entry.legacy_accuracy)}
                      {entry.repair_success_rate !== null &&
                      entry.repair_success_rate !== undefined
                        ? ` · Repair: ${formatPct(entry.repair_success_rate)}`
                        : ""}
                    </p>
                    <p className="mt-1 font-mono text-[10px] text-muted">
                      Semantic: {entry.semantic_model_calls} calls / {entry.semantic_cache_hits} cache hits
                    </p>
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {/* KPI strip */}
        <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Diagnostic summary metrics">
          <div className="surface-card rounded-xl p-5">
            <p className="label-mono text-muted">
              Arm {selectedArm} · {ARM_COLORS[selectedArm].label}
            </p>
            <p
              className="mt-2 font-mono text-3xl font-bold tracking-tight"
              style={{ color: armColor(selectedArm) }}
            >
              {formatPct(summary.accuracy)}
            </p>
            <p className="mt-1 font-mono text-xs text-muted">
              {summary.correct}/{summary.total} · 95% CI {formatWilson(summary.wilson_95)}
            </p>
          </div>

          <div className="surface-card rounded-xl border-focus-border bg-focus-soft p-5">
            <p className="label-mono text-focus">Tamil spotlight</p>
            <p className="mt-2 font-mono text-3xl font-bold tracking-tight text-focus">
              {tamilBucket ? formatPct(tamilBucket.accuracy) : "N/A"}
            </p>
            <p className="mt-1 font-mono text-xs text-ink-2">
              {tamilBucket
                ? `${tamilBucket.correct}/${tamilBucket.total} · CI ${formatWilson(tamilBucket.wilson_95)}`
                : "No Tamil cases in run"}
            </p>
          </div>

          <div className="surface-card rounded-xl border-focus-border bg-focus-soft p-5">
            <p className="label-mono text-focus">Tanglish spotlight</p>
            <p className="mt-2 font-mono text-3xl font-bold tracking-tight text-focus">
              {tanglishBucket ? formatPct(tanglishBucket.accuracy) : "N/A"}
            </p>
            <p className="mt-1 font-mono text-xs text-ink-2">
              {tanglishBucket
                ? `${tanglishBucket.correct}/${tanglishBucket.total} · CI ${formatWilson(tanglishBucket.wilson_95)}`
                : "No Tanglish cases in run"}
            </p>
          </div>

          <div className="surface-card rounded-xl p-5">
            <p className="label-mono text-muted">Safety trade-off</p>
            <div className="mt-2 flex items-baseline gap-4 font-mono">
              <div>
                <span className="text-2xl font-bold text-ink">
                  {summary.unsafe_answers_on_abstain_expected}
                </span>
                <span className="ml-1 text-[11px] text-muted">unsafe</span>
              </div>
              <div className="border-l border-line pl-4">
                <span className="text-2xl font-bold text-warn">
                  {summary.false_abstentions_on_answerable}
                </span>
                <span className="ml-1 text-[11px] text-muted">false abstain</span>
              </div>
            </div>
            <p className="mt-1 text-xs text-muted">
              On abstain-expected vs answerable cases
            </p>
          </div>
        </section>

        {/* Small-sample callout */}
        <section className="flex items-start gap-3 rounded-xl border border-focus-border bg-focus-soft px-5 py-3.5">
          <Sparkles size={16} className="mt-0.5 shrink-0 text-focus" />
          <p className="text-sm text-ink-2">
            <span className="font-semibold text-ink">Why Wilson 95% confidence intervals matter: </span>
            Tamil ({tamilBucket?.total ?? 0} cases) and Romanized Tamil / Tanglish (
            {tanglishBucket?.total ?? 0} cases) are small slices, so raw percentages can swing wildly
            with just 1–2 answers. The whisker bars below show the plausible range instead of
            overstating certainty.
          </p>
        </section>

        {/* Breakdown bars with Wilson CI whiskers */}
        <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="surface-card rounded-xl p-6" aria-labelledby="cat-breakdown-heading">
            <SectionHeader
              id="cat-breakdown-heading"
              eyebrow="By failure type"
              title="Category accuracy & 95% CI"
              description="Click any category to filter the case explorer below."
            />

            <div className="mt-5 space-y-4">
              {categories.map((cat) => {
                const bucket = summary.by_category[cat];
                const isSelected = filterCategory === cat;
                return (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setFilterCategory(isSelected ? null : cat)}
                    className={`w-full rounded-lg border px-3.5 py-2.5 text-left transition-colors ${
                      isSelected
                        ? "border-brand bg-brand-soft"
                        : "border-transparent hover:border-line hover:bg-hover"
                    }`}
                  >
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="text-sm font-semibold text-ink">
                        {CATEGORY_LABELS[cat] ?? cat}
                      </span>
                      <span className="font-mono text-xs text-ink-2">
                        <strong className="text-ink">{formatPct(bucket.accuracy)}</strong> ({bucket.correct}/{bucket.total}) · CI {formatWilson(bucket.wilson_95)}
                      </span>
                    </div>
                    <div className="mt-1.5">
                      <WilsonBar
                        accuracy={bucket.accuracy}
                        interval={bucket.wilson_95}
                        color={armColor(selectedArm)}
                        label={CATEGORY_LABELS[cat] ?? cat}
                      />
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="surface-card rounded-xl p-6" aria-labelledby="lang-breakdown-heading">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <SectionHeader
                id="lang-breakdown-heading"
                eyebrow="By language"
                title="Language accuracy & 95% CI"
                description="Tamil and Tanglish are pinned and highlighted."
              />
              <button
                type="button"
                onClick={() => setTamilOnly((v) => !v)}
                className={
                  tamilOnly
                    ? "rounded-md border border-focus-border bg-focus-soft px-3 py-1.5 font-mono text-xs font-semibold text-focus"
                    : "rounded-md border border-line bg-canvas px-3 py-1.5 font-mono text-xs font-medium text-ink-2 hover:text-ink"
                }
              >
                {tamilOnly ? "Tamil & Tanglish only" : "All languages"}
              </button>
            </div>

            <div className="mt-5 space-y-4">
              {visibleLanguages.map((lang) => {
                const bucket = summary.by_language[lang];
                const isTamil = HIGHLIGHT_LANGUAGES.has(lang);
                const isSelected = filterLanguage === lang;
                return (
                  <button
                    key={lang}
                    type="button"
                    onClick={() => setFilterLanguage(isSelected ? null : lang)}
                    className={`w-full rounded-lg border px-3.5 py-2.5 text-left transition-colors ${
                      isSelected
                        ? "border-brand bg-brand-soft"
                        : isTamil
                          ? "border-focus-border/60 bg-focus-soft/50 hover:bg-focus-soft"
                          : "border-transparent hover:border-line hover:bg-hover"
                    }`}
                  >
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="flex items-center gap-2 text-sm font-semibold text-ink">
                        {lang}
                        {isTamil && (
                          <span className="rounded bg-focus-soft px-1.5 py-0.5 font-mono text-[10px] font-semibold text-focus">
                            FOCUS
                          </span>
                        )}
                      </span>
                      <span className="font-mono text-xs text-ink-2">
                        <strong className="text-ink">{formatPct(bucket.accuracy)}</strong> ({bucket.correct}/{bucket.total}) · CI {formatWilson(bucket.wilson_95)}
                      </span>
                    </div>
                    <div className="mt-1.5">
                      <WilsonBar
                        accuracy={bucket.accuracy}
                        interval={bucket.wilson_95}
                        color={isTamil ? focusColor : armColor(selectedArm)}
                        label={lang}
                      />
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </section>

        {/* Failure-type x Language matrix */}
        <section className="surface-card rounded-xl p-6" aria-labelledby="matrix-heading">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <SectionHeader
              id="matrix-heading"
              eyebrow="Intersection grid"
              title="Failure type × Language matrix"
              description={
                hasMatrix
                  ? `Click any cell to filter the case explorer below for Arm ${selectedArm}.`
                  : "Waiting for per-case records in artifacts/part_b/<id>/evaluation.json — cell intersections are never guessed from marginal totals."
              }
            />
            {activeFilterCount > 0 && (
              <button
                type="button"
                onClick={clearFilters}
                className="inline-flex items-center gap-1.5 rounded-md border border-line bg-canvas px-3 py-1.5 font-mono text-xs font-semibold text-ink-2 hover:text-ink"
              >
                <X size={13} />
                Clear filters ({activeFilterCount})
              </button>
            )}
          </div>

          <div className="mt-5 overflow-x-auto">
            <table className="w-full min-w-[760px] border-separate border-spacing-1.5 text-left text-xs">
              <thead>
                <tr>
                  <th className="w-48 px-2 py-2 font-mono text-[11px] font-semibold uppercase tracking-wider text-muted">
                    Failure type
                  </th>
                  {visibleLanguages.map((lang) => {
                    const isTamil = HIGHLIGHT_LANGUAGES.has(lang);
                    return (
                      <th
                        key={lang}
                        className={`px-2 py-2 text-center font-mono text-[11px] font-semibold ${
                          isTamil ? "text-focus" : "text-muted"
                        }`}
                      >
                        {lang === "Romanized Tamil (Tanglish)" ? "Tanglish" : lang}
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {categories.map((cat) => (
                  <tr key={cat}>
                    <td className="px-2 py-2 text-xs font-semibold text-ink">
                      {CATEGORY_LABELS[cat] ?? cat}
                    </td>
                    {visibleLanguages.map((lang) => {
                      const cell = summary.matrix?.[cat]?.[lang] ?? null;
                      const isSelected = filterCategory === cat && filterLanguage === lang;
                      if (!hasMatrix) {
                        return (
                          <td key={`${cat}-${lang}`}>
                            <div className="flex h-12 items-center justify-center rounded-lg border border-dashed border-line bg-canvas font-mono text-[10px] text-muted">
                              —
                            </div>
                          </td>
                        );
                      }
                      if (!cell || cell.total === 0) {
                        return (
                          <td key={`${cat}-${lang}`}>
                            <div className="flex h-12 items-center justify-center rounded-lg border border-line bg-subtle/60 font-mono text-[10px] text-muted">
                              n=0
                            </div>
                          </td>
                        );
                      }
                      return (
                        <td key={`${cat}-${lang}`}>
                          <button
                            type="button"
                            onClick={() => {
                              setFilterCategory(isSelected ? null : cat);
                              setFilterLanguage(isSelected ? null : lang);
                            }}
                            title={`${CATEGORY_LABELS[cat] ?? cat} · ${lang}: ${cell.correct}/${cell.total} (${formatPct(cell.accuracy)}), 95% CI ${formatWilson(cell.wilson_95)}`}
                            className={`flex h-12 w-full flex-col items-center justify-center rounded-lg border font-mono transition-transform hover:scale-[1.02] ${cellHeatClass(cell.accuracy)} ${
                              isSelected ? "ring-2 ring-brand ring-offset-1 ring-offset-surface" : ""
                            }`}
                          >
                            <span className="text-xs font-bold">{formatPct(cell.accuracy)}</span>
                            <span className="text-[10px] opacity-80">
                              {cell.correct}/{cell.total}
                            </span>
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        {/* Case explorer + Oracle replay inspector */}
        <section className="surface-card rounded-xl p-6" aria-labelledby="case-explorer-heading">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <SectionHeader
              id="case-explorer-heading"
              eyebrow="Case-level inspection"
              title="Oracle replay & verifier trace"
              description={
                hasMatrix
                  ? "Compare original raw output, oracle-only output, verifier flags, and Arm D repair."
                  : "Live case browsing activates once evaluation.json contains per-case records. Below is the real EX-1 verifier example from docs/verifier_repair_contract.md."
              }
            />

            {hasMatrix && (
              <button
                type="button"
                onClick={() => setOnlyFailures((v) => !v)}
                className={
                  onlyFailures
                    ? "inline-flex items-center gap-1.5 rounded-md border border-bad-border bg-bad-soft px-3 py-1.5 font-mono text-xs font-semibold text-bad"
                    : "inline-flex items-center gap-1.5 rounded-md border border-line bg-canvas px-3 py-1.5 font-mono text-xs font-medium text-ink-2 hover:text-ink"
                }
              >
                <Filter size={13} />
                {onlyFailures ? "Failures only" : "All cases"}
              </button>
            )}
          </div>

          {!hasMatrix ? (
            <div className="mt-5">
              <CaseDiagnosisPanel diagnosis={CONTRACT_EXAMPLE_DIAGNOSIS} isContractExample />
            </div>
          ) : (
            <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-[20rem_minmax(0,1fr)]">
              {/* Filtered case list */}
              <div className="space-y-2">
                {casesLoading ? (
                  <div className="space-y-2">
                    {[0, 1, 2, 3].map((i) => (
                      <div key={i} className="skeleton h-16 rounded-lg" />
                    ))}
                  </div>
                ) : cases.length === 0 ? (
                  <EmptyState
                    title="No matching cases"
                    message="Adjust the failure-type, language, or failures-only filters to inspect other cases."
                  />
                ) : (
                  <div className="max-h-[34rem] space-y-2 overflow-y-auto pr-1">
                    {cases.map((item) => {
                      const active = item.case_id === selectedCaseId;
                      return (
                        <button
                          key={item.case_id}
                          type="button"
                          onClick={() => setSelectedCaseId(item.case_id)}
                          className={`w-full rounded-lg border p-3 text-left transition-colors ${
                            active
                              ? "border-brand bg-brand-soft"
                              : "border-line bg-canvas hover:bg-hover"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-xs font-bold text-ink">
                              {item.case_id}
                            </span>
                            <span
                              className={
                                item.correct
                                  ? "font-mono text-[10px] font-semibold text-good"
                                  : "font-mono text-[10px] font-semibold text-bad"
                              }
                            >
                              {item.correct ? "PASS" : "FAIL"}
                            </span>
                          </div>
                          <p className="mt-1 line-clamp-1 text-xs text-ink-2">
                            {item.question || item.base_answer || "No question text recorded"}
                          </p>
                          <div className="mt-1.5 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-muted">
                            <span>{CATEGORY_LABELS[item.category] ?? item.category}</span>
                            <span>·</span>
                            <span className={item.highlighted_language ? "font-semibold text-focus" : ""}>
                              {item.language === "Romanized Tamil (Tanglish)" ? "Tanglish" : item.language}
                            </span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Inspector */}
              <div>
                {selectedDiagnosis ? (
                  <CaseDiagnosisPanel
                    diagnosis={selectedDiagnosis}
                    loading={diagnosisLoading}
                  />
                ) : (
                  <EmptyState
                    title="Select a case"
                    message="Pick a case from the list (or click a matrix cell) to inspect verifier checks and oracle replay."
                  />
                )}
              </div>
            </div>
          )}
        </section>

        {/* 6 Real Baseline Failures — Oracle Replay */}
        {baselineDiag && baselineDiag.records.length > 0 && (
          <section className="surface-card rounded-xl p-6" aria-labelledby="baseline-oracle-heading">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <SectionHeader
                id="baseline-oracle-heading"
                eyebrow={`Oracle replay · ${baselineDiag.diagnosis_id}`}
                title={`${baselineDiag.total} baseline failures diagnosed`}
                description="Re-running each baseline failure with ONLY the gold documents separates extra-context distractions from model/answer errors."
              />
              <span className="font-mono text-xs text-muted">
                {baselineDiag.records.filter((r) => r.oracle_corrected).length} fixed by gold-only context ·{" "}
                {baselineDiag.records.filter((r) => !r.oracle_corrected).length} stayed wrong
              </span>
            </div>

            <div className="mt-5 grid grid-cols-1 gap-4 lg:grid-cols-2">
              {baselineDiag.records.map((rec) => {
                const isDistractor = rec.oracle_corrected;
                return (
                  <article
                    key={rec.qid}
                    className="flex flex-col gap-3 rounded-xl border border-line bg-canvas p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-xs font-bold text-ink">{rec.qid}</span>
                      <span
                        className={
                          isDistractor
                            ? "rounded border border-warn-border bg-warn-soft px-2 py-0.5 font-mono text-[10px] font-semibold text-warn"
                            : "rounded border border-bad-border bg-bad-soft px-2 py-0.5 font-mono text-[10px] font-semibold text-bad"
                        }
                      >
                        {isDistractor ? "Distractor / context" : "Answer / support error"}
                      </span>
                    </div>

                    {rec.question && (
                      <p className="text-sm font-semibold text-ink">{rec.question}</p>
                    )}

                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                      <div className="rounded-lg border border-line bg-surface p-2.5">
                        <p className="label-mono text-muted">Original answer</p>
                        <p className="mt-1 text-xs font-medium text-ink">
                          {rec.original_answer ?? "—"}
                        </p>
                      </div>
                      <div className="rounded-lg border border-line bg-surface p-2.5">
                        <p className="label-mono text-muted">Oracle-only answer</p>
                        <p className="mt-1 text-xs font-medium text-ink">
                          {rec.oracle_answer ?? "—"}
                        </p>
                      </div>
                    </div>

                    <p className="text-xs leading-relaxed text-ink-2">{rec.explanation}</p>

                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[10px] text-muted">
                      <span>Gold: {rec.relevant_doc_ids.join(", ") || "—"}</span>
                      <span>·</span>
                      <span>
                        Original ctx: {rec.original_context_doc_ids.join(", ") || "—"}
                      </span>
                    </div>
                  </article>
                );
              })}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
