import { AlertCircle, CheckCircle2, Info, ShieldAlert, Wrench } from "lucide-react";
import type { ArmId, CaseDiagnosisResponse } from "../api/types";
import { ARMS_ORDER, CATEGORY_LABELS } from "../utils/reportBuilder";

interface CaseDiagnosisPanelProps {
  diagnosis: CaseDiagnosisResponse;
  isContractExample?: boolean;
  loading?: boolean;
}

const DIAGNOSIS_META: Record<
  string,
  { label: string; tone: "good" | "warn" | "bad" | "neutral"; summary: string }
> = {
  distractor_context: {
    label: "Distractor context",
    tone: "warn",
    summary:
      "The error disappeared when only the gold documents were provided — extra retrieved documents confused the model.",
  },
  model_error: {
    label: "Model error",
    tone: "bad",
    summary:
      "The error stayed even when only the gold documents were provided — the model itself got the answer wrong.",
  },
  oracle_not_run: {
    label: "Oracle replay not run",
    tone: "neutral",
    summary:
      "Oracle replay requires labeled gold documents and a generated diagnosis artifact. Verifier checks below are still shown.",
  },
};

function toneClasses(tone: "good" | "warn" | "bad" | "neutral"): string {
  switch (tone) {
    case "good":
      return "border-good-border bg-good-soft text-good";
    case "warn":
      return "border-warn-border bg-warn-soft text-warn";
    case "bad":
      return "border-bad-border bg-bad-soft text-bad";
    default:
      return "border-line bg-subtle text-ink-2";
  }
}

function actionTone(action?: string): "good" | "warn" | "bad" | "neutral" {
  if (action === "accept") return "good";
  if (action === "review") return "warn";
  if (action === "flag_support" || action === "flag_scope") return "bad";
  return "neutral";
}

function formatEvidenceList(evidence: unknown): string | null {
  if (!Array.isArray(evidence) || evidence.length === 0) return null;
  return evidence
    .map((entry) => {
      if (typeof entry === "string") return entry;
      if (entry && typeof entry === "object") {
        const obj = entry as Record<string, unknown>;
        const parts = [
          obj.reason ? String(obj.reason) : null,
          obj.claim !== undefined && obj.source !== undefined
            ? `claim=${String(obj.claim)} vs source=${String(obj.source)}`
            : null,
          obj.source_doc ? String(obj.source_doc) : null,
        ].filter(Boolean);
        return parts.length > 0 ? parts.join(" · ") : JSON.stringify(obj);
      }
      return String(entry);
    })
    .join("; ");
}

/**
 * Displays per-case root-cause details: raw vs oracle answer, verifier outputs
 * (support-only vs context-aware), repair reason, and effective answers per arm.
 */
