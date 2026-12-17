"""Decision id from a request_decision tool result (moved out of bridge_session.py)."""
from __future__ import annotations

import json
from typing import Any


def extract_decision_id(result: Any) -> str | None:
    """Extract decision_id from a request_decision tool_result.

    The result may arrive as a dict (``{"ok": True, "decision_id": "...", ...}``)
    or as a JSON string (openclaw serialises non-trivial payloads).  Any other
    shape or a missing key returns None.
    """
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except (json.JSONDecodeError, TypeError):
            return None
    if isinstance(result, dict):
        did = result.get("decision_id")
        if isinstance(did, str) and did:
            return did
    return None
