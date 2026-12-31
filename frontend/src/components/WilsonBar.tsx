import type { WilsonInterval } from "../api/types";

interface WilsonBarProps {
  accuracy: number | null;
  interval: WilsonInterval | null;
  color: string;
  label: string;
}

/**
 * Horizontal accuracy bar with a Wilson 95% confidence-interval whisker bracket.
 *
 * Why draw the whisker? Small language slices like Tamil (12 cases) or Tanglish
 * (13 cases) have wide uncertainty; showing only a single bar hides how noisy
 * the estimate really is.
 */
export function WilsonBar({ accuracy, interval, color, label }: WilsonBarProps) {
  const pct = accuracy === null ? 0 : Math.max(0, Math.min(100, accuracy * 100));
  const lowPct = interval ? Math.max(0, Math.min(100, interval.low * 100)) : pct;
  const highPct = interval ? Math.max(0, Math.min(100, interval.high * 100)) : pct;
  const widthPct = Math.max(0, highPct - lowPct);

  return (
    <div
      className="relative h-5 w-full"
      role="img"
      aria-label={
        interval
          ? `${label}: ${pct.toFixed(1)}% (95% Wilson CI ${lowPct.toFixed(1)}% to ${highPct.toFixed(1)}%)`
          : `${label}: ${pct.toFixed(1)}%`
      }
    >
      {/* Background track */}
      <div className="absolute top-1/2 left-0 right-0 h-[5px] -translate-y-1/2 rounded-full bg-subtle" />

      {/* Point estimate fill */}
      <div
        className="absolute top-1/2 left-0 h-[5px] -translate-y-1/2 rounded-full transition-[width] duration-500 ease-out"
        style={{ width: `${pct}%`, backgroundColor: color, opacity: 0.42 }}
      />

      {/* Wilson 95% CI whisker */}
      {interval && (
        <div
          className="absolute top-1/2 -translate-y-1/2"
          style={{ left: `${lowPct}%`, width: `${widthPct}%` }}
          title={`95% Wilson CI: ${lowPct.toFixed(1)}% – ${highPct.toFixed(1)}%`}
        >
          <div className="h-[2px] w-full bg-ink/80" />
          <div className="absolute top-1/2 left-0 h-2.5 w-[2px] -translate-y-1/2 bg-ink" />
          <div className="absolute top-1/2 right-0 h-2.5 w-[2px] -translate-y-1/2 bg-ink" />
        </div>
      )}

      {/* Point marker */}
      <div
        className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-surface shadow-xs"
        style={{ left: `${pct}%`, backgroundColor: color }}
      />
    </div>
  );
}