export function CaseDiagnosisPanel({
  diagnosis,
  isContractExample = false,
  loading = false,
}: CaseDiagnosisPanelProps) {
  if (loading) {
    return (
      <div className="space-y-4 rounded-xl border border-line bg-canvas p-5" role="status">
        <div className="skeleton h-5 w-40 rounded-md" />
        <div className="skeleton h-16 w-full rounded-lg" />
        <div className="skeleton h-28 w-full rounded-lg" />
      </div>
    );
  }

  const meta = DIAGNOSIS_META[diagnosis.diagnosis_label] ?? {
    label: diagnosis.diagnosis_label.replace(/_/g, " "),
    tone: "neutral" as const,
    summary: diagnosis.explanation,
  };

  const catLabel =
    (diagnosis.category && CATEGORY_LABELS[diagnosis.category]) || diagnosis.category || "Unknown";

  const supportAction = diagnosis.support_only?.action;
  const contextAction = diagnosis.context_aware?.action;
  const supportEvidence = formatEvidenceList(diagnosis.context_aware?.support?.evidence);
  const scopeEvidence = formatEvidenceList(diagnosis.context_aware?.scope?.evidence);

  return (
    <div className="space-y-5 rounded-xl border border-line bg-canvas p-5">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs font-bold text-ink">{diagnosis.case_id}</span>
            {isContractExample && (
              <span className="border-l-2 border-l-warn bg-warn-soft px-2 py-0.5 font-mono text-[10px] font-semibold tracking-wider text-warn">
                CONTRACT EXAMPLE
              </span>
            )}
            <span className="rounded-md bg-subtle px-2 py-0.5 font-mono text-[11px] text-ink-2">
              {catLabel}
            </span>
            {diagnosis.language && (
              <span className="rounded-md bg-subtle px-2 py-0.5 font-mono text-[11px] text-ink-2">
                {diagnosis.language}
              </span>
            )}
          </div>
          {diagnosis.question && (
            <p className="pt-1 text-sm font-semibold text-ink">{diagnosis.question}</p>
          )}
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 font-mono text-[11px] font-semibold ${toneClasses(meta.tone)}`}
        >
          {meta.tone === "bad" ? (
            <AlertCircle size={13} />
          ) : meta.tone === "warn" ? (
            <ShieldAlert size={13} />
          ) : (
            <Info size={13} />
          )}
          {meta.label}
        </span>
      </div>

      {/* Original vs Oracle comparison */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="rounded-lg border border-line bg-surface p-3.5">
          <p className="label-mono text-muted">Original raw answer (Arm A)</p>
          <p className="mt-1.5 text-sm font-medium text-ink">
            {diagnosis.original_answer ?? <span className="text-muted">Not recorded</span>}
          </p>
        </div>

        <div className="rounded-lg border border-line bg-surface p-3.5">
          <p className="label-mono text-muted">Oracle replay answer (gold docs only)</p>
          {diagnosis.oracle_answer ? (
            <p className="mt-1.5 text-sm font-medium text-ink">{diagnosis.oracle_answer}</p>
          ) : (
            <p className="mt-1.5 text-sm text-muted">
              Not available yet — oracle replay has not run for this case.
            </p>
          )}
        </div>
      </div>

      <p className="text-xs leading-relaxed text-ink-2">
        <span className="font-semibold text-ink">Why: </span>
        {diagnosis.explanation || meta.summary}
      </p>

      {/* Verifier & Repair diagnostics */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div className="space-y-2 rounded-lg border border-line bg-surface p-3.5">
          <div className="flex items-center justify-between gap-2">
            <span className="label-mono text-muted">Support-only verifier (Arm B)</span>
            <span
              className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold ${toneClasses(actionTone(supportAction))}`}
            >
              {supportAction ?? "n/a"}
            </span>
          </div>
          <p className="text-xs text-ink-2">
            {diagnosis.support_only?.support?.detail ?? "No support verifier detail recorded."}
          </p>
        </div>

        <div className="space-y-2 rounded-lg border border-line bg-surface p-3.5">
          <div className="flex items-center justify-between gap-2">
            <span className="label-mono text-muted">Context-aware verifier (Arms C &amp; D)</span>
            <span
              className={`rounded border px-2 py-0.5 font-mono text-[10px] font-semibold ${toneClasses(actionTone(contextAction))}`}
            >
              {contextAction ?? "n/a"}
            </span>
          </div>
          <p className="text-xs text-ink-2">
            {diagnosis.context_aware?.scope?.detail ?? "No scope check detail recorded."}
          </p>
          {supportEvidence && (
            <p className="rounded bg-subtle px-2 py-1 font-mono text-[11px] text-ink-2">
              {supportEvidence}
            </p>
          )}
          {scopeEvidence && (
            <p className="rounded bg-subtle px-2 py-1 font-mono text-[11px] text-muted">
              scope: {scopeEvidence}
            </p>
          )}
        </div>
      </div>

      {/* Arm D repair note */}
      {diagnosis.repair && (
        <div className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-good-border bg-good-soft p-3.5">
          <div className="flex items-start gap-2.5">
            <Wrench size={15} className="mt-0.5 shrink-0 text-good" />
            <div>
              <p className="label-mono text-good">Arm D extractive repair</p>
              <p className="mt-1 text-sm font-medium text-ink">
                {diagnosis.repair.answer ?? "—"}
              </p>
            </div>
          </div>
          <span className="rounded bg-surface px-2 py-0.5 font-mono text-[11px] font-semibold text-good">
            {diagnosis.repair.reason ?? "unknown"}
          </span>
        </div>
      )}

      {/* Per-arm outcomes */}
      {diagnosis.arms && (
        <div className="space-y-2">
          <p className="label-mono text-muted">Effective answer across arms</p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {ARMS_ORDER.map((arm: ArmId) => {
              const outcome = diagnosis.arms?.[arm];
              if (!outcome) return null;
              const isCorrect = outcome.correct === true;
              const isWrong = outcome.correct === false;
              return (
                <div
                  key={arm}
                  className="flex items-start justify-between gap-2 rounded-lg border border-line bg-surface px-3 py-2"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-bold text-ink">Arm {arm}</span>
                      {outcome.abstain && (
                        <span className="rounded bg-warn-soft px-1.5 py-0.5 font-mono text-[10px] text-warn">
                          abstained
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 truncate text-xs text-ink-2" title={outcome.answer ?? ""}>
                      {outcome.answer ?? "—"}
                    </p>
                  </div>
                  {isCorrect ? (
                    <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-good" />
                  ) : isWrong ? (
                    <AlertCircle size={15} className="mt-0.5 shrink-0 text-bad" />
                  ) : null}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
