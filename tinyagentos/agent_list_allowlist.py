"""Allowlist of the agent's own to-do list routes (tsk-gs5qe4).

Kept out of ``auth_middleware.py`` because that file is at its size limit (the
same situation the app.py wiring hit): the agent-list route patterns live here
and the middleware imports the one matcher it needs. An agent reaches these
routes with its own registry JWT; the route verifies the JWT identity == the
path canonical id, so the allowlist entry can never be used to touch another
agent's list. There is deliberately no session variant beyond the normal
session gate: a person session reaches the handler and is fenced by ownership
there.
"""

from __future__ import annotations

import re

_SEG = r"[^/]+"

# The four agent routes, exact method + anchored path patterns:
#   read    GET    /api/agents/{id}/list
#   add     POST   /api/agents/{id}/list/items      (bulk: /items/bulk)
#   change  PATCH  /api/agents/{id}/list/items/{item_id}
#   order   PUT    /api/agents/{id}/list/items/reorder
_AGENT_LIST_ROUTES = (
    ("GET", re.compile(rf"^/api/agents/{_SEG}/list$")),
    ("POST", re.compile(rf"^/api/agents/{_SEG}/list/items(/bulk)?$")),
    ("PATCH", re.compile(rf"^/api/agents/{_SEG}/list/items/{_SEG}$")),
    ("PUT", re.compile(rf"^/api/agents/{_SEG}/list/items/reorder$")),
)


def is_agent_list_path(method: str, path: str) -> bool:
    """True only for the agent's own to-do list routes (strict method + exact
    anchored path); everything else is excluded."""
    return any(m == method and rx.match(path) for m, rx in _AGENT_LIST_ROUTES)
