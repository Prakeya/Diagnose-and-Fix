import type { DataSourceType } from "../api/types";

interface SourceBadgeProps {
  source: DataSourceType;
  isContractSample?: boolean;
}

/**
 * Architectural provenance stamp driven by the API `source` field.
 * Uses a crisp left accent rule and monospace text — no pill bubbles or blinking dots.
 */
export function SourceBadge({ source, isContractSample = false }: SourceBadgeProps) {
  const isLive = source === "live";
  const label = isLive
    ? "LIVE RUN"
    : isContractSample
      ? "PRECOMPUTED · SAMPLE"
      : "PRECOMPUTED";

  return (
    <span
      title={`API source field: "${source}"`}
      className={
        isLive
          ? "inline-flex items-center border-l-2 border-l-good bg-good-soft px-2.5 py-0.5 font-mono text-[11px] font-semibold tracking-wider text-good"
          : "inline-flex items-center border-l-2 border-l-warn bg-warn-soft px-2.5 py-0.5 font-mono text-[11px] font-semibold tracking-wider text-warn"
      }
    >
      {label}
    </span>
  );
}
