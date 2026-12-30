# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""Callers for the access-guard tests: the real app and login, made-up data."""
from __future__ import annotations

from test_agent_route_ownership import (  # noqa: F401  (re-exported fixtures)
    _anon,
    _bearer,
    _clients,
    _session,
    w,
)


async def init_stores(app, *names):
    """Initialise stores the lifespan would have opened."""
    for name in names:
        store = getattr(app.state, name)
        if store._db is None:
            await store.init()


def ownerless_token(app):
    """A per-agent local token whose agent no person owns."""
    if not any(a["name"] == "nobody" for a in app.state.config.agents):
        app.state.config.agents.append({"name": "nobody", "framework": "openclaw"})
    return _bearer(app, app.state.auth.mint_agent_local_token("nobody"))


def outsiders(w):
    """Callers with no administrator rights: a member and two kinds of agent."""
    c = _clients(w)
    return {"member": c["alice"], "agent owner": c["bob"], "agent token": c["alice_tok"],
            "ownerless agent": ownerless_token(w["app"])}
