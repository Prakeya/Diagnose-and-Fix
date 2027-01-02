import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  ChevronDown,
  Cpu,
  FileText,
  Loader2,
  Play,
  Square,
  Zap,
} from "lucide-react";
import {
  ApiClientError,
  cancelLiveRun,
  fetchLiveRun,
  fetchLiveStatus,
  fetchQueryJob,
  fetchRuns,
  fetchSuites,
  startSuiteRun,
  submitQueryJob,
} from "../api/client";
import type {
  ArmId,
  LiveQueryJob,
  LiveQueryResponse,
  LiveRun,
  LiveServiceStatus,
  LiveStage,
  SuiteItem,
} from "../api/types";
import { SectionHeader } from "../components/SectionHeader";
import { SourceBadge } from "../components/SourceBadge";

const ARMS: { id: ArmId; title: string; subtitle: string }[] = [
  { id: "A", title: "Raw", subtitle: "No verifier" },
  { id: "B", title: "Support gate", subtitle: "Support-only verifier" },
  { id: "C", title: "Context gate", subtitle: "Context-aware verifier" },
  { id: "D", title: "Verify + repair", subtitle: "Context-aware + repair" },
];

/** Canonical labels understood by diagnose_fix.language.detect_language. */
const LANGUAGES = ["Tamil", "Tanglish", "English", "Hindi", "Hinglish", "Telugu", "Kannada"];

/** Questions taken from data/test_queries.jsonl (Q001 in each language). */
const SAMPLES: { language: string; question: string }[] = [
  { language: "Tamil", question: "VoltEdge X200 ஸ்மார்ட்போனின் ரிட்டர்ன் காலம் எத்தனை நாட்கள்?" },
  { language: "Tanglish", question: "VoltEdge X200 phone oda return period evlo naal?" },
  { language: "English", question: "What is the return period for the VoltEdge X200 smartphone?" },
  { language: "Hindi", question: "VoltEdge X200 स्मार्टफोन की रिटर्न अवधि कितने दिन है?" },
  { language: "Telugu", question: "VoltEdge X200 స్మార్ట్‌ఫోన్ రిటర్న్ వ్యవధి ఎన్ని రోజులు?" },
  { language: "Kannada", question: "VoltEdge X200 ಸ್ಮಾರ್ಟ್‌ಫೋನ್‌ನ ರಿಟರ್ನ್ ಅವಧಿ ಎಷ್ಟು ದಿನಗಳು?" },
];

const FALLBACK_SUITES: SuiteItem[] = [
  { id: "baseline_50", name: "Baseline 50", description: "50-query multilingual baseline suite", available: true },
  { id: "adversarial_dev_30", name: "Adversarial Dev 30", description: "30-case development split", available: true },
  { id: "adversarial_heldout_90", name: "Adversarial Held-out 90", description: "90-case frozen held-out split", available: true },
];

const SECONDS_PER_CASE = 28;
const POLL_MS = 1000;

type StepId = "queued" | "retrieving_generating" | "verifying" | "repairing" | "complete";

function stepsForArm(arm: ArmId): { id: StepId; label: string }[] {
  const steps: { id: StepId; label: string }[] = [
    { id: "queued", label: "Queued" },
    { id: "retrieving_generating", label: "Retrieve + generate" },
  ];
  if (arm !== "A") steps.push({ id: "verifying", label: "Verify" });
  if (arm === "D") steps.push({ id: "repairing", label: "Repair" });
  steps.push({ id: "complete", label: "Done" });
  return steps;
}

function stageIndex(stage: LiveStage, arm: ArmId): number {
  const steps = stepsForArm(arm);
  if (stage === "loading_pipeline") return 1;
  if (stage === "complete" || stage === "done") return steps.length - 1;
  const idx = steps.findIndex((s) => s.id === stage);
  return idx < 0 ? 0 : idx;
}

function errorMessage(err: unknown): string {
  if (err instanceof ApiClientError) return `${err.message} (${err.code})`;
  if (err instanceof Error) return err.message;
  return "Unexpected error";
}

function formatSeconds(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value >= 100 ? `${value.toFixed(0)} s` : `${value.toFixed(1)} s`;
}

