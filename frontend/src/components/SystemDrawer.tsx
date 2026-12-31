import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Database, FileJson2, Layers, RefreshCw, Server, X } from "lucide-react";
import type { HealthResponse, SuiteItem } from "../api/types";
import { RollText } from "./RollText";

interface SystemDrawerProps {
  open: boolean;
  onClose: () => void;
  health: HealthResponse | null;
  suites: SuiteItem[];
  offline: boolean;
  onRefreshHealth: () => void;
}

const ARM_LEGEND = [
  { arm: "A", color: "var(--df-arm-a)", title: "Raw Baseline", detail: "Unverified Qwen3-4B output" },
  { arm: "B", color: "var(--df-arm-b)", title: "Support Gate", detail: "Support-only verifier → abstain" },
  { arm: "C", color: "var(--df-arm-c)", title: "Context Gate", detail: "Support + scope verifier → abstain" },
  { arm: "D", color: "var(--df-arm-d)", title: "Verify + Repair", detail: "Context verifier + extractive repair" },
];

export function SystemDrawer({
  open,
  onClose,
  health,
  suites,
  offline,
  onRefreshHealth,
}: SystemDrawerProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      className="df-dialog drawer"
      aria-labelledby="system-drawer-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === dialogRef.current) onClose();
      }}
    >
      <div className="flex h-full flex-col border-l border-line bg-surface">
        <div className="flex items-center justify-between border-b border-line px-6 py-5">
          <div>
            <p className="label-mono text-muted">System</p>
            <h2 id="system-drawer-title" className="mt-0.5 text-lg font-bold text-ink">
              Pipeline &amp; API diagnostics
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close system status"
            className="fx-fill flex h-8 w-8 items-center justify-center rounded-lg border border-line text-ink-2"
          >
            <X size={15} />
          </button>
        </div>

        <div className="flex-1 space-y-7 overflow-y-auto px-6 py-6">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <span className="label-mono text-muted">Backend probe</span>
              <button
                type="button"
                onClick={onRefreshHealth}
                className="inline-flex items-center gap-1.5 font-mono text-xs font-semibold text-brand"
              >
                <RefreshCw size={12} />
                <RollText text="Recheck" />
              </button>
            </div>

            <div className="divide-y divide-line overflow-hidden rounded-lg border border-line bg-canvas">
              <div className="flex items-center justify-between px-4 py-3 text-sm">
                <span className="inline-flex items-center gap-2.5 text-ink-2">
                  <Server size={14} className="text-muted" />
                  FastAPI
                </span>
                <span
                  className={`font-mono text-xs font-semibold ${
                    health ? "text-good" : offline ? "text-warn" : "text-muted"
                  }`}
                >
                  {health ? "ONLINE" : offline ? "SAMPLE MODE" : "CHECKING"}
                </span>
              </div>

              <div className="flex items-center justify-between px-4 py-3 text-sm">
                <span className="inline-flex items-center gap-2.5 text-ink-2">
                  <FileJson2 size={14} className="text-muted" />
                  Evaluation artifacts
                </span>
                <span className="tabular font-mono text-xs font-semibold text-ink">
                  {health ? `${health.artifacts.evaluation_count} mounted` : "Contract fixture"}
                </span>
              </div>

              <div className="flex items-center justify-between px-4 py-3 text-sm">
                <span className="inline-flex items-center gap-2.5 text-ink-2">
                  <Database size={14} className="text-muted" />
                  Postgres
                </span>
                <span className="font-mono text-xs font-semibold text-ink">
                  {health ? health.database.status : "Not probed"}
                </span>
              </div>

              {health?.migrations_count !== undefined && (
                <div className="flex items-center justify-between px-4 py-3 text-sm">
                  <span className="inline-flex items-center gap-2.5 text-ink-2">
                    <Layers size={14} className="text-muted" />
                    SQL migrations
                  </span>
                  <span className="tabular font-mono text-xs font-semibold text-ink">
                    {health.migrations_count} file{health.migrations_count === 1 ? "" : "s"}
                  </span>
                </div>
              )}
            </div>
          </div>

          {suites.length > 0 && (
            <div className="space-y-3">
              <span className="label-mono text-muted">Benchmark suites (/api/suites)</span>
              <ul className="divide-y divide-line rounded-lg border border-line bg-canvas">
                {suites.map((suite) => (
                  <li key={suite.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                    <div className="min-w-0">
                      <p className="text-xs font-semibold text-ink">{suite.name}</p>
                      <p className="truncate font-mono text-[11px] text-muted">{suite.id}</p>
                    </div>
                    <span
                      className={`shrink-0 font-mono text-[11px] font-semibold ${
                        suite.available ? "text-good" : "text-muted"
                      }`}
                    >
                      {suite.available ? "READY" : "MISSING"}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="space-y-3">
            <span className="label-mono text-muted">Frozen experimental arms</span>
            <ul className="divide-y divide-line rounded-lg border border-line bg-canvas">
              {ARM_LEGEND.map((item) => (
                <li
                  key={item.arm}
                  className="flex items-start gap-3 border-l-3 px-4 py-3"
                  style={{ borderLeftColor: item.color }}
                >
                  <span className="font-mono text-xs font-bold text-ink">Arm {item.arm}</span>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-ink">{item.title}</p>
                    <p className="text-xs text-muted">{item.detail}</p>
                  </div>
                </li>
              ))}
            </ul>
          </div>

          <div className="space-y-2.5">
            <span className="label-mono text-muted">Screens</span>
            <div className="grid grid-cols-2 gap-2">
              {[
                { to: "/test", label: "Test" },
                { to: "/diagnose", label: "Diagnose" },
                { to: "/fix", label: "Fix" },
                { to: "/report", label: "Report" },
              ].map((route) => (
                <Link
                  key={route.to}
                  to={route.to}
                  onClick={onClose}
                  className="fx-fill flex items-center justify-between rounded-lg border border-line bg-canvas px-3.5 py-2.5 text-sm font-medium text-ink"
                >
                  <span>{route.label}</span>
                  <ArrowRight size={14} />
                </Link>
              ))}
            </div>
          </div>
        </div>

        <div className="border-t border-line px-6 py-4 font-mono text-[11px] text-muted">
          BAAI/bge-m3 · FAISS · Qwen3-4B (CPU-only)
        </div>
      </div>
    </dialog>
  );
}
