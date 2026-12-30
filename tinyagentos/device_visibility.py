"""Which agents a paired device may show: those of the person it is paired to."""
from __future__ import annotations

from fastapi import Request

from tinyagentos.auth_context import resolve_agent_owner


async def device_may_see_agent(request: Request, agent, user_id: str) -> bool:
    """True when the configured *agent* belongs to *user_id*'s device.

    The owner is the registry's (``resolve_agent_owner``), as on the agent
    routes. An entry that never had a registry identity falls back to its own
    ``user_id``. An agent nobody owns (imported, or its owner's account is gone)
    shows only on an administrator's device, like decisions nobody owns. A
    device never carries administrator rights beyond that: another person's
    agents stay off an administrator's phone.
    """
    if not user_id or not isinstance(agent, dict):
        return False
    canonical_id = agent.get("registry_canonical_id")
    if canonical_id:
        owner = await resolve_agent_owner(request, agent.get("name") or "")
    else:
        owner = agent.get("user_id")
    if owner == user_id:
        return True
    auth = request.app.state.auth
    if not (auth.get_user_by_id(user_id) or {}).get("is_admin"):
        return False
    if not owner and canonical_id:
        # A suspended identity resolves to nobody, but it is still somebody's.
        owner = await _recorded_owner(request, canonical_id)
    return not owner or owner == user_id or auth.get_user_by_id(owner) is None


async def _recorded_owner(request: Request, canonical_id: str) -> str | None:
    registry = getattr(request.app.state, "agent_registry", None)
    if registry is None:
        return None
    try:
        record = await registry.get(canonical_id)
    except RuntimeError:  # store not initialised
        return None
    return (record or {}).get("user_id")