function useElapsed(startIso: string | null | undefined, running: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(id);
  }, [running]);
  if (!startIso) return 0;
  return Math.max(0, (now - new Date(startIso).getTime()) / 1000);
}

/* ------------------------------------------------------------------ */

export function TestPage() {
  const [status, setStatus] = useState<LiveServiceStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);

  const refreshStatus = useCallback(async () => {
    try {
      setStatus(await fetchLiveStatus());
      setStatusError(null);
    } catch (err) {
      setStatusError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    void refreshStatus();
    const id = window.setInterval(() => void refreshStatus(), 5000);
    return () => window.clearInterval(id);
  }, [refreshStatus]);

  return (
    <div className="page-gutter py-8">
      <div className="mx-auto max-w-7xl space-y-6">
        <section className="surface-card rounded-xl p-6 sm:p-7" aria-labelledby="test-page-title">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
                <SourceBadge source="live" />
                <WorkerStatusLine status={status} error={statusError} />
              </div>
              <div>
                <h1
                  id="test-page-title"
                  className="text-2xl font-bold tracking-tight text-ink sm:text-3xl"
                >
                  Live Test &amp; Suite Runner
                </h1>
                <p className="mt-1.5 max-w-2xl text-sm text-ink-2">
                  Ask one question in any of the seven supported languages (Tamil and Tanglish
                  included) and watch it run through retrieval, generation and the selected fix arm.
                  Or queue a benchmark suite on the same CPU worker.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2.5">
              <Link
                to="/diagnose"
                className="fx-fill inline-flex items-center gap-2 rounded-lg border border-line bg-canvas px-4 py-2.5 text-sm font-semibold text-ink"
              >
                Diagnose
              </Link>
              <Link
                to="/fix"
                className="fx-magnet inline-flex items-center gap-2 rounded-lg bg-brand px-5 py-2.5 text-sm font-semibold text-white"
              >
                Open Fix Workbench
                <ArrowRight size={15} />
              </Link>
            </div>
          </div>

          {status && status.live_ready === false ? (
            <div
              role="status"
              className="mt-5 flex flex-col gap-2.5 border-l-2 border-l-warn bg-warn-soft px-4 py-3.5 text-sm text-ink-2"
            >
              <div className="flex items-start gap-2.5">
                <AlertTriangle size={16} className="mt-0.5 shrink-0 text-warn" />
                <div className="space-y-1">
                  <p className="font-semibold text-ink">
                    Lightweight mode active — stored benchmarks are ready; live LLM weights/packages are not loaded here.
                  </p>
                  <p className="leading-relaxed">
                    {status.setup_hint ??
                      "Install ML dependencies (INSTALL_PIPELINE_DEPS=1) and download model weights (python scripts/download_models.py) to run live queries."}
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 pl-6 font-mono text-xs">
                <Link
                  to="/diagnose"
                  className="rounded border border-warn-border bg-surface px-2.5 py-1 font-semibold text-ink hover:bg-hover"
                >
                  Open Diagnose (stored)
                </Link>
                <Link
                  to="/fix"
                  className="rounded border border-warn-border bg-surface px-2.5 py-1 font-semibold text-ink hover:bg-hover"
                >
                  Open Fix Workbench (94.4%)
                </Link>
                <Link
                  to="/report"
                  className="rounded border border-warn-border bg-surface px-2.5 py-1 font-semibold text-ink hover:bg-hover"
                >
                  Open Report
                </Link>
              </div>
            </div>
          ) : (
            <div className="mt-5 flex items-start gap-3 border-l-2 border-l-brand bg-brand-soft px-4 py-3 text-sm text-ink-2">
              <Cpu size={16} className="mt-0.5 shrink-0 text-brand" />
              <p className="leading-relaxed">
                <strong className="text-ink">Runs on the local CPU, one question at a time.</strong>{" "}
                Qwen3-4B takes about {SECONDS_PER_CASE} s per question with the frozen baseline
                settings. Questions you already asked with the same arm come back instantly from the
                cache. Everything on this screen is live; stored benchmark numbers are on the Fix
                and Report screens.
              </p>
            </div>
          )}
        </section>

        <LiveQueryPanel onFinished={refreshStatus} />
        <SuiteRunPanel onChanged={refreshStatus} />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */

function WorkerStatusLine({
  status,
  error,
}: {
  status: LiveServiceStatus | null;
  error: string | null;
}) {
  let text = "Checking worker…";
  let tone = "text-muted";
  if (error) {
    text = "Backend unreachable";
    tone = "text-bad";
  } else if (status) {
    if (status.live_ready === false) {
      text = "Lightweight mode · live ML deps/models not installed";
      tone = "text-warn";
    } else if (status.load_error) {
      text = "Pipeline failed to load";
      tone = "text-bad";
    } else if (status.pipeline_loading) {
      text = "Loading models…";
      tone = "text-warn";
    } else if (status.worker_busy) {
      text = `Worker busy · ${status.queued_queries} queued`;
      tone = "text-warn";
    } else if (status.pipeline_loaded) {
      text = "Worker idle · models loaded";
      tone = "text-good";
    } else {
      text = "Worker idle · models load on first question";
    }
  }
  return (
    <span
      className={`border-l border-line pl-4 font-mono ${tone}`}
      title={status?.load_error ?? error ?? status?.config_hash ?? undefined}
    >
      {text}
      {status && (
        <span className="ml-3 text-muted">
          {status.semantic_mode} · cfg {status.config_hash.slice(0, 8)}
        </span>
      )}
    </span>
  );
}

/* ------------------------------------------------------------------ */

function ArmPicker({ value, onChange, disabled }: { value: ArmId; onChange: (arm: ArmId) => void; disabled?: boolean }) {
  return (
    <div role="radiogroup" aria-label="Fix arm" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {ARMS.map((arm) => {
        const selected = arm.id === value;
        return (
          <button
            key={arm.id}
            type="button"
            role="radio"
            aria-checked={selected}
            disabled={disabled}
            onClick={() => onChange(arm.id)}
            className={`rounded-lg border px-3 py-2 text-left transition-colors disabled:opacity-50 ${
              selected ? "border-brand bg-brand-soft" : "border-line bg-canvas hover:bg-hover"
            }`}
          >
            <span className="flex items-baseline gap-2">
              <span className={`font-mono text-sm font-bold ${selected ? "text-brand" : "text-ink"}`}>{arm.id}</span>
              <span className="text-sm font-semibold text-ink">{arm.title}</span>
            </span>
            <span className="block text-xs text-muted">{arm.subtitle}</span>
          </button>
        );
      })}
    </div>
  );
}

function LiveQueryPanel({ onFinished }: { onFinished: () => void }) {
  const [question, setQuestion] = useState(SAMPLES[0].question);
  const [language, setLanguage] = useState<string>("Tamil");
  const [arm, setArm] = useState<ArmId>("D");
  const [job, setJob] = useState<LiveQueryJob | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const pollRef = useRef<number | null>(null);

  const stopPolling = () => {
    if (pollRef.current !== null) {
      window.clearTimeout(pollRef.current);
      pollRef.current = null;
    }
  };
  useEffect(() => stopPolling, []);

  const poll = useCallback(
    (jobId: string) => {
      pollRef.current = window.setTimeout(async () => {
        try {
          const next = await fetchQueryJob(jobId);
          setJob(next);
          if (next.status === "done" || next.status === "error") {
            onFinished();
            return;
          }
        } catch (err) {
          setSubmitError(errorMessage(err));
          return;
        }
        poll(jobId);
      }, POLL_MS);
    },
    [onFinished],
  );

  const running = job !== null && (job.status === "queued" || job.status === "running");

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    if (!question.trim() || running) return;
    stopPolling();
    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await submitQueryJob({
        question,
        language: language || null,
        arm,
        fixes: null,
      });
      setJob(created);
      if (created.status === "queued" || created.status === "running") poll(created.job_id);
      else onFinished();
    } catch (err) {
      setJob(null);
      setSubmitError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="surface-card rounded-xl p-6" aria-labelledby="live-query-heading">
      <SectionHeader
        id="live-query-heading"
        eyebrow="01 · Live question"
        title="Ask the RAG system"
        description="POST /api/query/jobs → run_pipeline(question, language, arm). The answer shown is repaired_answer; the raw model answer appears below it when the arm changed it."
      />

      <form onSubmit={submit} className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-3">
          <label htmlFor="live-question" className="label-mono text-muted">
            Question
          </label>
          <textarea
            id="live-question"
            dir="auto"
            lang={language === "Tamil" ? "ta" : undefined}
            rows={3}
            maxLength={2000}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void submit();
            }}
            className="w-full resize-y rounded-lg border border-line bg-canvas px-3.5 py-2.5 text-base text-ink focus:border-focus-border focus:outline-none"
            placeholder="Type a question in Tamil, Tanglish, English, Hindi, Hinglish, Telugu or Kannada"
          />
          <div className="flex flex-wrap gap-1.5" aria-label="Sample questions">
            {SAMPLES.map((s) => {
              const isSelected = language === s.language;
              const isTamilFocus = s.language === "Tamil" || s.language === "Tanglish";
              return (
                <button
                  key={s.language}
                  type="button"
                  aria-pressed={isSelected}
                  onClick={() => {
                    setQuestion(s.question);
                    setLanguage(s.language);
                  }}
                  className={`rounded-md border px-2.5 py-1 text-xs font-semibold transition-colors ${
                    isSelected
                      ? "border-brand bg-brand-soft text-brand ring-1 ring-brand/40"
                      : isTamilFocus
                        ? "border-focus-border bg-focus-soft/60 text-focus hover:bg-focus-soft"
                        : "border-line bg-canvas text-ink-2 hover:bg-hover"
                  }`}
                >
                  {s.language} sample
                </button>
              );
            })}
          </div>
        </div>

        <div className="space-y-3">
          <label htmlFor="live-language" className="label-mono text-muted">
            Language hint
          </label>
          <select
            id="live-language"
            value={language}
            onChange={(e) => {
              const nextLang = e.target.value;
              setLanguage(nextLang);
              // If the box currently holds a built-in sample (not custom user text),
              // switch it to the matching language sample automatically.
              const isShowingSample = SAMPLES.some((s) => s.question === question);
              if (isShowingSample && nextLang) {
                const match = SAMPLES.find((s) => s.language === nextLang);
                if (match) setQuestion(match.question);
              }
            }}
            className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink"
          >
            <option value="">Auto-detect</option>
            {LANGUAGES.map((l) => (
              <option key={l} value={l}>
                {l}
              </option>
            ))}
          </select>
          <p className="text-xs text-muted">
            Sets the answer language and the verifier&apos;s language check. It does not change
            which documents are retrieved.
          </p>
        </div>

        <div className="space-y-3 lg:col-span-2">
          <span className="label-mono text-muted">Fix arm</span>
          <ArmPicker value={arm} onChange={setArm} disabled={running} />
        </div>

        <div className="flex flex-wrap items-center gap-3 lg:col-span-2">
          <button
            type="submit"
            disabled={running || submitting || !question.trim()}
            className="fx-magnet inline-flex items-center gap-2 rounded-lg bg-brand px-5 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-60"
          >
            {running || submitting ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />}
            {running ? "Running…" : "Run live question"}
          </button>
          <span className="text-xs text-muted">⌘/Ctrl + Enter</span>
        </div>
      </form>

      {submitError && <InlineError message={submitError} />}
      {job && <QueryProgress job={job} />}
      {job?.result && <AnswerCard result={job.result} />}
      {job?.status === "error" && !job.result && job.error && (
        <InlineError message={`${job.error.message} (${job.error.code})`} />
      )}
    </section>
  );
}

