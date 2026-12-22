"""The questions a small (embedded) device may answer.

An allow list: a question is ordinary only if its type is listed here and it
carries no metadata. Metadata is how the system marks its own questions
(grants, gates, pairing, project creation, shares, invitations), so anything
there, known or not, is refused.
"""
from __future__ import annotations

ORDINARY_TYPES = frozenset({"single_select", "multi_select", "approve_deny", "free_text"})

REFUSAL = "this device can only answer ordinary questions; answer this one from a signed-in screen"


def embedded_may_answer(decision: dict) -> bool:
    return decision.get("type") in ORDINARY_TYPES and decision.get("metadata") in (None, {})
