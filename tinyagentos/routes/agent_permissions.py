"""Declared per-agent permissions: recorded, not enforced (tsk-yfoaf3, #133).

PUT /api/agents/{name}/declared-permissions  -- record the grants an agent
declares (filesystem / network / clipboard / camera / audio).

The schema lives in ``tinyagentos/agent_permissions.py`` (the module, not this
route module: the two share a name across packages on purpose, so the schema
module stays import-light and the route module stays the only place that talks
to FastAPI). The grants are written to ``agent["permissions"]`` on the config
record and persisted; nothing here decides whether an agent MAY do anything.

RECORDING ONLY. Enforcement is an explicitly later card with its own lead
decision (Jay, 2026-12-09). There is deliberately no enforcement decision
function in this module, and the test suite pins that absence.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from tinyagentos.agent_db import find_agent
from tinyagentos.agent_permissions import validate_permissions
from tinyagentos.auth_context import CurrentUser, current_user, require_agent_owner_or_admin
from tinyagentos.config import save_config_locked

logger = logging.getLogger(__name__)

router = APIRouter()


@router.put("/api/agents/{name}/declared-permissions")
async def update_declared_permissions(
    request: Request,
    name: str,
    body: dict,
    user: CurrentUser = Depends(current_user),
):
    """Record the permissions an agent declares. Recording only, never enforced.

    The body is the raw permissions mapping; it is validated against the
    ``AgentPermissions`` schema and rejected with 400 when a value is out of
    enum or a key is unknown, so a bad declaration is never recorded and
    silently trusted later. The valid grants are persisted on the agent record.
    """
    await require_agent_owner_or_admin(request, user, name)
    config = request.app.state.config
    agent = find_agent(config, name)
    if not agent:
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    try:
        perms = validate_permissions(body)
    except ValidationError as exc:
        return JSONResponse(
            {"error": "invalid permissions declaration", "detail": str(exc)},
            status_code=400,
        )
    agent["permissions"] = perms.to_dict()
    await save_config_locked(config, config.config_path)
    return {"status": "updated", "name": name, "permissions": agent["permissions"]}