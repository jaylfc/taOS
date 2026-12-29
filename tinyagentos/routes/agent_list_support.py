"""Shared models, auth helpers and change notifications for the agent list
routes (tsk-gs5qe4).

Kept separate from :mod:`tinyagentos.routes.agent_lists` so the router module
stays under the project's 300-line file rule. The helpers here are the single
place the agent-list routes resolve identity, fence rights, and emit the change
event, so the router module holds only the handlers.

Identity is the agent's OWN sign-in, never a name in the arguments: a bound
local token (``request.state.agent_name``) or a session that owns the agent,
resolved through the agent registry (``resolve_agent_owner``).
"""

from __future__ import annotations

import logging

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tinyagentos.auth_context import (
    CurrentUser,
    agent_bound_name,
    resolve_agent_owner,
)
from tinyagentos.events import SystemEvent, emit_event
from tinyagentos.todo.agent_list_store import AgentListStore

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------- models

class AddItemIn(BaseModel):
    text: str = Field(..., min_length=1)
    asked: str = ""
    project_id: str | None = None
    card_id: str | None = None
    question_id: str | None = None


class BulkAddIn(BaseModel):
    items: list[AddItemIn]


class ChangeItemIn(BaseModel):
    state: str | None = None
    proof: str | None = None
    reason: str | None = None
    position: int | None = None
    project_id: str | None = None
    card_id: str | None = None
    question_id: str | None = None
    base_version: int | None = None
    # ``asked`` is deliberately NOT a field: the person's words are written once
    # and never changed after creation. An agent that sends it is refused (403)
    # by the router, which inspects the raw body, not silently dropped.


class ReorderEntry(BaseModel):
    id: str
    position: int


class ReorderIn(BaseModel):
    items: list[ReorderEntry]


# -------------------------------------------------------------------- helpers

def get_store(request: Request) -> AgentListStore:
    store = getattr(request.app.state, "agent_list_store", None)
    if store is None:
        raise RuntimeError("agent_list_store not available")
    return store


def session_user(request: Request) -> CurrentUser | None:
    """The session user, or None for an agent-token / unauthenticated caller."""
    uid = getattr(request.state, "user_id", None)
    if not uid:
        return None
    return CurrentUser(
        user_id=uid, is_admin=bool(getattr(request.state, "is_admin", False))
    )


async def resolve_canonical_id(request: Request, agent_id: str) -> str | None:
    """Resolve the path agent id to its registry canonical id, or None.

    Tries the registry lookups in the order an agent identity is spelled: the
    canonical id itself, then a handle, then a slug. Returning None means the
    agent cannot be attributed, which callers treat as 404 (existence hiding),
    never as free-for-all.
    """
    if not agent_id:
        return None
    registry = getattr(request.app.state, "agent_registry", None)
    if registry is None:
        return None
    try:
        record = await registry.get(agent_id)
        if record is not None:
            return record.get("canonical_id")
        record = await registry.get_by_handle(agent_id)
        if record is not None:
            return record.get("canonical_id")
        record = await registry.get_by_slug(agent_id)
        if record is not None:
            return record.get("canonical_id")
    except RuntimeError:
        return None
    return None


async def authorize(request: Request, agent_id: str) -> str | JSONResponse:
    """Resolve the caller's right to agent_id's list. Returns the canonical id
    on success, or a JSONResponse (404/403) to return directly.

    - a bound agent token: only its own agent, else 404 so one agent cannot
      confirm another exists;
    - a session: the agent's registry owner or an admin, else 404;
    - an agent that cannot be attributed: 404.
    """
    canonical = await resolve_canonical_id(request, agent_id)
    if canonical is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    bound = agent_bound_name(request)
    if bound:
        # An agent's own token: fence to its own list. The bound name is the
        # agent's name; compare on the canonical id it resolves to.
        bound_canonical = await resolve_canonical_id(request, bound)
        if bound_canonical != canonical:
            return JSONResponse({"error": "not found"}, status_code=404)
        return canonical

    user = session_user(request)
    if user is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    if not user.is_admin:
        owner = await resolve_agent_owner(request, canonical)
        if owner is None or owner != user.user_id:
            return JSONResponse({"error": "not found"}, status_code=404)
    return canonical


def is_agent_caller(request: Request) -> bool:
    """True when the caller is an agent (bound token), not a person."""
    return bool(agent_bound_name(request))


def owner_of(request: Request, canonical: str) -> str | None:
    """The person who owns the agent (for the event channel), or None."""
    user = session_user(request)
    if user is not None:
        return user.user_id
    return None


async def emit_change(request: Request, *, owner_id: str, canonical: str,
                      item: dict, what: str) -> None:
    """One event on the person's stream + a best-effort line to taOSmd.

    Neither may raise into the request after the change is committed: a failed
    event still leaves the change durable, so both are best-effort and logged.
    """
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

    try:
        from tinyagentos.turn_ingest import taosmd_base_url

        client = getattr(request.app.state, "http_client", None)
        if client is not None:
            await client.post(
                f"{taosmd_base_url(request.app.state)}/ingest",
                json={
                    "text": f"agent list {what}: {item.get('text', '')}",
                    "agent": canonical,
                    "source_id": f"agent-list-{item['id']}-{item['version']}",
                },
                timeout=10,
            )
    except Exception:  # noqa: BLE001
        logger.warning("agent list: taosmd line failed for %s", item.get("id"))