function InlineError({ message }: { message: string }) {
  return (
    <div role="alert" className="mt-5 flex items-start gap-3 rounded-lg border border-bad-border bg-bad-soft px-4 py-3 text-sm text-ink-2">
      <AlertTriangle size={16} className="mt-0.5 shrink-0 text-bad" />
      <p className="break-words">{message}</p>
    </div>
  );
}

function QueryProgress({ job }: { job: LiveQueryJob }) {
  const running = job.status === "queued" || job.status === "running";
  const elapsed = useElapsed(job.started_at ?? job.created_at, running);
  const steps = stepsForArm(job.arm);
  const current = job.status === "done" ? steps.length - 1 : stageIndex(job.stage, job.arm);
  const failed = job.status === "error";

  return (
    <div className="mt-6 rounded-lg border border-line bg-canvas p-4" aria-live="polite">
      <ol className="flex flex-wrap items-center gap-x-2 gap-y-2">
        {steps.map((step, idx) => {
          const done = idx < current || (idx === current && job.status === "done");
          const active = idx === current && running;
          const errored = failed && idx === current;
          return (
            <li key={step.id} className="flex items-center gap-2">
              <span
                className={`inline-flex h-6 w-6 items-center justify-center rounded-full border text-[11px] font-bold ${
                  errored
                    ? "border-bad bg-bad-soft text-bad"
                    : done
                      ? "border-good bg-good-soft text-good"
                      : active
                        ? "border-brand bg-brand-soft text-brand"
                        : "border-line text-muted"
                }`}
              >
                {done ? <Check size={12} /> : active ? <Loader2 size={12} className="animate-spin" /> : idx + 1}
              </span>
              <span className={`text-sm ${active ? "font-semibold text-ink" : "text-ink-2"}`}>{step.label}</span>
              {idx < steps.length - 1 && <span className="mx-1 h-px w-6 bg-line" aria-hidden />}
            </li>
          );
        })}
      </ol>
      <p className="mt-3 font-mono text-xs text-muted">
        {job.status === "queued" &&
          (job.queue_position > 0
            ? `Waiting for the CPU worker · ${job.queue_position} question(s) ahead`
            : "Waiting for the CPU worker")}
        {job.status === "running" &&
          (job.stage === "loading_pipeline"
            ? `Loading models (first question only) · ${elapsed.toFixed(0)} s`
            : `Running · ${elapsed.toFixed(0)} s elapsed (≈${SECONDS_PER_CASE} s typical)`)}
        {job.status === "done" &&
          (job.result?.cache_hit ? "Served from cache (same question, language and arm)" : `Finished · run ${job.run_id}`)}
        {job.status === "error" && "Failed"}
      </p>
    </div>
  );
}

