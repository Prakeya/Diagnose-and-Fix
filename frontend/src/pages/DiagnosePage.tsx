import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { SourceBadge } from "../components/SourceBadge";
import { SectionHeader } from "../components/SectionHeader";

const ROLE2_ENDPOINTS = [
  {
    id: "01",
    method: "GET",
    path: "/api/compare",
    detail:
      'Returns frozen A–D arm summaries and verifier_flag_stats with source: "evaluation_artifact" (automatically powers the Fix workbench).',
  },
  {
    id: "02",
    method: "GET",
    path: "/api/fixes",
    detail:
      "Returns implemented fix arm metadata (B, C, D), baseline A, verifier actions, and exact Arm D repair reason codes.",
  },
  {
    id: "03",
    method: "GET",
    path: "/api/runs/{id}/summary",
    detail:
      "Accuracy counts and Wilson confidence intervals across failure types and languages (Tamil & Tanglish spotlight).",
  },
  {
    id: "04",
    method: "GET",
    path: "/api/cases/{case_id}/diagnosis",
    detail:
      "Original answer vs oracle-replay answer and root-cause explanation (distractor context vs model error).",
  },
];

export function DiagnosePage() {
  return (
    <div className="page-gutter py-8">
      <div className="mx-auto max-w-7xl space-y-6">
        <section
          className="surface-card rounded-xl p-6 sm:p-7"
          aria-labelledby="diagnose-page-title"
        >
          <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
                <SourceBadge source="evaluation_artifact" />
                <span className="border-l border-line pl-4 font-mono text-muted">
                  Role 2 Integration Slot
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
                  Reserved for Role 2&apos;s Diagnose screen: failure-type × language matrix with
                  Tamil and Tanglish highlighted, plus per-case oracle replay showing whether extra
                  context confused the model or the model failed on its own.
                </p>
              </div>
            </div>

            <div className="flex flex-wrap gap-2.5">
              <Link
                to="/fix"
                className="fx-magnet inline-flex items-center gap-2 rounded-lg bg-brand px-5 py-2.5 text-sm font-semibold text-white"
              >
                Open Fix Workbench
                <ArrowRight size={15} />
              </Link>
              <Link
                to="/report"
                className="fx-fill inline-flex items-center gap-2 rounded-lg border border-line bg-canvas px-4 py-2.5 text-sm font-semibold text-ink"
              >
                Doctor&apos;s Report
              </Link>
            </div>
          </div>
        </section>

        <section className="surface-card rounded-xl p-6" aria-labelledby="role2-contract-heading">
          <SectionHeader
            id="role2-contract-heading"
            eyebrow="Contract handoff"
            title="Role 2 backend endpoints"
            description="Mount routers in backend/app/main.py and replace frontend/src/pages/DiagnosePage.tsx."
          />

          <div className="mt-5 divide-y divide-line border-t border-line">
            {ROLE2_ENDPOINTS.map((ep) => (
              <article
                key={ep.id}
                className="grid grid-cols-[2rem_minmax(0,1fr)] items-baseline gap-x-4 gap-y-1 py-3.5 md:grid-cols-[2rem_4.5rem_16rem_minmax(0,1fr)]"
              >
                <span className="label-mono text-muted">{ep.id}</span>
                <span className="label-mono font-semibold text-brand">{ep.method}</span>
                <span className="font-mono text-sm font-semibold text-ink">{ep.path}</span>
                <p className="col-start-2 text-sm text-ink-2 md:col-start-auto">{ep.detail}</p>
              </article>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
