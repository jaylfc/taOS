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

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from tinyagentos.agent_db import find_agent
from tinyagentos.agent_permissions import validate_permissions
from tinyagentos.auth_context import CurrentUser, current_user, require_agent_owner_or_admin
from tinyagentos.config_agent_field import set_agent_field_durably

logger = logging.getLogger(__name__)

router = APIRouter()


async def _refuse_agent_credentials(request: Request) -> None:
    """The record is what the OWNER grants, not what an agent declares.

    An agent's bound local token acts for its owner elsewhere; on this route
    it must never, or an agent could rewrite the grants recorded about itself.
    Refused exactly as ``_memory_read_target`` in routes/agents.py refuses one.
    Runs as a dependency so it fires BEFORE ``current_user`` (which would
    otherwise 401 an unattributable agent token instead of the explicit 403).
    A registry token alone never gets here: this path is not on the middleware
    allowlist, so AuthMiddleware answers 401.
    """
    if getattr(request.state, "via", None) == "agent_token" or getattr(request.state, "agent_name", None):
        raise HTTPException(status_code=403, detail="forbidden")


@router.put("/api/agents/{name}/declared-permissions", dependencies=[Depends(_refuse_agent_credentials)])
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

    A bound local token is refused with 403 by ``_refuse_agent_credentials``
    before the handler runs (a registry token gets 401 from the middleware),
    so an agent can never rewrite its own record.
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
    recorded = perms.to_dict()
    if not await set_agent_field_durably(
        lambda: request.app.state.config, name, "permissions", recorded
    ):
        return JSONResponse({"error": f"Agent '{name}' not found"}, status_code=404)
    return {"status": "updated", "name": name, "permissions": recorded}
