"""Guards for acts that only a person may take.

A per-agent local token authenticates as that agent but carries its owner's
``user_id``, so an ownership check alone lets the agent do as its owner. These
guards close that for approvals and answers. The host local token and signed-in
sessions are unaffected.
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from tinyagentos.auth_context import CurrentUser, current_user, is_agent_token, is_human_admin


def refuse_agent_token(request: Request) -> None:
    """403 for a per-agent local token. Use as a route dependency."""
    if is_agent_token(request):
        raise HTTPException(status_code=403, detail="forbidden")


def person_user(request: Request, user: CurrentUser = Depends(current_user)) -> CurrentUser:
    """``current_user``, refusing agent tokens: for data no grant covers yet."""
    refuse_agent_token(request)
    return user


def require_human_admin(request: Request) -> None:
    """403 unless the caller is an admin, the host token or the owner of a
    single-password install. Never an agent token."""
    if not is_human_admin(request):
        raise HTTPException(status_code=403, detail="forbidden")


async def require_project_owner_or_admin(
    request: Request, user: CurrentUser, project_id: str
) -> None:
    """403 unless *user* is an admin or owns *project_id*.

    Fail closed: a project that does not exist, or a missing store, is
    nobody's but an administrator's.
    """
    if user.is_admin:
        return
    store = getattr(request.app.state, "project_store", None)
    project = await store.get_project(project_id) if store is not None else None
    if project is None or project.get("user_id") != user.user_id:
        raise HTTPException(status_code=403, detail="forbidden: not your project")
