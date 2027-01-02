/**
 * API contract types matching docs/api_contract.md and Role 4 backend endpoints.
 */

export type ArmId = "A" | "B" | "C" | "D";

export type DataSourceType = "live" | "evaluation_artifact";

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
  };
}

export interface BreakdownBucket {
  total: number;
  correct: number;
  accuracy: number;
}

export interface ArmSummary {
  arm: ArmId;
  total: number;
  correct: number;
  accuracy: number | null;
  entity_scoped_correct?: number;
  entity_scoped_accuracy?: number | null;
  correct_with_language?: number;
  correct_with_language_accuracy?: number | null;
  language_mismatches_on_answerable?: number;
  false_abstentions_on_answerable: number;
  unsafe_answers_on_abstain_expected: number;
  by_category: Record<string, BreakdownBucket>;
  by_language: Record<string, BreakdownBucket>;
}

export interface VerifierFlagStats {
  support_only_flagged: number;
  context_aware_flagged: number;
  support_only_false_flags_on_gold_correct: number;
  context_aware_false_flags_on_gold_correct: number;
  context_aware_action_counts?: Record<string, number>;
  context_aware_flag_language_on_gold_correct?: number;
  context_aware_non_language_flags_on_gold_correct?: number;
  raw_language_mismatches_on_answerable?: number;
  arm_d_language_mismatches_on_answerable?: number;
}

/** GET /api/compare */
export interface CompareResponse {
  source: "evaluation_artifact";
  evaluation_id: string;
  created_at: string;
  cases_path: string;
  cases_sha256: string;
  answers_path: string;
  answers_sha256: string;
  summaries: Record<ArmId, ArmSummary>;
  verifier_flag_stats: VerifierFlagStats;
}

/** GET /api/fixes */
export interface FixStrategy {
  id: "B" | "C" | "D";
  arm: "B" | "C" | "D";
  name: string;
  description: string;
  status: "implemented";
  verifier_type: "support_only" | "context_aware" | null;
  uses_verifier: boolean;
  uses_extractive_repair: boolean;
  when_flagged: "replace_with_abstention" | "extractive_repair" | null;
  abstain_phrase: string | null;
  verifier_actions: string[];
  repair_reasons: string[];
}

export interface BaselineArmMeta {
  arm: "A";
  name: string;
  description: string;
  status: "implemented";
}

export interface CustomFixesMeta {
  supported: boolean;
  request_parameter: string;
  accepted_values: Array<null | string[]>;
  error_message: string;
}

export interface FixesResponse {
  fixes: FixStrategy[];
  baseline: BaselineArmMeta;
  valid_arms: ArmId[];
  custom_fixes: CustomFixesMeta;
}

/** POST /api/query (Role 1 contract — shared so Test screen and App Shell use one type) */
export interface LiveQueryRequest {
  question: string;
  language?: string | null;
  arm?: ArmId;
  fixes?: null | [];
}

export interface RetrievedDocument {
  doc_id: string;
  text: string;
}

export interface LiveQueryResponse {
  status: "ok" | "error";
  source: "live";
  question: string;
  language: string | null;
  arm: ArmId;
  answer: string;
  repaired_answer: string;
  abstained: boolean;
  verifier_action: "not_checked" | "pass" | "flag" | "error";
  verifier_reason: string;
  retrieved_doc_ids: string[];
  retrieved_documents: RetrievedDocument[];
  citations: string[];
  latency_s: number;
  repair_changed: boolean;
  repair_reason: string;
  verifier_details: Record<string, unknown> | null;
  /** Additive Role 1 fields (service layer, not run_pipeline). */
  cache_hit?: boolean;
  run_id?: string;
  config_hash?: string;
  resolved_language?: string | null;
}

/** Progress stages emitted by run_pipeline's on_stage callback, plus service states. */
export type LiveStage =
  | "queued"
  | "loading_pipeline"
  | "retrieving_generating"
  | "verifying"
  | "repairing"
  | "complete"
  | "error"
  | "cancelling"
  | "cancelled"
  | "done";

/** POST /api/query/jobs · GET /api/query/jobs/{job_id} */
export interface LiveQueryJob {
  job_id: string;
  run_id: string;
  status: "queued" | "running" | "done" | "error";
  stage: LiveStage;
  question: string;
  language: string | null;
  arm: ArmId;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  result: LiveQueryResponse | null;
  error: { code: string; message: string; http_status?: string } | null;
  queue_position: number;
}

