"""Preflight, application, and rollback helpers for project-bound grant writes."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, Request

from tinyagentos.agent_request_locks import assignment_lock, settle_shielded

logger = logging.getLogger(__name__)

# The scopes whose grant makes add_agent_to_project() add/sync a member row.
MEMBER_SCOPES = frozenset({"project_tasks", "canvas_read", "canvas_write"})


def find_expired_project_grants(
    grants: list[dict],
    project_id: str,
    scopes,
    now_dt: Optional[datetime] = None,
) -> list[tuple[str, str]]:
    """Return (scope, expires_at) for already-expired project-bound grants."""
    if not project_id:
        return []
    if now_dt is None:
        now_dt = datetime.now(timezone.utc)
    wanted = set(scopes)
    expired: list[tuple[str, str]] = []
    for g in grants:
        if g.get("project_id") != project_id or g.get("scope") not in wanted:
            continue
        exp = g.get("expires_at")
        if not exp:
            continue
        try:
            if datetime.fromisoformat(exp) <= now_dt:
                expired.append((g["scope"], exp))
        except (TypeError, ValueError):
            continue
    return expired


def reject_expired_project_grants(project_id: str, expired: list[tuple[str, str]]) -> None:
    """Refuse (409) when an unbounded renewal would silently keep a dead grant."""
    if not expired:
        return
    scopes = sorted({scope for scope, _ in expired})
    latest = max(exp for _, exp in expired)
    raise HTTPException(
        status_code=409,
        detail=(
            f"existing grant(s) {scopes} for project {project_id} expired at "
            f"{latest}; pass renew=true to replace the expired grant"
        ),
    )


async def rollback_scope_grant_writes(
    request: Request,
    *,
    grants_store,
    rel_mgr,
    pstore,
    canonical_id: str,
    project_id: Optional[str],
    granted_scopes: list[str],
    prior_grants: dict[tuple[str, Optional[str]], tuple[Optional[str], str]],
    member_before: Optional[dict],
    needs_member: bool,
) -> None:
    """Undo a failed approve_scope_request attempt without touching unrelated grants."""
    prior_scopes = {scope for scope, _ in prior_grants}
    for scope in granted_scopes:
        key = (scope, project_id)
        try:
            if key in prior_grants:
                expires, tier = prior_grants[key]
                await grants_store.add_grant(
                    canonical_id,
                    scope,
                    tier=tier,
                    project_id=project_id,
                    expires_at=expires,
                    renew=True,
                )
            else:
                revoked = await grants_store.revoke_grant(
                    canonical_id, scope, project_id=project_id
                )
                # Keep grant-before-edge order: only drop the permission edge
                # when the grant is actually gone and no other grant needs it.
                if revoked and scope not in prior_scopes:
                    try:
                        await rel_mgr.revoke_permission(
                            canonical_id, "taos-instance", scope
                        )
                    except Exception:
                        logger.warning(
                            "scope approve: could not revoke permission edge for %s",
                            scope, exc_info=True,
                        )
        except Exception:
            logger.warning(
                "scope approve: could not roll back grant %s for %s",
                scope, canonical_id, exc_info=True,
            )
    if not needs_member or pstore is None or not project_id:
        return
    if member_before is not None:
        # Existing member: restore only the canvas flags this attempt flipped.
        try:
            await pstore.update_member_canvas_flags(
                project_id,
                canonical_id,
                can_read=bool(member_before.get("can_read_canvas")),
                can_edit=bool(member_before.get("can_edit_canvas")),
            )
        except Exception:
            logger.warning(
                "scope approve: could not restore canvas flags for %s on %s",
                canonical_id, project_id, exc_info=True,
            )
        return
    try:
        from tinyagentos.routes.agent_auth_requests import _PROJECT_SCOPES

        live = await grants_store.list_grants(canonical_id)
        if any(
            g.get("project_id") == project_id and g.get("scope") in _PROJECT_SCOPES
            for g in live
        ):
            return
        await pstore.remove_member(project_id, canonical_id)
        from tinyagentos.projects.a2a import ensure_a2a_channel

        await ensure_a2a_channel(
            request.app.state.chat_channels,
            pstore,
            project_id,
            config=getattr(request.app.state, "config", None),
            agent_registry=getattr(request.app.state, "agent_registry", None),
        )
    except Exception:
        logger.warning(
            "scope approve: could not roll back membership for %s on %s",
            canonical_id, project_id, exc_info=True,
        )


async def apply_scope_grant_request(
    request: Request,
    *,
    store,
    req_id: str,
    canonical_id: str,
    granted_scopes: list[str],
    project_scopes: list[str],
    other_scopes: list[str],
    validated_project: Optional[str],
    expires_at: Optional[str],
    renew: bool,
    decided_by: str,
    grants_store,
    rel_mgr,
) -> Optional[dict]:
    """Write an approved scope request's grants then record its decision.

    Preflight, snapshots, writes and rollback all run under the per-identity
    assignment lock. Expired-project-grant rejection happens before ANY write;
    if a later step fails (or a cancellation arrives during the decision
    commit), this attempt's grants/edges/membership are rolled back only when
    acceptance did not commit.
    """
    from tinyagentos.routes.agent_auth_requests import (
        _await_cleanup,
        add_agent_to_project,
    )

    async with assignment_lock(request, canonical_id):
        if project_scopes and expires_at is None and not renew:
            reject_expired_project_grants(
                validated_project or "",
                find_expired_project_grants(
                    await grants_store.list_grants(canonical_id),
                    validated_project or "",
                    project_scopes,
                ),
            )

        prior_snapshot = await grants_store.list_grants(canonical_id)
        prior_grants = {
            (g["scope"], g.get("project_id")): (
                g.get("expires_at"),
                g.get("tier") or "once",
            )
            for g in prior_snapshot
        }
        pstore = getattr(request.app.state, "project_store", None)
        needs_member = bool(set(granted_scopes) & MEMBER_SCOPES)
        member_before = None
        if needs_member and pstore is not None and validated_project:
            # Propagate a read error before any write: treating an unreadable
            # membership as absent would make rollback skip removal.
            member_before = await pstore.get_member(validated_project, canonical_id)

        async def _rollback() -> None:
            await rollback_scope_grant_writes(
                request,
                grants_store=grants_store,
                rel_mgr=rel_mgr,
                pstore=pstore,
                canonical_id=canonical_id,
                project_id=validated_project,
                granted_scopes=granted_scopes,
                prior_grants=prior_grants,
                member_before=member_before,
                needs_member=needs_member,
            )

        try:
            for scope in other_scopes:
                await grants_store.add_grant(
                    canonical_id,
                    scope,
                    tier="once",
                    project_id=validated_project,
                    expires_at=expires_at,
                    renew=renew,
                )
                await rel_mgr.set_permission(canonical_id, "taos-instance", scope)
            if project_scopes:
                await add_agent_to_project(
                    request,
                    canonical_id=canonical_id,
                    project_id=validated_project,
                    granted_scopes=project_scopes,
                    decided_by=decided_by,
                    expires_at=expires_at,
                    renew=renew,
                )
        except BaseException:
            await _await_cleanup(_rollback())
            raise

        try:
            result, was_cancelled = await settle_shielded(
                store.set_decision(
                    req_id,
                    "accepted",
                    granted_scopes=granted_scopes,
                    decided_by=decided_by,
                )
            )
        except BaseException:
            await _await_cleanup(_rollback())
            raise
        if result is None:
            await _await_cleanup(_rollback())
            if was_cancelled:
                raise asyncio.CancelledError()
            raise HTTPException(
                status_code=409,
                detail="request was decided concurrently; check current status",
            )
        if was_cancelled:
            # Acceptance committed: keep the grants and propagate cancellation.
            raise asyncio.CancelledError()
        return result
