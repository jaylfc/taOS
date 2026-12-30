"""Allowlist entry for the agent's own inbox read (tsk-mqkv4c).

A registry JWT may reach exactly ONE route with this pattern: the GET of the
agent's own message inbox. The route then verifies the token identity == the
path canonical id, so the allowlist entry can never be used to read another
agent's mail. Kept out of ``auth_middleware.py`` (size limit), same pattern as
``agent_list_allowlist.py``.
"""

from __future__ import annotations

import re

_SEG = r"[^/]+"

_MESSAGES_ROUTES = (
    ("GET", re.compile(rf"^/api/agents/{_SEG}/messages$")),
)


def is_agent_messages_read_path(method: str, path: str) -> bool:
    """True only for GET /api/agents/{id}/messages (strict, anchored)."""
    return any(m == method and rx.match(path) for m, rx in _MESSAGES_ROUTES)
