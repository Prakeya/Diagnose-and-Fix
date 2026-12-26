import type {
  CompareResponse,
  FixesResponse,
  HealthResponse,
  ReportListResponse,
  ReportResponse,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export class ApiClientError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function fetchJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { Accept: "application/json" },
    signal,
  });

  if (!response.ok) {
    let code = `http_${response.status}`;
    let message = `Request to ${path} failed with status ${response.status}`;
    try {
      const payload = await response.json();
      if (payload?.error?.code) code = String(payload.error.code);
      if (payload?.error?.message) message = String(payload.error.message);
    } catch {
      // keep default status message
    }
    throw new ApiClientError(response.status, code, message);
  }

  return (await response.json()) as T;
}

export function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return fetchJson<HealthResponse>("/api/health", signal);
}

export function fetchCompare(
  evaluationId?: string,
  signal?: AbortSignal,
): Promise<CompareResponse> {
  const query = evaluationId
    ? `?evaluation_id=${encodeURIComponent(evaluationId)}`
    : "";
  return fetchJson<CompareResponse>(`/api/compare${query}`, signal);
}

export function fetchFixes(signal?: AbortSignal): Promise<FixesResponse> {
  return fetchJson<FixesResponse>("/api/fixes", signal);
}

export function fetchReportList(signal?: AbortSignal): Promise<ReportListResponse> {
  return fetchJson<ReportListResponse>("/api/reports", signal);
}

export function fetchReport(
  runId: string = "latest",
  signal?: AbortSignal,
): Promise<ReportResponse> {
  return fetchJson<ReportResponse>(`/api/report/${encodeURIComponent(runId)}`, signal);
}

export function getReportDownloadUrl(runId: string): string {
  return `${API_BASE}/api/report/${encodeURIComponent(runId)}/download`;
}
