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
