import { CONTRACT_COMPARE_FIXTURE } from "./contractFixtures";
import type {
  ArmId,
  CaseDiagnosisResponse,
  RunSummaryResponse,
  SuiteItem,
  SummaryBreakdownBucket,
  WilsonInterval,
} from "./types";
import { HIGHLIGHT_LANGUAGES } from "../utils/reportBuilder";

/**
 * Mirrors backend/app/services/stats.py wilson_interval() (default 95% CI).
 * Used ONLY when /api/runs/{id}/summary is unavailable and we fall back to the
 * verbatim docs/api_contract.md fixture (eval_heldout_full_90).
 */
export function computeWilson95(correct: number, total: number): WilsonInterval | null {
  if (total <= 0) return null;
  const z = 1.959963984540054;
  const z2 = z * z;
  const pHat = correct / total;
  const denom = 1 + z2 / total;
  const center = (pHat + z2 / (2 * total)) / denom;
  const halfWidth = (z * Math.sqrt((pHat * (1 - pHat) + z2 / (4 * total)) / total)) / denom;
  return {
    low: Math.max(0, center - halfWidth),
    high: Math.min(1, center + halfWidth),
  };
}

export const CONTRACT_SUITES_FIXTURE: SuiteItem[] = [
  {
    id: "baseline_50",
    name: "Baseline 50",
    description: "50-query multilingual baseline suite",
    available: false,
  },
  {
    id: "adversarial_dev_30",
    name: "Adversarial Dev 30",
    description: "30-case development adversarial split",
    available: false,
  },
  {
    id: "adversarial_heldout_90",
    name: "Adversarial Held-out 90",
    description: "90-case frozen held-out adversarial split",
    available: false,
  },
];

/**
 * Builds an arm summary from CONTRACT_COMPARE_FIXTURE with real Wilson 95% intervals.
 * Intentionally sets `records_available: false` and `matrix: null` because the
 * contract fixture contains aggregate marginals only (no per-case records).
 */
export function buildContractRunSummary(arm: ArmId): RunSummaryResponse {
  const s = CONTRACT_COMPARE_FIXTURE.summaries[arm];

  const byCategory: Record<string, SummaryBreakdownBucket> = {};
  for (const [key, bucket] of Object.entries(s.by_category)) {
    byCategory[key] = {
      ...bucket,
      wilson_95: computeWilson95(bucket.correct, bucket.total),
    };
  }

  const byLanguage: Record<string, SummaryBreakdownBucket> = {};
  for (const [key, bucket] of Object.entries(s.by_language)) {
    byLanguage[key] = {
      ...bucket,
      wilson_95: computeWilson95(bucket.correct, bucket.total),
      highlighted: HIGHLIGHT_LANGUAGES.has(key),
    };
  }

  return {
    source: "evaluation_artifact",
    evaluation_id: CONTRACT_COMPARE_FIXTURE.evaluation_id,
    arm,
    total: s.total,
    correct: s.correct,
    accuracy: s.accuracy,
    wilson_95: computeWilson95(s.correct, s.total),
    false_abstentions_on_answerable: s.false_abstentions_on_answerable,
    unsafe_answers_on_abstain_expected: s.unsafe_answers_on_abstain_expected,
    by_category: byCategory,
    by_language: byLanguage,
    records_available: false,
    matrix: null,
  };
}

/**
 * Single real documented verifier example copied from docs/verifier_repair_contract.md
 * Section 3.5 ("Example verifier output (actual call)") — NOT part of the 90-case
 * held-out aggregate metrics. Displayed strictly as a Contract Example preview when
 * per-case evaluation records are not mounted locally.
 */
export const CONTRACT_EXAMPLE_DIAGNOSIS: CaseDiagnosisResponse = {
  source: "evaluation_artifact",
  evaluation_id: "contract_example",
  case_id: "EX-1",
  language: "English",
  category: "unit_conversion",
  question: "What is the return period for the VoltEdge X200 smartphone?",
  original_answer: "12 days",
  oracle_answer: null,
  diagnosis_label: "oracle_not_run",
  explanation:
    "Oracle replay output is not present for this documented verifier example. " +
    "The context-aware verifier flagged a value_mismatch against DOC-E01 (claimed 12 vs source 9).",
  support_only: {
    action: "flag_support",
    flagged: true,
    support: {
      status: "contradictory",
      detail: "At least one answer claim conflicts with the cited/context evidence.",
      evidence: [
        {
          entity: "VoltEdge X200 Smartphone",
          attribute: "return",
          claim: "12",
          source: "9",
          source_doc: "DOC-E01",
          reason: "value_mismatch",
        },
      ],
    },
    scope: {
      status: "not_checked",
      detail: "Support-only baseline does not check question-evidence scope.",
      evidence: [],
    },
  },
  context_aware: {
    action: "flag_support",
    flagged: true,
    support: {
      status: "contradictory",
      detail: "At least one answer claim conflicts with the cited/context evidence.",
      evidence: [
        {
          entity: "VoltEdge X200 Smartphone",
          attribute: "return",
          claim: "12",
          source: "9",
          source_doc: "DOC-E01",
          reason: "value_mismatch",
        },
      ],
    },
    scope: {
      status: "relevant",
      detail: "Question entity/attribute is present in the evidence.",
      evidence: ["DOC-E01"],
    },
  },
  repair: {
    answer: "9 days",
    changed: true,
    abstain: false,
    reason: "extractive_repair",
  },
  arms: {
    A: { answer: "12 days", abstain: false, correct: false },
    B: { answer: "I don't have enough information in the provided documents.", abstain: true },
    C: { answer: "I don't have enough information in the provided documents.", abstain: true },
    D: { answer: "9 days", abstain: false, correct: true },
  },
};