const VERIFIER_LABEL: Record<LiveQueryResponse["verifier_action"], { text: string; tone: string }> = {
  not_checked: { text: "Not checked (arm A)", tone: "text-muted" },
  pass: { text: "Verifier passed", tone: "text-good" },
  flag: { text: "Verifier flagged", tone: "text-warn" },
  error: { text: "Pipeline error", tone: "text-bad" },
};

function AnswerCard({ result }: { result: LiveQueryResponse }) {
  const verifier = VERIFIER_LABEL[result.verifier_action] ?? VERIFIER_LABEL.error;
  const changed = result.repaired_answer !== result.answer;
  const cited = new Set(result.citations);

  return (
    <article className="mt-5 rounded-xl border border-line bg-surface p-5" aria-label="Live answer">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
        <SourceBadge source="live" />
        {result.cache_hit && (
          <span className="inline-flex items-center gap-1 font-mono font-semibold text-brand">
            <Zap size={12} /> CACHED
          </span>
        )}
        <span className="font-mono text-muted">arm {result.arm}</span>
        <span className="font-mono text-muted">
          language {result.language ?? "auto"}
          {result.resolved_language && result.resolved_language !== result.language
            ? ` → ${result.resolved_language}`
            : ""}
        </span>
        <span className="font-mono text-muted">latency {formatSeconds(result.latency_s)}</span>
      </div>

      <div className="mt-4">
        <p className="label-mono text-muted">{result.abstained ? "Answer · abstained" : "Answer"}</p>
        <p dir="auto" className="mt-1 text-xl font-semibold leading-snug text-ink">
          {result.repaired_answer || result.answer || "—"}
        </p>
        {changed && (
          <p dir="auto" className="mt-2 text-sm text-ink-2">
            <span className="label-mono mr-2 text-muted">Raw model answer</span>
            <span className="line-through decoration-bad/60">{result.answer || "—"}</span>
          </p>
        )}
      </div>

      <dl className="mt-5 grid gap-4 border-t border-line pt-4 text-sm sm:grid-cols-3">
        <div>
          <dt className="label-mono text-muted">Citations</dt>
          <dd className="mt-1 flex flex-wrap gap-1.5">
            {result.citations.length === 0 && <span className="text-muted">None</span>}
            {result.citations.map((c) => (
              <span key={c} className="rounded border border-good-border bg-good-soft px-1.5 py-0.5 font-mono text-xs font-semibold text-good">
                {c}
              </span>
            ))}
          </dd>
        </div>
        <div>
          <dt className="label-mono text-muted">Verifier</dt>
          <dd className={`mt-1 font-semibold ${verifier.tone}`}>{verifier.text}</dd>
        </div>
        <div>
          <dt className="label-mono text-muted">Repair</dt>
          <dd className="mt-1 font-mono text-xs text-ink-2">
            {result.repair_reason}
            {result.repair_changed ? " · changed" : ""}
          </dd>
        </div>
        {result.verifier_reason && (
          <div className="sm:col-span-3">
            <dt className="label-mono text-muted">Verifier reason</dt>
            <dd className="mt-1 break-words text-ink-2">{result.verifier_reason}</dd>
          </div>
        )}
      </dl>

      <div className="mt-5 border-t border-line pt-4">
        <p className="label-mono text-muted">
          Retrieved documents ({result.retrieved_doc_ids.length} retrieved, {result.retrieved_documents.length} in context)
        </p>
        <div className="mt-2 space-y-2">
          {result.retrieved_documents.map((doc) => (
            <details key={doc.doc_id} className="group rounded-lg border border-line bg-canvas" open={cited.has(doc.doc_id) && doc.doc_id === result.citations[0]}>
              <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2 text-sm">
                <FileText size={14} className="text-muted" />
                <span className="font-mono font-semibold text-ink">{doc.doc_id}</span>
                {cited.has(doc.doc_id) && (
                  <span className="font-mono text-[11px] font-semibold text-good">CITED</span>
                )}
                <ChevronDown size={14} className="ml-auto text-muted transition-transform group-open:rotate-180" />
              </summary>
              <p dir="auto" className="whitespace-pre-wrap border-t border-line px-3 py-2 text-sm leading-relaxed text-ink-2">
                {doc.text}
              </p>
            </details>
          ))}
          {result.retrieved_documents.length === 0 && (
            <p className="text-sm text-muted">No document text returned.</p>
          )}
        </div>
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------ */

function SuiteRunPanel({ onChanged }: { onChanged: () => void }) {
  const [suites, setSuites] = useState<SuiteItem[]>(FALLBACK_SUITES);
  const [suiteId, setSuiteId] = useState("adversarial_dev_30");
  const [arm, setArm] = useState<ArmId>("D");
  const [limit, setLimit] = useState<string>("5");
  const [run, setRun] = useState<LiveRun | null>(null);
  const [recent, setRecent] = useState<LiveRun[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const pollRef = useRef<number | null>(null);

  const loadRecent = useCallback(async () => {
    try {
      const body = await fetchRuns();
      setRecent(body.live_runs.filter((r) => r.kind === "suite").slice(0, 8));
    } catch {
      // the list is optional; the runner still works
    }
  }, []);

  useEffect(() => {
    fetchSuites()
      .then((body) => setSuites(body.suites))
      .catch(() => setSuites(FALLBACK_SUITES));
    void loadRecent();
    return () => {
      if (pollRef.current !== null) window.clearTimeout(pollRef.current);
    };
  }, [loadRecent]);

  const poll = useCallback(
    (runId: string) => {
      pollRef.current = window.setTimeout(async () => {
        try {
          const next = await fetchLiveRun(runId);
          setRun(next);
          if (next.status === "queued" || next.status === "running") {
            poll(runId);
          } else {
            onChanged();
            void loadRecent();
          }
        } catch (err) {
          setError(errorMessage(err));
        }
      }, POLL_MS);
    },
    [loadRecent, onChanged],
  );

  const active = run !== null && (run.status === "queued" || run.status === "running");
  const parsedLimit = limit.trim() === "" ? null : Number.parseInt(limit, 10);
  const limitInvalid = parsedLimit !== null && (!Number.isFinite(parsedLimit) || parsedLimit < 1);

  const start = async () => {
    if (active || limitInvalid) return;
    setStarting(true);
    setError(null);
    try {
      const created = await startSuiteRun({ suite_id: suiteId, arm, limit: parsedLimit });
      setRun(created);
      poll(created.run_id);
      onChanged();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setStarting(false);
    }
  };

  const cancel = async () => {
    if (!run) return;
    try {
      setRun(await cancelLiveRun(run.run_id));
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const openRun = async (runId: string) => {
    if (pollRef.current !== null) window.clearTimeout(pollRef.current);
    try {
      const next = await fetchLiveRun(runId);
      setRun(next);
      if (next.status === "queued" || next.status === "running") poll(runId);
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const selectedSuite = suites.find((s) => s.id === suiteId);
  const estimateCases = parsedLimit ?? (suiteId === "baseline_50" ? 50 : suiteId === "adversarial_dev_30" ? 30 : 90);
  const estimateMin = Math.ceil((estimateCases * SECONDS_PER_CASE) / 60);

  return (
    <section className="surface-card rounded-xl p-6" aria-labelledby="suite-run-heading">
      <SectionHeader
        id="suite-run-heading"
        eyebrow="02 · Suite run"
        title="Run a benchmark suite live"
        description="POST /api/runs queues every case on the single CPU worker. A live question asked meanwhile runs before the next suite case. Ground-truth answers are never sent to the model."
      />

      <div className="mt-5 grid gap-4 lg:grid-cols-[minmax(0,1fr)_10rem]">
        <div className="space-y-2">
          <label htmlFor="suite-select" className="label-mono text-muted">
            Suite
          </label>
          <select
            id="suite-select"
            value={suiteId}
            disabled={active}
            onChange={(e) => setSuiteId(e.target.value)}
            className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink"
          >
            {suites.map((s) => (
              <option key={s.id} value={s.id} disabled={!s.available}>
                {s.name}
                {s.available ? "" : " (not in data/)"}
              </option>
            ))}
          </select>
          {selectedSuite && <p className="text-xs text-muted">{selectedSuite.description}</p>}
        </div>
        <div className="space-y-2">
          <label htmlFor="suite-limit" className="label-mono text-muted">
            First N cases
          </label>
          <input
            id="suite-limit"
            type="number"
            min={1}
            inputMode="numeric"
            placeholder="All"
            value={limit}
            disabled={active}
            onChange={(e) => setLimit(e.target.value)}
            className={`w-full rounded-lg border bg-canvas px-3 py-2 text-sm text-ink ${limitInvalid ? "border-bad" : "border-line"}`}
          />
        </div>
        <div className="space-y-2 lg:col-span-2">
          <span className="label-mono text-muted">Fix arm</span>
          <ArmPicker value={arm} onChange={setArm} disabled={active} />
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={start}
          disabled={active || starting || limitInvalid}
          className="fx-magnet inline-flex items-center gap-2 rounded-lg bg-brand px-5 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-60"
        >
          {starting ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />}
          Start suite run
        </button>
        {active && (
          <button
            type="button"
            onClick={cancel}
            disabled={run?.stage === "cancelling"}
            className="fx-fill inline-flex items-center gap-2 rounded-lg border border-line bg-canvas px-4 py-2.5 text-sm font-semibold text-ink disabled:opacity-60"
          >
            <Square size={13} /> {run?.stage === "cancelling" ? "Stopping after current case…" : "Stop"}
          </button>
        )}
        <span className="text-xs text-muted">
          ≈ {estimateMin} min for {estimateCases} case(s) uncached
        </span>
      </div>

      {error && <InlineError message={error} />}
      {run && <SuiteRunView run={run} />}

      {recent.length > 0 && (
        <div className="mt-6 border-t border-line pt-4">
          <p className="label-mono text-muted">Recent live suite runs</p>
          <ul className="mt-2 divide-y divide-line">
            {recent.map((r) => (
              <li key={r.run_id}>
                <button
                  type="button"
                  onClick={() => void openRun(r.run_id)}
                  className="flex w-full flex-wrap items-baseline gap-x-4 gap-y-1 py-2 text-left text-sm hover:bg-hover"
                >
                  <span className="font-mono text-xs text-ink">{r.run_id}</span>
                  <span className="font-mono text-xs text-muted">arm {r.arm}</span>
                  <span className="font-mono text-xs text-muted">
                    {r.completed_cases}/{r.total_cases}
                  </span>
                  <span className={`font-mono text-xs ${r.status === "done" ? "text-good" : r.status === "error" ? "text-bad" : "text-warn"}`}>
                    {r.status}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function SuiteRunView({ run }: { run: LiveRun }) {
  const pct = run.total_cases ? Math.round((run.completed_cases / run.total_cases) * 100) : 0;
  const running = run.status === "queued" || run.status === "running";
  const elapsed = useElapsed(run.started_at, running);
  const counts = run.counts;

  return (
    <div className="mt-6 rounded-lg border border-line bg-canvas p-4" aria-live="polite">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-mono text-xs text-ink">{run.run_id}</p>
        <p className="font-mono text-xs text-muted">
          {run.status}
          {running && run.current_case_id ? ` · ${run.current_case_id} · ${run.stage ?? ""}` : ""}
          {running && run.started_at ? ` · ${elapsed.toFixed(0)} s` : ""}
        </p>
      </div>
      <div
        className="mt-3 h-2 overflow-hidden rounded-full bg-line"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={run.total_cases}
        aria-valuenow={run.completed_cases}
        aria-label="Suite progress"
      >
        <div
          className={`h-full transition-all ${run.status === "error" ? "bg-bad" : "bg-brand"}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 font-mono text-xs text-muted">
        <span>
          {run.completed_cases}/{run.total_cases} cases
        </span>
        {counts && (
          <>
            <span className="text-good">{counts.ok} ok</span>
            {counts.error > 0 && <span className="text-bad">{counts.error} errors</span>}
            <span>{counts.abstained} abstained</span>
            <span>{counts.flagged} flagged</span>
            <span>{counts.cache_hits} cached</span>
          </>
        )}
      </div>
      {run.error && <InlineError message={run.error} />}

      {run.answers && run.answers.length > 0 && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[40rem] text-left text-sm">
            <thead>
              <tr className="border-b border-line">
                <th className="label-mono py-2 pr-3 text-muted">Case</th>
                <th className="label-mono py-2 pr-3 text-muted">Language</th>
                <th className="label-mono py-2 pr-3 text-muted">Question</th>
                <th className="label-mono py-2 pr-3 text-muted">Answer</th>
                <th className="label-mono py-2 pr-3 text-muted">Verifier</th>
                <th className="label-mono py-2 text-muted">Time</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {run.answers.map((a, idx) => {
                const highlight = a.language === "Tamil" || (a.language ?? "").includes("Tanglish");
                return (
                  <tr key={`${a.case_id}-${idx}`} className={highlight ? "bg-brand-soft/40" : undefined}>
                    <td className="py-2 pr-3 font-mono text-xs text-ink">{a.case_id}</td>
                    <td className={`py-2 pr-3 text-xs ${highlight ? "font-semibold text-brand" : "text-ink-2"}`}>{a.language}</td>
                    <td dir="auto" className="max-w-[18rem] py-2 pr-3 text-ink-2">{a.question}</td>
                    <td dir="auto" className="max-w-[16rem] py-2 pr-3 text-ink">
                      {a.status === "error" ? <span className="text-bad">error</span> : a.repaired_answer}
                      {a.abstained && <span className="ml-1 font-mono text-[11px] text-muted">abstained</span>}
                    </td>
                    <td className="py-2 pr-3 font-mono text-xs text-ink-2">{a.verifier_action}</td>
                    <td className="py-2 font-mono text-xs text-muted">
                      {a.cache_hit ? "cached" : formatSeconds(a.latency_s)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
