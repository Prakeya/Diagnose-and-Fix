"""Role 2 GET /api/fixes endpoint matching docs/api_contract.md Section 3."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["fixes"])

ABSTAIN_PHRASE = "I don't have enough information in the provided documents."

# Static metadata derived directly from src/live_pipeline.py and
# docs/verifier_repair_contract.md. Keep exact reason strings in sync with
# ExtractiveRepair.repair().
FIXES_PAYLOAD: dict[str, object] = {
    "fixes": [
        {
            "id": "B",
            "arm": "B",
            "name": "Support-only verification gate",
            "description": (
                "Runs the support-only verifier. Any answer with verifier flagged=true "
                "is replaced with the fixed abstention phrase and marked abstained."
            ),
            "status": "implemented",
            "verifier_type": "support_only",
            "uses_verifier": True,
            "uses_extractive_repair": False,
            "when_flagged": "replace_with_abstention",
            "abstain_phrase": ABSTAIN_PHRASE,
            "verifier_actions": ["accept", "review", "flag_support"],
            "repair_reasons": [],
        },
        {
            "id": "C",
            "arm": "C",
            "name": "Context-aware verification gate",
            "description": (
                "Runs the context-aware verifier. Any answer with verifier flagged=true "
                "is replaced with the fixed abstention phrase and marked abstained."
            ),
            "status": "implemented",
            "verifier_type": "context_aware",
            "uses_verifier": True,
            "uses_extractive_repair": False,
            "when_flagged": "replace_with_abstention",
            "abstain_phrase": ABSTAIN_PHRASE,
            "verifier_actions": ["accept", "review", "flag_support", "flag_scope"],
            "repair_reasons": [],
        },
        {
            "id": "D",
            "arm": "D",
            "name": "Context-aware verification with extractive repair",
            "description": (
                "Runs the context-aware verifier, then ExtractiveRepair. Flagged answers "
                "are repaired from retrieved document metadata, changed to 'Yes.'/'No.' for "
                "mapped polarity questions, or replaced with the fixed abstention phrase when "
                "scope or source facts are unavailable. Answers with raw action 'review' are "
                "left unchanged (repair_reason: 'review_not_repaired')."
            ),
            "status": "implemented",
            "verifier_type": "context_aware",
            "uses_verifier": True,
            "uses_extractive_repair": True,
            "when_flagged": "extractive_repair",
            "abstain_phrase": ABSTAIN_PHRASE,
            "verifier_actions": ["accept", "review", "flag_support", "flag_scope"],
            "repair_reasons": [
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
    "baseline": {
        "arm": "A",
        "name": "Raw pipeline answer",
        "description": (
            "No verifier and no repair. Returns the raw pipeline answer and its abstention state."
        ),
        "status": "implemented",
    },
    "valid_arms": ["A", "B", "C", "D"],
    "custom_fixes": {
        "supported": False,
        "request_parameter": "fixes",
        "accepted_values": [None, []],
        "error_message": "Custom fixes are not implemented. Use arm A, B, C or D.",
    },
}


@router.get("/fixes")
def get_fixes() -> dict[str, object]:
    """Return static metadata describing implemented arms A-D."""
    return FIXES_PAYLOAD