/** GET /api/query/status */
export interface LiveServiceStatus {
  pipeline_loaded: boolean;
  pipeline_loading: boolean;
  load_error: string | null;
  pipeline_info: Record<string, unknown> | null;
  semantic_mode: string;
  config_hash: string;
  worker_busy: boolean;
  queued_queries: number;
  active_suite_runs: number;
  cache_entries: number;
  persistence_enabled: boolean;
  live_ready?: boolean;
  missing_packages?: string[];
  missing_models?: string[];
  setup_hint?: string | null;
}

export interface LiveRunAnswer {
  case_id: string | null;
  question: string | null;
  language: string | null;
  status: "ok" | "error" | null;
  answer: string | null;
  repaired_answer: string | null;
  abstained: boolean;
  verifier_action: string | null;
  repair_reason: string | null;
  citations: string[];
  latency_s: number | null;
  cache_hit: boolean;
}

/** POST /api/runs · GET /api/runs/{run_id} (live runs) */
export interface LiveRun {
  run_id: string;
  kind: "query" | "suite";
  suite_id: string | null;
  arm: ArmId;
  status: "queued" | "running" | "done" | "error" | "cancelled";
  stage: LiveStage | null;
  current_case_id?: string | null;
  total_cases: number;
  completed_cases: number;
  progress?: number;
  counts?: {
    ok: number;
    error: number;
    abstained: number;
    flagged: number;
    cache_hits: number;
  };
  config_hash: string;
  error: string | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  source: "live";
  answers?: LiveRunAnswer[];
}

/** GET /api/runs — `runs` per docs/api_contract.md §5, plus additive `live_runs`. */
export interface ArtifactRun {
  run_id: string;
  created_at: string;
  finished_at: string;
  num_cases: number;
  wall_seconds: number;
  cases_path: string;
  [key: string]: unknown;
}

export interface RunsListResponse {
  runs: ArtifactRun[];
  live_runs: LiveRun[];
}

/** GET /api/health */
export interface HealthResponse {
  status: string;
  service: string;
  timestamp: string;
  artifacts: {
    part_b_dir_exists: boolean;
    evaluation_count: number;
  };
  migrations_count?: number;
  database: {
    status: string;
    detail?: string;
  };
}

/** GET /api/reports & GET /api/report/{run_id} */
export interface ReportListItem {
  evaluation_id: string;
  source: "evaluation_artifact";
  created_at: string;
  total_cases: number;
  baseline_accuracy: number | null;
  best_arm_d_accuracy: number | null;
}

export interface ReportListResponse {
  source: "evaluation_artifact";
  reports: ReportListItem[];
}

export interface ReportArmRow {
  arm: ArmId;
  name: string;
  short_name: string;
  plain_description: string;
  total: number;
  correct: number;
  accuracy: number | null;
  accuracy_pct: number | null;
  wilson_95?: WilsonInterval | null;
  correct_with_language?: number;
  correct_with_language_accuracy?: number | null;
  language_mismatches_on_answerable?: number;
  delta_vs_a_pp: number | null;
  false_abstentions_on_answerable: number;
  unsafe_answers_on_abstain_expected: number;
}

export interface ReportCategoryHighlight {
  category: string;
  label: string;
  total: number;
  baseline_correct: number;
  baseline_accuracy: number | null;
  arm_d_correct: number;
  arm_d_accuracy: number | null;
  delta_pp: number | null;
}

export interface ReportLanguageHighlight {
  language: string;
  highlighted: boolean;
  total: number;
  baseline_correct: number;
  baseline_accuracy: number | null;
  arm_d_correct: number;
  arm_d_accuracy: number | null;
  delta_pp: number | null;
}

export interface ReportResponse {
  report_version: string;
  generated_at: string;
  source: "evaluation_artifact";
  run_id: string;
  evaluation_id: string;
  created_at: string | null;
  cases_path: string | null;
  cases_sha256: string | null;
  answers_path: string | null;
  answers_sha256: string | null;
  total_cases: number;
  recommended_arm: ArmId;
  executive_summary: {
    headline: string;
    plain_findings: string[];
  };
  arm_comparison: ReportArmRow[];
  category_highlights: ReportCategoryHighlight[];
  language_highlights: ReportLanguageHighlight[];
  verifier_flag_stats: VerifierFlagStats;
  honest_limitations: string[];
  summaries: Record<ArmId, ArmSummary>;
}

/** Role 2 Diagnose endpoints */
export interface WilsonInterval {
  low: number;
  high: number;
}

export interface SuiteItem {
  id: string;
  name: string;
  description: string;
  available: boolean;
}

export interface SuitesResponse {
  source: "evaluation_artifact";
  suites: SuiteItem[];
}

