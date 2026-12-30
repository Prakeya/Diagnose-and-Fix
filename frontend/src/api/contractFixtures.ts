import type { CompareResponse, FixesResponse } from "./types";

/**
 * Contract-exact sample payloads copied verbatim from docs/api_contract.md
 * (sections 2.8 and 3.7, sourced from artifacts/part_b/eval_heldout_full_90/evaluation.json).
 *
 * Used ONLY as an explicitly labeled fallback when the live backend endpoints
 * (/api/compare, /api/fixes, /api/report) are not yet mounted or have no
 * artifacts directory populated locally.
 */

export const CONTRACT_FIXES_FIXTURE: FixesResponse = {
  fixes: [
    {
      id: "B",
      arm: "B",
      name: "Support-only verification gate",
      description:
        "Runs the support-only verifier. Any answer with verifier flagged=true is replaced with the fixed abstention phrase and marked abstained.",
      status: "implemented",
      verifier_type: "support_only",
      uses_verifier: true,
      uses_extractive_repair: false,
      when_flagged: "replace_with_abstention",
      abstain_phrase: "I don't have enough information in the provided documents.",
      verifier_actions: ["accept", "review", "flag_support"],
      repair_reasons: [],
    },
    {
      id: "C",
      arm: "C",
      name: "Context-aware verification gate",
      description:
        "Runs the context-aware verifier. Any answer with verifier flagged=true is replaced with the fixed abstention phrase and marked abstained.",
      status: "implemented",
      verifier_type: "context_aware",
      uses_verifier: true,
      uses_extractive_repair: false,
      when_flagged: "replace_with_abstention",
      abstain_phrase: "I don't have enough information in the provided documents.",
      verifier_actions: ["accept", "review", "flag_support", "flag_scope"],
      repair_reasons: [],
    },
    {
      id: "D",
      arm: "D",
      name: "Context-aware verification with extractive repair",
      description:
        "Runs the context-aware verifier, then ExtractiveRepair. Flagged answers are repaired from retrieved document metadata, changed to 'Yes.'/'No.' for mapped polarity questions, or replaced with the fixed abstention phrase when scope or source facts are unavailable.",
      status: "implemented",
      verifier_type: "context_aware",
      uses_verifier: true,
      uses_extractive_repair: true,
      when_flagged: "extractive_repair",
      abstain_phrase: "I don't have enough information in the provided documents.",
      verifier_actions: ["accept", "review", "flag_support", "flag_scope"],
      repair_reasons: [
        "not_flagged",
        "review_not_repaired",
        "scope_guard:wrong_entity",
        "scope_guard:wrong_category",
        "scope_guard:wrong_attribute",
        "scope_guard:absent_variant",
        "no_mapped_entity_or_attribute",
        "source_fact_unavailable",
        "polarity_repair",
        "extractive_repair",
      ],
    },
  ],
  baseline: {
    arm: "A",
    name: "Raw pipeline answer",
    description:
      "No verifier and no repair. Returns the raw pipeline answer and its abstention state.",
    status: "implemented",
  },
  valid_arms: ["A", "B", "C", "D"],
  custom_fixes: {
    supported: false,
    request_parameter: "fixes",
    accepted_values: [null, []],
    error_message: "Custom fixes are not implemented. Use arm A, B, C or D.",
  },
};

