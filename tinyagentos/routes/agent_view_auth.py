"""Auth, visibility and event plumbing for the per-person agent view (tsk-ply434).

The view is session-only: a registry agent token, a device token and a per-agent
local token are refused 403. The set of agents a person may touch comes from the
directory's own visibility rule (reused, not re-written). Every change publishes
``agents.view.changed`` to that person's own sessions only.
"""

from __future__ import annotations

from fastapi import HTTPException, Request

from tinyagentos.agent_view_schema import AgentViewError, clean_colour, clean_text
from tinyagentos.agent_view_store import AgentViewStore
from tinyagentos.auth_context import CurrentUser, current_user
from tinyagentos.events.bus import SystemEvent
from tinyagentos.routes.agent_registry import get_agent_directory


def _get_store(request: Request) -> AgentViewStore:
    store = getattr(request.app.state, "agent_view", None)
    if store is None:
        raise RuntimeError("agent_view store not on app.state")
    return store


async def _person(request: Request) -> CurrentUser:
    """Person dependency: 403 for agent/device/local tokens, 401 if anonymous.

    Runs before current_user so a presented agent token is a 403, not a 401.
    """
    if _agentish_bearer(request):
        raise _not_person()
    return current_user(request)


def _not_person() -> HTTPException:
    return HTTPException(
        status_code=403,
        detail="this is a person's own view; an agent, device or local token may not read or write it",
    )


def _clean_or_400(value, max_len: int, field: str) -> str:
    try:
        return clean_text(value, max_len, field)
    except AgentViewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _clean_colour_or_400(value) -> str:
    try:
        return clean_colour(value)
    except AgentViewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _write(coro):
    """Run a store write, mapping an AgentViewError (limit/control-char
    violation) to a 400 instead of a 500."""
    try:
        return await coro
    except AgentViewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _owner(request: Request, user: CurrentUser) -> str:
    """A signed-in person, never an agent token, device token or local token.

    The middleware stamps via == "agent_token" for a registry JWT and via
    "local_token"/device for the host-local and device credentials. A person
    session (or the admin local token, which is a person's) is allowed.
    """
    if getattr(request.state, "via", None) == "agent_token":
        raise _not_person()
    if getattr(request.state, "via", None) == "device_token":
        raise _not_person()
    if user.user_id is None:
        raise _not_person()
    return user.user_id


def _agentish_bearer(request: Request) -> bool:
    """True when the request carries a Bearer that is an agent/device/local
    token rather than a person session cookie.

    The middleware only authenticates registry JWTs on its allowlisted paths,
    so on /api/agents/view a registry JWT arrives unauthenticated and
    current_user would 401. We must answer 403 instead, per the rule that
    agent, device and local agent tokens may not touch a person's view.
    """
    auth = request.headers.get("Authorization", "")
    if not auth.lower().startswith("bearer "):
        return False
    from tinyagentos.device_store import DEVICE_TOKEN_PREFIX

    token = auth[7:].strip()
    if token.startswith(DEVICE_TOKEN_PREFIX):
        return True
    # A per-agent local token is bound to an agent; the host token is a
    # person's. Ask the auth manager which it is.
    auth_mgr = getattr(request.app.state, "auth", None)
    if auth_mgr is not None:
        if auth_mgr.get_local_token_agent(token):
            return True
        if token == auth_mgr.get_local_token():
            # The host local token IS a person (the primary user); not an agent.
            return False
    # A registry JWT: verify it and treat it as an agent token.
    try:
        from tinyagentos.agent_token_auth import verify_registry_token

        _priv, pub = _registry_keypair(request)
        payload = verify_registry_token(token, pub)
        if payload.get("sub") and payload.get("principal_type") == "agent":
            return True
    except Exception:
        pass
    return False


def _registry_keypair(request: Request):
    from tinyagentos.agent_registry_store import load_or_create_signing_keypair

    kp = getattr(request.app.state, "agent_registry_keypair", None)
    if kp is None:
        # Fall back to loading from the data dir (lifespan usually sets it).
        data_dir = getattr(request.app.state, "data_dir", None)
        if data_dir is None:
            from tinyagentos.app import resolve_data_dir

            data_dir = resolve_data_dir()
        kp = load_or_create_signing_keypair(data_dir)
    return kp


async def _visible_agent_ids(request: Request, user: CurrentUser) -> set[str]:
    """The canonical ids this caller may see, from the directory's rule."""
    resp = await get_agent_directory(request)
    return {a["canonical_id"] for a in resp["agents"]}


async def _directory(request: Request, user: CurrentUser):
    """The directory rows plus the visible-id set, fetched once."""
    resp = await get_agent_directory(request)
    return {a["canonical_id"]: a for a in resp["agents"]}, {a["canonical_id"] for a in resp["agents"]}


async def _require_visible(request: Request, user: CurrentUser, agent_id: str) -> None:
    visible = await _visible_agent_ids(request, user)
    if agent_id not in visible:
        # Same 404 as an unknown id: do not leak what exists to a non-owner.
        raise HTTPException(status_code=404, detail="not found")


def _event(request: Request, user_id: str, revision: int) -> SystemEvent:
    return SystemEvent(
        kind="agents.view.changed",
        source="agent_view",
        targets=[f"user:{user_id}"],
        payload={"revision": revision},
    )


async def _publish_changed(request: Request, user_id: str, revision: int) -> None:
    bus = getattr(request.app.state, "event_bus", None)
    if bus is None:
        return
    await bus.publish_to(f"user:{user_id}", _event(request, user_id, revision))
