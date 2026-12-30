"""Shared models, auth helpers and change notifications for the agent list
routes (tsk-gs5qe4).

Kept separate from :mod:`tinyagentos.routes.agent_lists` so the router module
stays under the project's 300-line file rule. The helpers here are the single
place the agent-list routes resolve identity, fence rights, and emit the change
event, so the router module holds only the handlers.

Identity is the agent's OWN sign-in, never a name in the arguments: a bound
local token (``request.state.agent_name``) or a session that owns the agent,
resolved through the agent registry (``resolve_agent_record``).
"""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tinyagentos.auth_context import (
    CurrentUser,
    agent_bound_name,
    is_agent_caller,
    resolve_agent_record,
)
from tinyagentos.events import SystemEvent, emit_event
from tinyagentos.todo.agent_list_store import AgentListStore

logger = logging.getLogger(__name__)

# How a person signs in, as AuthMiddleware names it on ``request.state.via``.
_PERSON_VIA = frozenset({"session", "local_token"})

# The five states an item can be in (the card's words).
AgentListState = Literal["open", "working", "asks", "done", "dropped"]


# --------------------------------------------------------------------- models

class AddItemIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    asked: str = Field("", max_length=20000)
    project_id: str | None = Field(None, max_length=100)
    card_id: str | None = Field(None, max_length=100)
    question_id: str | None = Field(None, max_length=100)


class BulkAddIn(BaseModel):
    items: list[AddItemIn] = Field(..., min_length=1, max_length=50)


class ChangeItemIn(BaseModel):
    state: AgentListState | None = None
    proof: str | None = Field(None, max_length=4000)
    reason: str | None = Field(None, max_length=4000)
    text: str | None = Field(None, min_length=1, max_length=2000)
    position: int | None = Field(None, ge=0, le=1_000_000)
    project_id: str | None = Field(None, max_length=100)
    card_id: str | None = Field(None, max_length=100)
    question_id: str | None = Field(None, max_length=100)
    base_version: int | None = None
    # ``asked`` is deliberately NOT a field: the person's words are written once
    # and never changed after creation. Any caller that sends it is refused
    # (403) by the router, which inspects the raw body, not silently dropped.


class ReorderEntry(BaseModel):
    id: str = Field(..., min_length=1, max_length=100)
    position: int = Field(..., ge=0, le=1_000_000)
    base_version: int


class ReorderIn(BaseModel):
    items: list[ReorderEntry] = Field(..., min_length=1, max_length=50)


# -------------------------------------------------------------------- helpers

def get_store(request: Request) -> AgentListStore:
    store = getattr(request.app.state, "agent_list_store", None)
    if store is None:
        raise RuntimeError("agent_list_store not available")
    return store


def session_user(request: Request) -> CurrentUser | None:
    """The person who signed in (a session, or the host's own token), else None.

    ``request.state.user_id`` alone does not tell: the middleware also sets it
    for an agent's token, to the agent's owner.
    """
    if is_agent_caller(request) or getattr(request.state, "via", None) not in _PERSON_VIA:
        return None
    uid = getattr(request.state, "user_id", None)
    if not uid:
        return None
    return CurrentUser(
        user_id=uid, is_admin=bool(getattr(request.state, "is_admin", False))
    )


async def authorize(request: Request, agent_id: str) -> tuple[str, dict] | JSONResponse:
    """Resolve the caller's right to agent_id's list.

    Returns ``(canonical_id, record)`` on success, or a JSONResponse (404/403)
    to return directly.

    Identity is the agent's OWN sign-in, never a name in the arguments, and a
    configured agent is attributed through its ``registry_canonical_id`` and
    nothing else (``resolve_agent_record``): its name is a slug any user can
    also mint as a registry display name or handle, so resolving by slug or
    handle would hand the list to somebody else's agent.

    - a bound agent token (``request.state.agent_name``): only its OWN agent,
      resolved through the configured entry's canonical id; a path that does not
      name it gets 404, so one agent cannot confirm another exists;
    - an agent with a registry JWT: only its own canonical id (the path must
      equal the token's ``sub``), else 404; a token that is refused here is
      nobody's sign-in and never falls back to the agent's owner;
    - a session: the agent's registry owner or an admin, else 404;
    - an agent that cannot be attributed: 404.
    """
    # The path names a canonical id first: a configured name may be spelled like
    # another agent's id. Only the returned record is used from here on.
    record = await resolve_agent_record(request, agent_id, canonical_first=True)
    if record is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    canonical = record.get("canonical_id")

    # An agent caller (bound local token OR registry JWT): it may reach ONLY its
    # own list. The bound name resolves through the configured canonical id; the
    # registry JWT's sub is the canonical id. Either way the path must name the
    # caller's own canonical id, else 404 (existence hiding).
    bound = agent_bound_name(request)
    jwt_canonical = await _registry_jwt_identity(request)
    if bound or jwt_canonical:
        caller_canonical = None
        if jwt_canonical:
            caller_canonical = jwt_canonical
        elif bound:
            bound_record = await resolve_agent_record(request, bound)
            if bound_record is not None:
                caller_canonical = bound_record.get("canonical_id")
        if caller_canonical is None or caller_canonical != canonical:
            return JSONResponse({"error": "not found"}, status_code=404)
        return (canonical, record)

    user = session_user(request)
    if user is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    if not user.is_admin:
        owner = record.get("user_id") or None
        if owner is None or owner != user.user_id:
            return JSONResponse({"error": "not found"}, status_code=404)
    return (canonical, record)


