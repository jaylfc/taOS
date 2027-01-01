"""Auth, visibility and event plumbing for the per-person agent view.

Only a person session (``via == "session"``) or the host's own token
(``via == "local_token"``) may call it. A token bound to an agent is
``agent_token``. Any other via, and a missing user id, is 403. The middleware
refuses a registry or device token before the route, so those are 401 or 403,
never 200.
"""

from __future__ import annotations

from fastapi import HTTPException, Request

from tinyagentos.agent_view_schema import AgentViewError, ViewNotFound, clean_colour, clean_text
from tinyagentos.agent_view_store import AgentViewStore
from tinyagentos.auth_context import CurrentUser, current_user
from tinyagentos.events.bus import SystemEvent
from tinyagentos.routes.agent_registry import get_agent_directory

_PERSON_VIA = frozenset({"session", "local_token"})


def _get_store(request: Request) -> AgentViewStore:
    store = getattr(request.app.state, "agent_view", None)
    if store is None:
        raise RuntimeError("agent_view store not on app.state")
    return store


def _not_person() -> HTTPException:
    return HTTPException(
        status_code=403,
        detail="this is a person's own view; an agent, device or local token may not read or write it",
    )


def _require_person_via(request: Request) -> None:
    """Refuse unless the caller is a person session or the host's own token."""
    via = getattr(request.state, "via", None)
    user_id = getattr(request.state, "user_id", None)
    if via not in _PERSON_VIA or not user_id:
        raise _not_person()


async def _person(request: Request) -> CurrentUser:
    _require_person_via(request)
    return current_user(request)


async def _owner(request: Request, user: CurrentUser) -> str:
    _require_person_via(request)
    if not user.user_id:
        raise _not_person()
    return user.user_id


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
    """Run a store write. ViewNotFound is 404, AgentViewError is 400.

    An id too large for SQLite (OverflowError) cannot exist, so it is 404 too.
    """
    try:
        return await coro
    except (ViewNotFound, OverflowError) as exc:
        raise HTTPException(status_code=404, detail="not found") from exc
    except AgentViewError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _visible_agent_ids(request: Request, user: CurrentUser) -> set[str]:
    """The canonical ids this caller may see, from the directory's rule."""
    _by_id, visible = await _directory(request, user)
    return visible


async def _directory_with_status(request: Request, user: CurrentUser):
    """The directory rows, visible-id set, and ``incomplete`` list, fetched once."""
    resp = await get_agent_directory(request)
    by_id = {agent["canonical_id"]: agent for agent in resp["agents"]}
    incomplete = list(resp.get("incomplete") or [])
    return by_id, set(by_id), incomplete


async def _directory(request: Request, user: CurrentUser):
    """The directory rows plus the visible-id set, fetched once."""
    by_id, visible, _incomplete = await _directory_with_status(request, user)
    return by_id, visible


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
