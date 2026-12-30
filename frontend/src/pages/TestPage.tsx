import { Link } from "react-router-dom";
import { ArrowRight, Cpu } from "lucide-react";
import { SourceBadge } from "../components/SourceBadge";
import { SectionHeader } from "../components/SectionHeader";

const ROLE1_ENDPOINTS = [
  {
    id: "01",
    method: "POST",
    path: "/api/query",
    detail:
      'Runs run_pipeline(question, language, arm) on the local CPU worker and returns source: "live", raw answer, effective repaired_answer, citations, and verifier_details.',
  },
  {
    id: "02",
    method: "GET",
    path: "/api/runs",
    detail: "Lists stored offline baseline run artifacts under artifacts/part_b/<run_id>/.",
  },
  {
    id: "03",
    method: "POST / GET",
    path: "/api/runs · /api/runs/{id}",
    detail:
      "Queues a benchmark suite run on the single CPU worker and polls live progress (queued → retrieving → generating → checking → done).",
  },
];

export function TestPage() {
  return (
    <div className="page-gutter py-8">
      <div className="mx-auto max-w-7xl space-y-6">
        <section className="surface-card rounded-xl p-6 sm:p-7" aria-labelledby="test-page-title">
          <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
                <SourceBadge source="live" />
                <span className="border-l border-line pl-4 font-mono text-muted">
                  Role 1 Integration Slot
                </span>
              </div>
              <div>
                <h1
                  id="test-page-title"
                  className="text-2xl font-bold tracking-tight text-ink sm:text-3xl"
                >
                  Live Test &amp; Suite Runner
                </h1>
                <p className="mt-1.5 max-w-2xl text-sm text-ink-2">
                  Reserved for Role 1&apos;s Test screen: pick a benchmark suite or enter a live
                  multilingual question (including Tamil &amp; Tanglish) and inspect retrieved
                  documents, citations, and live verification output.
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

          <div className="mt-5 flex items-start gap-3 border-l-2 border-l-brand bg-brand-soft px-4 py-3 text-sm text-ink-2">
            <Cpu size={16} className="mt-0.5 shrink-0 text-brand" />
            <p className="leading-relaxed">
              <strong className="text-ink">CPU-only live execution rule:</strong> Local Qwen3-4B
              runs one generation at a time (~28s/query). Pass fix selection via{" "}
              <code className="font-mono font-semibold text-brand">arm</code> (
              <code className="font-mono">&quot;A&quot;|&quot;B&quot;|&quot;C&quot;|&quot;D&quot;</code>
              ), keep <code className="font-mono font-semibold text-brand">fixes: null</code>, and
              display <code className="font-mono font-semibold text-brand">repaired_answer</code>{" "}
              as the effective answer alongside raw <code className="font-mono">answer</code>.
            </p>
          </div>
        </section>

        <section className="surface-card rounded-xl p-6" aria-labelledby="role1-contract-heading">
          <SectionHeader
            id="role1-contract-heading"
            eyebrow="Contract handoff"
            title="Role 1 backend endpoints"
            description="Mount routers in backend/app/main.py and replace frontend/src/pages/TestPage.tsx."
          />

          <div className="mt-5 divide-y divide-line border-t border-line">
            {ROLE1_ENDPOINTS.map((ep) => (
              <article
                key={ep.id}
                className="grid grid-cols-[2rem_minmax(0,1fr)] items-baseline gap-x-4 gap-y-1 py-3.5 md:grid-cols-[2rem_6rem_14rem_minmax(0,1fr)]"
              >
                <span className="label-mono text-muted">{ep.id}</span>
                <span className="label-mono font-semibold text-good">{ep.method}</span>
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
