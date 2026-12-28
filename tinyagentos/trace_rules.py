"""What a trace event means and who may see it, each decided in one place."""
from __future__ import annotations

from tinyagentos.trace_store import SERVER_ONLY_KINDS

# The kinds a failure can have; :func:`is_failure` decides.
FAILURE_KINDS = ("error", "tool_result", "llm_call")


def is_failure(event: dict) -> bool:
    """An ``error`` event, a tool that did not succeed, or a model call that failed."""
    kind, payload = event.get("kind"), event.get("payload")
    if kind == "error":
        return True
    if not isinstance(payload, dict):
        return False
    return (kind == "tool_result" and payload.get("success") is False) or (
        kind == "llm_call" and payload.get("status") == "failure")


def visible_to(event: dict, user_id: str | None) -> bool:
    """Audit rows are for the person whose ``user_id`` they carry; other kinds for whoever may read the agent."""
    if event.get("kind") not in SERVER_ONLY_KINDS:
        return True
    payload = event.get("payload")
    return bool(user_id) and isinstance(payload, dict) and payload.get("user_id") == user_id
