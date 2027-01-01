import type {
  ArmId,
  BaselineDiagnosesResponse,
  CaseDiagnosisResponse,
  CasesResponse,
  CompareResponse,
  FixesResponse,
  HealthResponse,
  LiveBenchmarkResponse,
  LiveQueryJob,
  LiveQueryRequest,
  LiveRun,
  LiveServiceStatus,
  ReportListResponse,
  ReportResponse,
  RunSummaryResponse,
  RunsListResponse,
  SuitesResponse,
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

async function fetchJson<T>(
  path: string,
  signal?: AbortSignal,
  init?: { method?: string; body?: unknown },
): Promise<T> {
  const hasBody = init?.body !== undefined;
  const response = await fetch(`${API_BASE}${path}`, {
    method: init?.method ?? "GET",
    headers: hasBody
      ? { Accept: "application/json", "Content-Type": "application/json" }
      : { Accept: "application/json" },
    body: hasBody ? JSON.stringify(init?.body) : undefined,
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

export function getReportDownloadUrl(
  runId: string,
  format: "html" | "json" = "html",
): string {
  const suffix = format === "json" ? "?format=json" : "";
  return `${API_BASE}/api/report/${encodeURIComponent(runId)}/download${suffix}`;
}

export function fetchSuites(signal?: AbortSignal): Promise<SuitesResponse> {
  return fetchJson<SuitesResponse>("/api/suites", signal);
}

export function fetchRunSummary(
  runId: string = "latest",
  arm: ArmId = "A",
  signal?: AbortSignal,
): Promise<RunSummaryResponse> {
  return fetchJson<RunSummaryResponse>(
    `/api/runs/${encodeURIComponent(runId)}/summary?arm=${encodeURIComponent(arm)}`,
    signal,
  );
}

export interface FetchCasesParams {
  evaluationId?: string;
  category?: string | null;
  language?: string | null;
  arm?: ArmId;
  onlyFailures?: boolean;
}

export function fetchCases(
  params: FetchCasesParams = {},
  signal?: AbortSignal,
): Promise<CasesResponse> {
  const qs = new URLSearchParams();
  if (params.evaluationId) qs.set("evaluation_id", params.evaluationId);
  if (params.category) qs.set("category", params.category);
  if (params.language) qs.set("language", params.language);
  if (params.arm) qs.set("arm", params.arm);
  if (params.onlyFailures) qs.set("only_failures", "true");
  const query = qs.toString() ? `?${qs.toString()}` : "";
  return fetchJson<CasesResponse>(`/api/cases${query}`, signal);
}

export function fetchCaseDiagnosis(
  caseId: string,
  evaluationId?: string,
  signal?: AbortSignal,
): Promise<CaseDiagnosisResponse> {
  const query = evaluationId
    ? `?evaluation_id=${encodeURIComponent(evaluationId)}`
    : "";
  return fetchJson<CaseDiagnosisResponse>(
    `/api/cases/${encodeURIComponent(caseId)}/diagnosis${query}`,
    signal,
  );
}

export function fetchBaselineDiagnoses(
  signal?: AbortSignal,
): Promise<BaselineDiagnosesResponse> {
  return fetchJson<BaselineDiagnosesResponse>("/api/diagnoses/baseline", signal);
}

export function fetchLatestLiveBenchmark(
  signal?: AbortSignal,
): Promise<LiveBenchmarkResponse> {
  return fetchJson<LiveBenchmarkResponse>("/api/live-benchmarks/latest", signal);
}

/* ---------- Role 1: live query, query jobs and suite runs ---------- */

export function submitQueryJob(
  request: LiveQueryRequest,
  signal?: AbortSignal,
): Promise<LiveQueryJob> {
  return fetchJson<LiveQueryJob>("/api/query/jobs", signal, { method: "POST", body: request });
}

export function fetchQueryJob(jobId: string, signal?: AbortSignal): Promise<LiveQueryJob> {
  return fetchJson<LiveQueryJob>(`/api/query/jobs/${encodeURIComponent(jobId)}`, signal);
}

export function fetchLiveStatus(signal?: AbortSignal): Promise<LiveServiceStatus> {
  return fetchJson<LiveServiceStatus>("/api/query/status", signal);
}

export function fetchRuns(signal?: AbortSignal): Promise<RunsListResponse> {
  return fetchJson<RunsListResponse>("/api/runs", signal);
}

export function startSuiteRun(
  body: { suite_id: string; arm: ArmId; limit?: number | null },
  signal?: AbortSignal,
): Promise<LiveRun> {
  return fetchJson<LiveRun>("/api/runs", signal, { method: "POST", body });
}

export function fetchLiveRun(runId: string, signal?: AbortSignal): Promise<LiveRun> {
  return fetchJson<LiveRun>(`/api/runs/${encodeURIComponent(runId)}`, signal);
}

export function cancelLiveRun(runId: string, signal?: AbortSignal): Promise<LiveRun> {
  return fetchJson<LiveRun>(`/api/runs/${encodeURIComponent(runId)}/cancel`, signal, {
    method: "POST",
    body: {},
  });
}
