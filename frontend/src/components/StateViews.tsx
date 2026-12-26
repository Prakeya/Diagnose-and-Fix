import { AlertTriangle, Inbox, Loader2, RefreshCw } from "lucide-react";

export function LoadingState({ message = "Loading data..." }: { message?: string }) {
  return (
    <div className="state-box" role="status" aria-live="polite">
      <Loader2 size={24} className="spin" />
      <p className="state-title">{message}</p>
    </div>
  );
}

export function ErrorState({
  title = "Unable to load data",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="state-box" role="alert">
      <AlertTriangle size={24} color="#b91c1c" />
      <p className="state-title">{title}</p>
      <p className="state-message">{message}</p>
      {onRetry && (
        <button type="button" className="btn" onClick={onRetry}>
          <RefreshCw size={14} />
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  title,
  message,
}: {
  title: string;
  message: string;
}) {
  return (
    <div className="state-box">
      <Inbox size={24} color="#64748b" />
      <p className="state-title">{title}</p>
      <p className="state-message">{message}</p>
    </div>
  );
}
