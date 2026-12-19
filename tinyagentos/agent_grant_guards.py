"""Preflight, application, and rollback helpers for project-bound grant writes."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, Request

from tinyagentos.agent_request_locks import assignment_lock

logger = logging.getLogger(__name__)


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
    was_member: bool,
) -> None:
    """Undo a failed approve_scope_request attempt without touching unrelated grants."""
    try:
        prior_scopes = {scope for scope, _ in prior_grants}
        for scope in granted_scopes:
            key = (scope, project_id)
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
                await grants_store.revoke_grant(
                    canonical_id, scope, project_id=project_id
                )
                if scope not in prior_scopes:
                    await rel_mgr.revoke_permission(
                        canonical_id, "taos-instance", scope
                    )
    except Exception:
        logger.warning(
            "scope approve: could not roll back grants for %s", canonical_id,
            exc_info=True,
        )
    if was_member or pstore is None or not project_id:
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

    Expired-project-grant rejection is checked before ANY write; if a later
    step fails (or cancellation arrives), this attempt's grants/relationship
    edges/membership are rolled back before the error propagates. Returns the
    set_decision result (None means the request was decided concurrently).
    """
    from tinyagentos.routes.agent_auth_requests import (
        _await_cleanup,
        add_agent_to_project,
    )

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
    was_member = True
    if project_scopes and pstore is not None and validated_project:
        was_member = (
            await pstore.get_member(validated_project, canonical_id) is not None
        )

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
            was_member=was_member,
        )

    async with assignment_lock(request, canonical_id):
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
            result = await store.set_decision(
                req_id,
                "accepted",
                granted_scopes=granted_scopes,
                decided_by=decided_by,
            )
            if result is None:
                raise HTTPException(
                    status_code=409,
                    detail="request was decided concurrently; check current status",
                )
            return result
        except BaseException:
            await _await_cleanup(_rollback())
            raise
