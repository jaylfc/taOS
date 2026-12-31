"""Two questions about a registry token that a caller presents."""
from __future__ import annotations

from fastapi import Request

from tinyagentos.agent_registry_store import verify_registry_token
from tinyagentos.agent_token_auth import _get_keypair, check_agent_identity
from tinyagentos.auth_context import resolve_agent_record


def is_forged_registry_token(request: Request, token: str) -> bool:
    """True when this controller never signed *token*.

    The sign-in check asks this before it hands a token to a route, so a route
    that forgets to verify, or reads the request first, answers no stranger. An
    expired token is not forged: the token rotation accepts those.
    """
    try:
        _private_pem, public_pem = _get_keypair(request)
    except RuntimeError:
        return False  # no key yet: the route answers as before
    try:
        verify_registry_token(token, public_pem, check_exp=False)
    except ValueError:
        return True
    return False


async def names_another_agent(request: Request, agent_name: str) -> bool:
    """True when the caller may not ask for the agent *agent_name*.

    A session or the agent's local token answers with its own agent; an agent's
    registry token stands for that agent only.
    """
    own_name = getattr(request.state, "agent_name", None)
    if own_name and agent_name != own_name:
        return True
    if getattr(request.state, "via", None) != "registry_jwt_candidate":
        return False
    own = await check_agent_identity(request)
    record = await resolve_agent_record(request, agent_name)
    return own is None or record is None or record.get("canonical_id") != own