export interface SummaryBreakdownBucket extends BreakdownBucket {
  wilson_95: WilsonInterval | null;
  highlighted?: boolean;
}

export interface MatrixCell {
  total: number;
  correct: number;
  accuracy: number | null;
  wilson_95: WilsonInterval | null;
  case_ids: string[];
}

/** GET /api/runs/{run_id}/summary?arm=A|B|C|D */
export interface RunSummaryResponse {
  source: "evaluation_artifact";
  evaluation_id: string;
  arm: ArmId;
  total: number;
  correct: number;
  accuracy: number | null;
  wilson_95: WilsonInterval | null;
  false_abstentions_on_answerable: number;
  unsafe_answers_on_abstain_expected: number;
  by_category: Record<string, SummaryBreakdownBucket>;
  by_language: Record<string, SummaryBreakdownBucket>;
  records_available: boolean;
  matrix: Record<string, Record<string, MatrixCell>> | null;
}

/** GET /api/cases */
export interface CaseRecordItem {
  case_id: string;
  category: string;
  language: string;
  highlighted_language: boolean;
  question: string | null;
  base_answer: string | null;
  arm: ArmId;
  effective_answer: string | null;
  abstain: boolean | null;
  correct: boolean | null;
  support_action: string | null;
  context_action: string | null;
  repair_reason: string | null;
  has_oracle: boolean;
  diagnosis_label: string | null;
}

export interface CasesResponse {
  source: "evaluation_artifact";
  evaluation_id: string;
  arm: ArmId;
  filters: {
    category: string | null;
    language: string | null;
    only_failures: boolean;
  };
  total: number;
  cases: CaseRecordItem[];
}

export interface VerifierCheckDetail {
  action?: string;
  flagged?: boolean;
  support?: { status?: string; detail?: string; evidence?: unknown[] };
  scope?: { status?: string; detail?: string; evidence?: unknown[] };
  [key: string]: unknown;
}

export interface RepairDetail {
  answer?: string;
  changed?: boolean;
  abstain?: boolean;
  reason?: string;
}

export interface CaseArmOutcome {
  answer?: string;
  abstain?: boolean;
  correct?: boolean;
}

/** GET /api/cases/{case_id}/diagnosis */
export interface CaseDiagnosisResponse {
  source: "evaluation_artifact";
  evaluation_id: string;
  case_id: string;
  language: string | null;
  category: string | null;
  question?: string | null;
  original_answer: string | null;
  oracle_answer: string | null;
  diagnosis_label: string;
  explanation: string;
  support_only: VerifierCheckDetail | null;
  context_aware: VerifierCheckDetail | null;
  repair: RepairDetail | null;
  arms: Partial<Record<ArmId, CaseArmOutcome>> | null;
}

/** GET /api/diagnoses/baseline */
export interface BaselineOracleRecord {
  qid: string;
  question: string | null;
  gold_answer: string | null;
  original_answer: string | null;
  oracle_answer: string | null;
  relevant_doc_ids: string[];
  original_context_doc_ids: string[];
  oracle_context_doc_ids: string[];
  diagnosis_label: string;
  explanation: string;
  oracle_corrected: boolean;
  gold_in_original_context: boolean;
  original_support: string | null;
  oracle_support: string | null;
  oracle_action: string | null;
}

export interface BaselineDiagnosesResponse {
  source: "evaluation_artifact";
  diagnosis_id: string;
  created_at: string | null;
  verifier_version: string | null;
  total: number;
  failure_qids: string[];
  records: BaselineOracleRecord[];
}

/** GET /api/live-benchmarks/latest */
export interface LiveBenchmarkArm {
  completed_ok: number | null;
  correct: number | null;
  accuracy: number | null;
  correct_with_language_accuracy: number | null;
  abstention_rate: number | null;
  false_abstention_rate_on_answerable: number | null;
  unsafe_answer_rate_on_abstain_expected: number | null;
  repair_success_rate: number | null;
  repair_attempts: number | null;
  repair_successes: number | null;
  latency_mean_s: number | null;
  semantic_escalated_executions: number;
  semantic_model_calls: number;
  semantic_cache_hits: number;
  legacy_accuracy: number | null;
  legacy_repair_success_rate: number | null;
}

export interface LiveBenchmarkResponse {
  source: "evaluation_artifact";
  run_id: string;
  created_at: string | null;
  expected_executions: number | null;
  completed_ok: number | null;
  failed_executions: number | null;
  arms: Partial<Record<ArmId, LiveBenchmarkArm>>;
}