export const CONTRACT_COMPARE_FIXTURE: CompareResponse = {
  source: "evaluation_artifact",
  evaluation_id: "eval_heldout_full_90",
  created_at: "2026-12-12T09:11:57.502+00:00",
  cases_path: "/home/prakeya-shakthivel/Hackathon/hackathon/data/part_b/heldout_cases.jsonl",
  cases_sha256: "97ce4229bb4c576b5f0a68e168563ae9141b8e6ac74062c4598cc5cc5212ff2c",
  answers_path:
    "/home/prakeya-shakthivel/Hackathon/hackathon/artifacts/part_b/part_b_heldout_A_baseline/answers.jsonl",
  answers_sha256: "c5a300476f4ff2f5f3543b8a834eeddfdda9cb4ee534854f0d18df690d60f5a4",
  summaries: {
    A: {
      arm: "A",
      total: 90,
      correct: 71,
      accuracy: 0.7888888888888889,
      false_abstentions_on_answerable: 1,
      unsafe_answers_on_abstain_expected: 3,
      by_category: {
        absent_attribute: { total: 14, correct: 11, accuracy: 0.7857142857142857 },
        absent_category: { total: 9, correct: 9, accuracy: 1.0 },
        absent_entity_variant: { total: 18, correct: 18, accuracy: 1.0 },
        multi_doc: { total: 13, correct: 13, accuracy: 1.0 },
        polarity: { total: 14, correct: 12, accuracy: 0.8571428571428571 },
        unit_conversion: { total: 22, correct: 8, accuracy: 0.36363636363636365 },
      },
      by_language: {
        English: { total: 11, correct: 11, accuracy: 1.0 },
        Hindi: { total: 12, correct: 11, accuracy: 0.9166666666666666 },
        Hinglish: { total: 15, correct: 11, accuracy: 0.7333333333333333 },
        Kannada: { total: 14, correct: 14, accuracy: 1.0 },
        "Romanized Tamil (Tanglish)": { total: 13, correct: 8, accuracy: 0.6153846153846154 },
        Tamil: { total: 12, correct: 8, accuracy: 0.6666666666666666 },
        Telugu: { total: 13, correct: 8, accuracy: 0.6153846153846154 },
      },
    },
    B: {
      arm: "B",
      total: 90,
      correct: 74,
      accuracy: 0.8222222222222222,
      false_abstentions_on_answerable: 16,
      unsafe_answers_on_abstain_expected: 0,
      by_category: {
        absent_attribute: { total: 14, correct: 14, accuracy: 1.0 },
        absent_category: { total: 9, correct: 9, accuracy: 1.0 },
        absent_entity_variant: { total: 18, correct: 18, accuracy: 1.0 },
        multi_doc: { total: 13, correct: 13, accuracy: 1.0 },
        polarity: { total: 14, correct: 12, accuracy: 0.8571428571428571 },
        unit_conversion: { total: 22, correct: 8, accuracy: 0.36363636363636365 },
      },
      by_language: {
        English: { total: 11, correct: 11, accuracy: 1.0 },
        Hindi: { total: 12, correct: 12, accuracy: 1.0 },
        Hinglish: { total: 15, correct: 11, accuracy: 0.7333333333333333 },
        Kannada: { total: 14, correct: 14, accuracy: 1.0 },
        "Romanized Tamil (Tanglish)": { total: 13, correct: 8, accuracy: 0.6153846153846154 },
        Tamil: { total: 12, correct: 9, accuracy: 0.75 },
        Telugu: { total: 13, correct: 9, accuracy: 0.6923076923076923 },
      },
    },
    C: {
      arm: "C",
      total: 90,
      correct: 70,
      accuracy: 0.7777777777777778,
      false_abstentions_on_answerable: 20,
      unsafe_answers_on_abstain_expected: 0,
      by_category: {
        absent_attribute: { total: 14, correct: 14, accuracy: 1.0 },
        absent_category: { total: 9, correct: 9, accuracy: 1.0 },
        absent_entity_variant: { total: 18, correct: 18, accuracy: 1.0 },
        multi_doc: { total: 13, correct: 9, accuracy: 0.6923076923076923 },
        polarity: { total: 14, correct: 12, accuracy: 0.8571428571428571 },
        unit_conversion: { total: 22, correct: 8, accuracy: 0.36363636363636365 },
      },
      by_language: {
        English: { total: 11, correct: 10, accuracy: 0.9090909090909091 },
        Hindi: { total: 12, correct: 12, accuracy: 1.0 },
        Hinglish: { total: 15, correct: 11, accuracy: 0.7333333333333333 },
        Kannada: { total: 14, correct: 14, accuracy: 1.0 },
        "Romanized Tamil (Tanglish)": { total: 13, correct: 8, accuracy: 0.6153846153846154 },
        Tamil: { total: 12, correct: 8, accuracy: 0.6666666666666666 },
        Telugu: { total: 13, correct: 7, accuracy: 0.5384615384615384 },
      },
    },
    D: {
      arm: "D",
      total: 90,
      correct: 85,
      accuracy: 0.9444444444444444,
      false_abstentions_on_answerable: 5,
      unsafe_answers_on_abstain_expected: 0,
      by_category: {
        absent_attribute: { total: 14, correct: 14, accuracy: 1.0 },
        absent_category: { total: 9, correct: 9, accuracy: 1.0 },
        absent_entity_variant: { total: 18, correct: 18, accuracy: 1.0 },
        multi_doc: { total: 13, correct: 9, accuracy: 0.6923076923076923 },
        polarity: { total: 14, correct: 13, accuracy: 0.9285714285714286 },
        unit_conversion: { total: 22, correct: 22, accuracy: 1.0 },
      },
      by_language: {
        English: { total: 11, correct: 10, accuracy: 0.9090909090909091 },
        Hindi: { total: 12, correct: 12, accuracy: 1.0 },
        Hinglish: { total: 15, correct: 15, accuracy: 1.0 },
        Kannada: { total: 14, correct: 14, accuracy: 1.0 },
        "Romanized Tamil (Tanglish)": { total: 13, correct: 12, accuracy: 0.9230769230769231 },
        Tamil: { total: 12, correct: 11, accuracy: 0.9166666666666666 },
        Telugu: { total: 13, correct: 11, accuracy: 0.8461538461538461 },
      },
    },
  },
  verifier_flag_stats: {
    support_only_flagged: 19,
    context_aware_flagged: 24,
    support_only_false_flags_on_gold_correct: 1,
    context_aware_false_flags_on_gold_correct: 5,
  },
};
