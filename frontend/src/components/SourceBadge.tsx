import type { DataSourceType } from "../api/types";

interface SourceBadgeProps {
  source: DataSourceType;
  /** True only when rendering docs/api_contract.md fallback data without a live backend artifact */
  isContractSample?: boolean;
}

/**
 * Reusable Live vs Precomputed provenance badge driven by the API `source` field
 * ("live" -> Live, "evaluation_artifact" -> Precomputed).
 */
export function SourceBadge({ source, isContractSample = false }: SourceBadgeProps) {
  const isLive = source === "live";
  const label = isLive
    ? "Live · Model Run"
    : isContractSample
      ? "Precomputed · Contract Sample"
      : "Precomputed · Stored Artifact";

  return (
    <span
      className={`source-badge ${isLive ? "live" : "precomputed"}`}
      title={`API source field: "${source}"`}
    >
      <span className="badge-dot" aria-hidden="true" />
      {label}
    </span>
  );
}
