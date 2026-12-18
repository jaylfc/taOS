"""Expiry sweep, held-handle explanation, and the use-existing action.

Approving an auth request whose name is already an active agent of another
origin still fails closed and mints nothing. This module tells the operator
that in plain words and, when they ask, refuses the request and then adds
THAT existing agent to a project so the requester is not handed the agent's token.
"""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel

from tinyagentos.agent_registry_store import agent_slug_or_fallback
from tinyagentos.agent_request_duration import (
    _expires_at_from_duration,
    _human_duration,
)
from tinyagentos.auth_context import CurrentUser, current_user


class UseExistingBody(BaseModel):
    """Add the active agent who already holds this request's name to a project.

    ``granted_scopes`` defaults to the scopes the request asked for. The list
    may narrow that set. It may not widen it.
    """

    project_id: Optional[str] = None
    granted_scopes: Optional[list[str]] = None


def _claim_handle(identity_claim: str, framework: str) -> str:
    claim = (identity_claim or "").strip().removeprefix("@").strip()
    return agent_slug_or_fallback(claim or framework or "agent")


async def find_active_holder(registry, identity_claim: str, framework: str):
    """Active agent whose handle matches the claim the way approve looks it up.

    Exact slug first, then the normalised handle, so a raw sigil such as
    ``@taOS-dev`` still matches the slug ``taos-dev``.
    """
    if registry is None or getattr(registry, "_db", None) is None:
        return None
    handle = _claim_handle(identity_claim, framework)
    holder = await registry.get_by_handle(handle, status="active")
    if holder is None:
        holder = await registry.get_by_handle_normalised(handle, status="active")
    return holder


def _display_of(agent: dict, claim: str) -> str:
    display = (agent.get("display_name") or agent.get("handle") or claim or "").strip()
    return display or claim or "that agent"


def explain_held_handle(claim: str, agent: dict) -> str:
    """Plain sentence for a Decision whose name is already an active agent."""
    display = _display_of(agent, claim)
    origin = agent.get("origin")
    if origin not in (None, "external-selfjoin"):
        return (
            f"The name {claim} is already the active agent {display} ({origin}). "
            "Approving cannot create another agent with that name. "
            f"Add {display} to a project, or deny this request."
        )
    return (
        f"The name {claim} is already the active agent {display}. "
        "Approving again would fail. "
        "Add that agent to a project, or deny this request."
    )


def _existing_agent_payload(claim: str, agent: dict) -> dict:
    return {
        "canonical_id": agent.get("canonical_id"),
        "handle": agent.get("handle") or "",
        "display_name": _display_of(agent, claim),
        "origin": agent.get("origin"),
        "explanation": explain_held_handle(claim, agent),
        "actions": ["add_to_project", "deny"],
    }


async def present_auth_requests(request: Request, pending: list[dict]) -> list[dict]:
    """Stamp duration text and, when the name is taken, how to proceed."""
    registry = getattr(request.app.state, "agent_registry", None)
    out: list[dict] = []
    for req in pending:
        row = dict(req)
        row["duration_secs"] = req.get("duration_secs")
        row["human_duration"] = _human_duration(req.get("duration_secs"))
        holder = await find_active_holder(
            registry,
            row.get("identity_claim") or "",
            row.get("framework") or "",
        )
        row["existing_agent"] = (
            _existing_agent_payload(row.get("identity_claim") or "", holder)
            if holder is not None
            else None
        )
        out.append(row)
    return out


async def sweep_agent_requests(request: Request) -> None:
    """Expire stale pending auth and scope requests and archive their bells.

    Safe to call when a store is missing or not yet opened. Archiving is best
    effort, matching approve and deny.
    """
    from tinyagentos.routes.agent_auth_requests import (
        _retire_request_notification,
        _retire_scope_request_notification,
    )

    auth = getattr(request.app.state, "auth_requests", None)
    if auth is not None and getattr(auth, "_db", None) is not None:
        for request_id in await auth.expire_stale():
            await _retire_request_notification(request, request_id)

    scope = getattr(request.app.state, "agent_scope_requests", None)
    if scope is not None and getattr(scope, "_db", None) is not None:
        for request_id in await scope.expire_stale():
            await _retire_scope_request_notification(request, request_id)


