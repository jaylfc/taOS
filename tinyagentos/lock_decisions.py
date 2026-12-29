"""Attach waiting decisions to lock-screen and paired-device agent rows."""
from __future__ import annotations

import logging

from fastapi import Request

logger = logging.getLogger(__name__)


async def attach_pending_decisions(
    request: Request, agents: list[dict], owner_id: str | None
) -> None:
    """Mark each agent that has a pending decision the caller may see.

    A row may carry ``decision_keys`` (consumed here) when a question can name
    it by more than its name.
    """
    pending: list[dict] = []
    try:
        store = request.app.state.decision_store
        if owner_id is not None:
            auth_mgr = request.app.state.auth
            owner_user = auth_mgr.get_user_by_id(owner_id)
            is_admin = bool(owner_user and owner_user.get("is_admin"))
            if is_admin:
                owned = await store.list(status="pending", user_id=owner_id, limit=20)
                unowned = await store.list(status="pending", user_id="", limit=20)
                seen = {d.get("id") for d in owned}
                pending = owned + [d for d in unowned if d.get("id") not in seen]
            else:
                pending = await store.list(status="pending", user_id=owner_id, limit=20)
        else:
            pending = await store.list(status="pending", limit=20)
    except Exception:  # noqa: BLE001
        pending = []

    by_agent: dict[str, dict] = {}
    for d in reversed(pending):
        agent_key = str(d.get("from_agent") or "").strip().lower()
        if agent_key and agent_key not in by_agent:
            by_agent[agent_key] = d

    # A configured agent's question carries its canonical id, not its name.
    config = getattr(request.app.state, "config", None)
    ids = {
        a.get("name"): str(a.get("registry_canonical_id") or "").lower()
        for a in getattr(config, "agents", None) or [] if isinstance(a, dict)
    }

    registry = getattr(request.app.state, "agent_registry", None)

    async def _attach(agent: dict) -> None:
        keys = agent.pop("decision_keys", None)
        if not keys:
            name, own = agent["name"].strip().lower(), ids.get(agent["name"]) or ""
            # A name spelled like another agent's registry id is that agent's.
            if name != own and name in by_agent and registry is not None:
                try:
                    if await registry.get(name) is not None:
                        name = ""
                except Exception:  # noqa: BLE001 - this page shows before sign-in
                    logger.warning("lock screen: cannot look up %r", name, exc_info=True)
            keys = [name, own]
        d = next((by_agent[k] for k in keys if k in by_agent), None)
        if not d:
            return
        options = d.get("options") or []
        labels = [
            str(o.get("label") or o.get("value") or "")
            for o in options
            if isinstance(o, dict)
        ]
        agent["attention"] = True
        agent["decision"] = {
            "id": str(d.get("id") or ""),
            "question": str(d.get("question") or ""),
            "priority": str(d.get("priority") or "normal"),
            "options": [lbl for lbl in labels if lbl][:4],
        }

    for agent in agents:
        await _attach(agent)
