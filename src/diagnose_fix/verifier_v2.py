"""Backward-compatible entry point for the entity-scoped verifier.

The entity-local variant and claim-association logic that originally lived here
has been integrated into :class:`diagnose_fix.verifier.ContextAwareVerifier`
(verifier version ``part_b_v3``).  This module remains importable so existing
callers of ``EntityClaimVerifier`` or ``build_verifier_v2`` keep working.
"""

from __future__ import annotations

from typing import Any

from .verifier import ContextAwareVerifier, VERIFIER_VERSION

VERIFIER_VERSION = VERIFIER_VERSION


class EntityClaimVerifier(ContextAwareVerifier):
    """Compatibility alias for the upgraded context-aware verifier."""

    verifier_type = "entity_claim"


def build_verifier_v2(
    documents: list[dict[str, Any]] | None = None,
) -> EntityClaimVerifier:
    return EntityClaimVerifier(documents)