async def _registry_jwt_identity(request: Request) -> str | None:
    """The canonical id from a verified registry JWT, or None.

    Raises nothing: a bad, inactive or superseded token is treated as "not an
    agent JWT" here and the caller falls through to its session / agent handling
    (the route still refuses an unattributed caller with 404). ``check_agent_identity``
    enforces the active status and the rotation cutoff, so a suspended or
    superseded seat never resolves to an identity.
    """
    from tinyagentos.agent_token_auth import check_agent_identity

    try:
        return await check_agent_identity(request)
    except Exception:  # noqa: BLE001 - 401/403 from a bad token
        return None


def owner_of(record: dict | None) -> str | None:
    """The person who owns the agent (for the event channel), from the registry
    row for EVERY caller, so an agent's own change still reaches its owner and a
    person changing another's agent reaches that owner too. ``None`` when the
    row names no owner.
    """
    if record is None:
        return None
    return record.get("user_id") or None


async def emit_change(request: Request, *, owner_id: str | None, canonical: str,
                      item: dict, what: str) -> None:
    """One event on the person's stream + a best-effort line to taOSmd.

    Neither may raise into the request after the change is committed: a failed
    event still leaves the change durable, so both are best-effort and logged.
    The taOSmd line is handed to a background task (point 8): it can take up to
    ten seconds per item and must not hold the request open.
    """
    if owner_id:
        try:
            await emit_event(request.app.state, SystemEvent(
                kind="agent.list.changed",
                source="todo",
                targets=[f"user:{owner_id}"],
                payload={
                    "agent_id": canonical,
                    "item_id": item["id"],
                    "what": what,
                    "version": item["version"],
                },
            ))
        except Exception:  # noqa: BLE001
            logger.warning("agent list: event emit failed for %s", item.get("id"))

    _post_taosmd_later(request, canonical, item, what)


def _post_taosmd_later(request: Request, canonical: str, item: dict, what: str) -> None:
    """Hand the taOSmd line to a referenced background task (point 8).

    The task is kept referenced on ``app.state._background_tasks`` so the event
    loop cannot garbage-collect it mid-flight, exactly like the other callers'
    fire-and-track tasks.
    """
    import asyncio

    async def _post() -> None:
        try:
            from tinyagentos.turn_ingest import taosmd_base_url

            client = getattr(request.app.state, "http_client", None)
            if client is not None:
                resp = await client.post(
                    f"{taosmd_base_url(request.app.state)}/ingest",
                    json={
                        "text": f"agent list {what}: {item.get('text', '')}",
                        "agent": canonical,
                        "source_id": f"agent-list-{item['id']}-{item['version']}",
                    },
                    timeout=10,
                )
                resp.raise_for_status()
        except Exception:  # noqa: BLE001
            logger.warning("agent list: taosmd line failed for %s", item.get("id"))

    tasks = getattr(request.app.state, "_background_tasks", None)
    try:
        task = asyncio.get_running_loop().create_task(_post())
    except RuntimeError:
        return  # no running loop (should not happen inside a request)
    if tasks is None:
        tasks = set()
        try:
            request.app.state._background_tasks = tasks
        except Exception:  # noqa: BLE001
            tasks = None
    if tasks is not None:
        tasks.add(task)
        task.add_done_callback(tasks.discard)


async def announce_agent_changes(request: Request, canonical: str,
                                 items: list[dict], what: str) -> None:
    """:func:`emit_change` for writes made outside the list routes (the agent's
    tools, an answered question). The owner comes from the agent's own registry
    row. Never raises: the write is already committed.
    """
    try:
        record = await resolve_agent_record(request, canonical, exact=True)
    except Exception:  # noqa: BLE001
        logger.warning("agent list: owner lookup failed for %s", canonical, exc_info=True)
        record = None
    for item in items:
        try:
            await emit_change(request, owner_id=owner_of(record), canonical=canonical,
                              item=item, what=what)
        except Exception:  # noqa: BLE001
            logger.warning("agent list: change effects failed for %s",
                           item.get("id"), exc_info=True)
