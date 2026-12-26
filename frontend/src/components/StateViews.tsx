import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";
import { RollText } from "./RollText";

export function LoadingState({ message = "Loading evaluation data…" }: { message?: string }) {
  return (
    <section className="page-gutter py-10" role="status" aria-live="polite">
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="space-y-3">
          <div className="skeleton h-4 w-44 rounded-md" />
          <div className="skeleton h-10 w-full max-w-xl rounded-xl" />
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[0, 1, 2, 3].map((idx) => (
            <div key={idx} className="skeleton h-36 rounded-2xl" />
          ))}
        </div>
        <p className="label-mono text-muted">{message}</p>
      </div>
    </section>
  );
}

export function ErrorState({
  title = "Unable to load evaluation data",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <section className="page-gutter py-12" role="alert">
      <div className="mx-auto max-w-7xl rounded-2xl border border-bad-border bg-bad-soft p-6">
        <div className="flex items-start gap-4">
          <AlertTriangle size={20} className="mt-0.5 shrink-0 text-bad" />
          <div className="space-y-2">
            <h2 className="text-lg font-bold text-ink">{title}</h2>
            <p className="max-w-xl text-sm text-ink-2">{message}</p>
            {onRetry && (
              <div className="pt-1">
                <button
                  type="button"
                  onClick={onRetry}
                  className="fx-fill inline-flex items-center gap-2 rounded-full border border-line bg-surface px-4 py-2 text-sm font-semibold text-ink"
                >
                  <RefreshCw size={14} />
                  <RollText text="Try again" />
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

export function EmptyState({ title, message }: { title: string; message: string }) {
  return (
    <section className="page-gutter py-12">
      <div className="surface-card mx-auto max-w-7xl rounded-2xl p-8 text-center">
        <Inbox size={22} className="mx-auto text-muted" />
        <h2 className="mt-3 text-lg font-bold text-ink">{title}</h2>
        <p className="mx-auto mt-1.5 max-w-md text-sm text-muted">{message}</p>
      </div>
    </section>
  );
}
