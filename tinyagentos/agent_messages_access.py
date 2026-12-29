"""Self-inbox read access for GET /api/agents/{id}/messages (tsk-mqkv4c).

The dependency the messages GET uses in place of the owner/admin fence: an
agent may read its OWN inbox, a person only what they could read before.

Identity comes from the credential, never from the request body:

- a bound local agent token (``request.state.agent_name``): the configured name
  it is bound to, or that agent's canonical id; else the same answer an unknown
  id gets. The token outlives a suspension, so the agent's registry row must be
  active;
- a registry JWT: ``check_agent_identity`` verifies the signature, the active
  row and the rotation cutoff and returns the token's canonical id; the path
  must equal it, else the same answer an unknown id gets;
- a session (or the host local token): the registry owner or an admin, exactly
  as the previous fence allowed.

Kept in its own module because ``auth_middleware.py`` and the workspace router
are at their size limits and route modules must not cross-import.
"""

from __future__ import annotations

from fastapi import HTTPException, Request

from tinyagentos.agent_db import find_agent
from tinyagentos.auth_context import (
    CurrentUser,
    agent_bound_name,
    require_agent_owner_or_admin,
    resolve_agent_record,
)


async def _bound_agent_is_active(request: Request, bound: str) -> bool:
    """False when the registry row behind a bound local token is not active.

    Suspending or revoking an agent leaves its local token bound. A configured
    agent that was never registered has no such state and keeps its inbox; one
    whose row cannot be read is refused.
    """
    agent = find_agent(getattr(request.app.state, "config", None), bound)
    canonical = agent.get("registry_canonical_id") if agent else bound
    if not canonical:
        return True
    registry = getattr(request.app.state, "agent_registry", None)
    try:
        row = await registry.get(canonical) if registry is not None else None
    except RuntimeError:  # store not initialised
        return False
    if row is None:
        return agent is None
    return row.get("status") == "active"


async def require_agent_messages_read(request: Request, name: str) -> None:
    """Route dependency: the caller may read the inbox named *name* or not.

    *name* is the path segment, matched to ``{name}`` in the route so FastAPI
    injects it. A registry JWT has to use its canonical id; a person may also use a
    configured name, a slug or a handle (the resolver attributes it to exactly
    one record or to none). A bound local token may also use the name it is bound to.
    """
    agent_id = name
    record = await resolve_agent_record(request, agent_id, canonical_first=True)
    canonical = record.get("canonical_id") if record else None

    bound = agent_bound_name(request)
    jwt_canonical = None
    try:
        from tinyagentos.agent_token_auth import check_agent_identity

        jwt_canonical = await check_agent_identity(request)
    except Exception:  # noqa: BLE001 - a refused token is "not an agent JWT"
        jwt_canonical = None

    if bound and not await _bound_agent_is_active(request, bound):
        raise HTTPException(status_code=403, detail="forbidden")
    if bound and name == bound:
        # The controller bound this token to that configured name, and local
        # messages are stored under it: the agent's own inbox.
        return
    if bound or jwt_canonical:
        caller_canonical = jwt_canonical
        if caller_canonical is None and bound:
            bound_record = await resolve_agent_record(request, bound)
            caller_canonical = bound_record.get("canonical_id") if bound_record else None
        # The path has to BE the permanent id: messages are stored under the
        # text they were sent to, so a handle taken over from another agent
        # would open that agent's old messages.
        if caller_canonical is None or caller_canonical != canonical or name != canonical:
            # Same answer an unknown id gets: no existence oracle.
            raise HTTPException(status_code=403, detail="forbidden")
        return

    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise HTTPException(status_code=401, detail="authentication required")
    user = CurrentUser(
        user_id=uid, is_admin=bool(getattr(request.state, "is_admin", False))
    )
    await require_agent_owner_or_admin(request, user, agent_id)
