"""Expiry sweep, held-handle explanation, and the use-existing action.

Approving an auth request whose name is already an active agent of another
origin still fails closed and mints nothing. This module tells the operator
that in plain words and, when they ask, refuses the request and then adds
THAT existing agent to a project so the requester is not handed the agent's token.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel

from tinyagentos.agent_registry_store import agent_slug_or_fallback
from tinyagentos.agent_grant_guards import MEMBER_SCOPES
from tinyagentos.agent_request_locks import approve_lock, assignment_lock, settle_shielded
from tinyagentos.agent_request_duration import (
    _expires_at_from_duration,
    _human_duration,
)
from tinyagentos.auth_context import CurrentUser, current_user

logger = logging.getLogger(__name__)


class UseExistingBody(BaseModel):
    """Add the active agent who already holds this request's name to a project.

    ``granted_scopes`` defaults to the scopes the request asked for. The list
    may narrow that set. It may not widen it. ``canonical_id`` is the active
    agent the operator was shown; the route refuses if the holder of the name
    has changed since the list was rendered. ``renew`` explicitly replaces an
    expired grant bound when the new request carries no duration.
    """

    project_id: Optional[str] = None
    granted_scopes: Optional[list[str]] = None
    canonical_id: str
    renew: bool = False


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


def _supported_reuse(req: dict, holder: dict | None) -> bool:
    """True when /approve can legitimately reuse *holder* for this request.

    An active external-selfjoin identity that proved it owns the request (the
    bearer token it filed with matches its canonical id) may be approved for a
    project-scoped grant: approve reuses that identity and mints a fresh
    token, and ConsentActions lets the operator pick the project. Those
    requests must keep the normal Allow/Deny card instead of being routed to
    HeldHandleCard, whose only actions (add-to-project/deny) would consume the
    request without delivering the token it was filed for.
    """
    if holder is None:
        return False
    if holder.get("origin") not in (None, "external-selfjoin"):
        return False
    from tinyagentos.routes.agent_auth_requests import _PROJECT_SCOPES

    if not (set(req.get("requested_scopes") or []) & _PROJECT_SCOPES):
        return False
    if req.get("proven_canonical_id") != holder.get("canonical_id"):
        return False
    if (req.get("proven_token_iat") or 0) < (holder.get("token_min_iat") or 0):
        return False
    return True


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
            if holder is not None and not _supported_reuse(row, holder)
            else None
        )
        out.append(row)
    return out


from tinyagentos.agent_request_sweep import (  # re-exported for callers/tests
    sweep_agent_requests,
    sweep_auth_requests,
    sweep_scope_requests,
)

__all__ = ["sweep_agent_requests", "sweep_auth_requests", "sweep_scope_requests"]


async def _assign_existing_under_lock(request, request_id, body, user, store):
    """Validate, add the still-pending request's existing agent, then refuse it.

    Called with the per-request approve lock held (and after the caller has
    swept stale rows, so this row is still pending). The project grant is
    written before ``set_decision`` so a failure leaves the request pending
    and retryable instead of consuming it. If the decision update loses a race
    with a concurrent deny, or the add raises after partial writes, the writes
    are undone with the same machinery an approve uses before the error is
    returned.
    """
    from tinyagentos.routes.agent_auth_requests import (
        VALID_SCOPES,
        _await_cleanup,
        _retire_request_notification,
        _undo_lost_approval,
        add_agent_to_project,
    )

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

    canonical_id = holder["canonical_id"]
    if (body.canonical_id or "").strip() != canonical_id:
        raise HTTPException(
            status_code=409,
            detail=(
                "the active agent holding this name changed since the list was "
                "loaded; reload the request and try again"
            ),
        )

    project_id = (body.project_id or "").strip()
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

    display = _display_of(holder, record.get("identity_claim") or "")
    renew = bool(body.renew)
    async with assignment_lock(request, canonical_id):
        expires_at = _expires_at_from_duration(record.get("duration_secs"))
        approval_started_ts = datetime.now(timezone.utc).isoformat()

        # Snapshot the grants/membership before write so a failure or lost decision
        # race can be rolled back without touching grants written by another admin.
        grants_store = getattr(request.app.state, "agent_grants", None)
        prior_grants: set[tuple[str, Optional[str]]] = set()
        prior_grant_expiry: dict[tuple[str, Optional[str]], Optional[str]] = {}
        prior_grant_tier: dict[tuple[str, Optional[str]], str] = {}
        prior_grants_known = False
        if grants_store is not None:
            _snapshot = await grants_store.list_grants(canonical_id)
            prior_grants = {(g["scope"], g.get("project_id")) for g in _snapshot}
            prior_grant_expiry = {
                (g["scope"], g.get("project_id")): g.get("expires_at") for g in _snapshot
            }
            prior_grant_tier = {
                (g["scope"], g.get("project_id")): g.get("tier") or "once"
                for g in _snapshot
            }
            prior_grants_known = True

        needs_member = bool(set(granted) & MEMBER_SCOPES)
        member_before = None
        if pstore is not None and needs_member:
            # Propagate read errors before any write; treating an unreadable
            # membership as absent would skip removal on rollback.
            member_before = await pstore.get_member(project_id, canonical_id)
        added_member = needs_member and member_before is None

        async def _undo_writes() -> None:
            await _undo_lost_approval(
                request,
                record_id=request_id,
                canonical_id=canonical_id,
                created_here=False,
                granted_scopes=granted,
                binding_project=project_id,
                prior_grants=prior_grants,
                prior_grants_known=prior_grants_known,
                prior_grant_expiry=prior_grant_expiry,
                prior_grant_tier=prior_grant_tier,
                renew=renew,
                added_member=added_member,
                prior_lead=None,
                lead_overwritten=False,
                revert_identity=False,
                approval_started_ts=approval_started_ts,
            )

        async def _rollback() -> None:
            try:
                await _undo_writes()
            except Exception:
                logger.warning(
                    "use-existing: rollback after failed assignment failed for %s",
                    request_id,
                    exc_info=True,
                )
            if pstore is not None and member_before is not None:
                try:
                    await pstore.update_member_canvas_flags(
                        project_id,
                        canonical_id,
                        can_read=bool(member_before.get("can_read_canvas")),
                        can_edit=bool(member_before.get("can_edit_canvas")),
                    )
                except Exception:
                    logger.warning(
                        "use-existing: could not restore canvas flags for %s on %s",
                        canonical_id, project_id, exc_info=True,
                    )

        try:
            await add_agent_to_project(
                request,
                canonical_id=canonical_id,
                project_id=project_id,
                granted_scopes=granted,
                decided_by=user.user_id,
                reconcile=False,
                expires_at=expires_at,
                renew=renew,
            )
            if needs_member and pstore is not None:
                if await pstore.get_member(project_id, canonical_id) is None:
                    raise HTTPException(
                        status_code=409,
                        detail="project membership was not created; request left pending for retry",
                    )
        except asyncio.CancelledError:
            await _await_cleanup(_rollback())
            raise
        except Exception:
            # Leave the request pending so the operator can retry (e.g. with
            # renew=true, or after fixing the project/grant state). Undo any grants
            # or membership this call partially wrote before re-raising.
            await _await_cleanup(_rollback())
            raise

        try:
            decided, was_cancelled = await settle_shielded(
                store.set_decision(
                    request_id,
                    "refused",
                    decided_by=user.user_id,
                    granted_scopes=granted,
                )
            )
        except BaseException:
            await _await_cleanup(_rollback())
            raise
        if decided is None:
            await _await_cleanup(_rollback())
            if was_cancelled:
                raise asyncio.CancelledError()
            raise HTTPException(
                status_code=409,
                detail="request was decided concurrently; check current status",
            )
        if was_cancelled:
            # Refusal committed: keep the assignment and propagate cancellation.
            try:
                await _await_cleanup(
                    _retire_request_notification(request, request_id, outcome="refused")
                )
            except Exception:
                logger.warning(
                    "use-existing: could not retire notification for %s",
                    request_id, exc_info=True,
                )
            raise asyncio.CancelledError()

        await _retire_request_notification(request, request_id, outcome="refused")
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

    The request is decided only after the assignment succeeds, and rolled back
    if the decision update loses a race with a deny, so a failed assignment
    leaves the request pending and retryable and a lost race leaves no project
    access behind. The external poller is not told the request was accepted
    and is not given the existing agent's token. Approve of a foreign origin
    stays a 409.
    """
    from tinyagentos.routes.agent_auth_requests import _get_auth_requests_store

    if not user.is_admin:
        raise HTTPException(status_code=403, detail="forbidden")

    store = _get_auth_requests_store(request)
    # Sweep before taking the per-request lock: sweep itself locks each stale
    # row, so calling it while holding this lock would risk lock-order
    # inversion with a concurrent approval of another stale request.
    await sweep_auth_requests(request)
    async with approve_lock(request, request_id):
        return await _assign_existing_under_lock(
            request, request_id, body, user, store
        )


def mount_agent_request_routes(router) -> None:
    """Attach the use-existing route to the auth-request router."""
    router.add_api_route(
        "/api/agents/auth-requests/{request_id}/use-existing",
        use_existing_agent,
        methods=["POST"],
    )
