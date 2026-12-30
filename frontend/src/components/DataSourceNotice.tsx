import { RefreshCw } from "lucide-react";
import { RollText } from "./RollText";

interface DataSourceNoticeProps {
  message: string;
  onRetry?: () => void;
  isRefreshing?: boolean;
}

/**
 * Left-accented honest notice bar shown when fallback contract fixtures are displayed.
 */
export function DataSourceNotice({
  message,
  onRetry,
  isRefreshing = false,
}: DataSourceNoticeProps) {
  return (
    <div
      role="status"
      className="no-print flex flex-wrap items-center justify-between gap-x-5 gap-y-2 border-l-2 border-l-warn bg-warn-soft px-4 py-2.5 text-sm text-ink"
    >
      <span className="text-ink-2">{message}</span>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          disabled={isRefreshing}
          className="inline-flex shrink-0 items-center gap-1.5 font-mono text-xs font-semibold text-warn disabled:opacity-60"
        >
          <RefreshCw size={13} className={isRefreshing ? "animate-spin" : ""} />
          <RollText text={isRefreshing ? "Checking…" : "Retry API"} />
        </button>
      )}
    </div>
  );
}
