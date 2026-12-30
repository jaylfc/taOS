"""Which agent a request's credential proves (tsk-2g3oow).

Used by the list tools and by ``request_decision``. No argument takes part.
"""
from __future__ import annotations

from fastapi import HTTPException, Request

from tinyagentos.auth_context import agent_bound_name, resolve_agent_record


async def signed_in_agent(request: Request) -> str | None:
    """The canonical id of the signed-in agent, or ``None``.

    Each credential is read as what it proves. A registry JWT proves its
    subject, a canonical id. A bound token proves a configured agent name, so
    only the configured entry of that name counts, even when the name is spelled
    like another agent's canonical id. A person's session and the unbound host
    token are no agent. A suspended or revoked identity is nobody.
    """
    if str(getattr(request.state, "via", None) or "").startswith("registry_jwt"):
        from tinyagentos.agent_token_auth import check_agent_identity

        try:
            canonical = await check_agent_identity(request)
        except HTTPException:
            return None
    else:
        bound = agent_bound_name(request)
        config = getattr(request.app.state, "config", None)
        canonical = next(
            (a.get("registry_canonical_id") for a in getattr(config, "agents", None) or []
             if bound and isinstance(a, dict) and a.get("name") == bound),
            None,
        )
    if not canonical:
        return None
    record = await resolve_agent_record(request, canonical, exact=True)
    if record is None or record.get("status") != "active":
        return None
    return record.get("canonical_id")
