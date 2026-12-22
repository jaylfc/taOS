"""Project checks that accept any one of several grant scopes."""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, Request

from tinyagentos.agent_token_auth import (
    PROJECT_SCOPE_MISMATCH_DETAIL,
    check_agent_scope_for_project,
)


async def check_agent_any_scope_for_project(
    request: Request, scopes: tuple[str, ...], project_id: str
) -> Optional[str]:
    """``check_agent_scope_for_project`` where ANY ONE of *scopes* is enough.

    Each scope is checked in full against *project_id*, so a grant of one scope
    on project A never combines with a grant of another on project B. When none
    passes, the project-mismatch refusal wins over "missing scope", so a caller
    that hides other projects behind a 404 keeps doing so.
    """
    refusal: Optional[HTTPException] = None
    for scope in scopes:
        try:
            return await check_agent_scope_for_project(request, scope, project_id)
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            if refusal is None or exc.detail == PROJECT_SCOPE_MISMATCH_DETAIL:
                refusal = exc
    if refusal is None:
        raise ValueError("scopes must not be empty")
    raise refusal


def project_invite_scope_error(scopes: list[str], valid: frozenset[str]) -> Optional[str]:
    """Why a project invite with these scopes must not be made, or None.

    Redeeming a project invite always adds ``project_tasks`` (it makes the agent a
    member), so a read-only invite would hand out write access without saying so.
    """
    unknown = sorted(set(scopes) - valid)
    if unknown:
        return f"unknown scopes: {unknown}; valid: {sorted(valid)}"
    if "project_tasks_read" in scopes and "project_tasks" not in scopes:
        return (
            "a project invite always gives project_tasks (read and write), so it cannot be "
            "read only; approve a permission request for project_tasks_read instead"
        )
    return None