async def _assign_existing_under_lock(request, request_id, body, user, store):
    """Validate, refuse the still-pending row, then add the existing agent.

    Called with the per-request approve lock held. ``set_decision`` runs
    before any grant so a concurrent deny or expiry that wins the conditional
    update cannot leave project access behind.
    """
    from tinyagentos.routes.agent_auth_requests import (
        VALID_SCOPES,
        _retire_request_notification,
        add_agent_to_project,
    )

    await sweep_agent_requests(request)
    record = await store.get(request_id)
    if record is None:
        raise HTTPException(status_code=404, detail="request not found")
    if record["status"] != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"request is already {record['status']!r}; cannot assign",
        )

    registry = getattr(request.app.state, "agent_registry", None)
    holder = await find_active_holder(
        registry,
        record.get("identity_claim") or "",
        record.get("framework") or "",
    )
    if holder is None:
        claim = record.get("identity_claim") or "this name"
        raise HTTPException(
            status_code=409,
            detail=(
                f"The name {claim} is not held by an active agent. "
                "Approve the request to create one, or deny it."
            ),
        )

    project_id = (body.project_id or record.get("project_id") or "").strip()
    if not project_id:
        raise HTTPException(
            status_code=400,
            detail="project_id is required to add the existing agent to a project",
        )
    pstore = getattr(request.app.state, "project_store", None)
    if pstore is None or await pstore.get_project(project_id) is None:
        raise HTTPException(status_code=400, detail=f"project {project_id!r} not found")

    requested = list(record.get("requested_scopes") or [])
    granted = list(requested if body.granted_scopes is None else body.granted_scopes)
    if not granted:
        raise HTTPException(status_code=400, detail="granted_scopes must not be empty")
    widened = sorted(set(granted) - set(requested))
    unknown = sorted(set(granted) - VALID_SCOPES)
    if widened or unknown:
        raise HTTPException(
            status_code=400,
            detail=(
                "granted scopes must be a subset of the requested scopes; "
                f"not grantable: {sorted(set(widened) | set(unknown))}"
            ),
        )

    canonical_id = holder["canonical_id"]
    display = _display_of(holder, record.get("identity_claim") or "")
    decided = await store.set_decision(
        request_id,
        "refused",
        decided_by=user.user_id,
        granted_scopes=granted,
    )
    if decided is None:
        raise HTTPException(
            status_code=409,
            detail="request was decided concurrently; check current status",
        )
    try:
        await add_agent_to_project(
            request,
            canonical_id=canonical_id,
            project_id=project_id,
            granted_scopes=granted,
            decided_by=user.user_id,
            reconcile=False,
            expires_at=_expires_at_from_duration(record.get("duration_secs")),
        )
    finally:
        # The row is no longer pending even if the add fails, so the bell
        # must leave the active list.
        await _retire_request_notification(request, request_id)
    return {
        "status": "assigned",
        "canonical_id": canonical_id,
        "project_id": project_id,
        "granted_scopes": granted,
        "request_status": "refused",
        "explanation": (
            f"Added {display} to the project. No new agent was created, and "
            "this request was refused so the requester is not given that agent's token."
        ),
    }


async def use_existing_agent(
    request: Request,
    request_id: str,
    body: UseExistingBody,
    user: CurrentUser = Depends(current_user),
):
    """Add the active agent who already holds this name. Mint nothing.

    The request is refused before any grant is written, so a deny or expiry
    that wins that conditional update leaves no project access behind. The
    external poller is not told the request was accepted and is not given the
    existing agent's token. Approve of a foreign origin stays a 409.
    """
    from tinyagentos.routes.agent_auth_requests import (
        _get_approve_lock,
        _get_auth_requests_store,
    )

    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")

    store = _get_auth_requests_store(request)
    # Same per-request lock as approve, so this action cannot interleave with
    # an approve of the same id. Deny and expiry do not take the lock; the
    # conditional transition before the grant write closes that window.
    lock = _get_approve_lock(request, request_id)
    async with lock:
        try:
            return await _assign_existing_under_lock(
                request, request_id, body, user, store
            )
        finally:
            locks = getattr(request.app.state, "_approve_locks", None)
            if locks is not None:
                locks.pop(request_id, None)


def mount_agent_request_routes(router) -> None:
    """Attach the use-existing route to the auth-request router."""
    router.add_api_route(
        "/api/agents/auth-requests/{request_id}/use-existing",
        use_existing_agent,
        methods=["POST"],
    )
