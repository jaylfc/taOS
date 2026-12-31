"""What the routes and tools of shared folders share: who asks, and the answer when containers do not follow."""
from __future__ import annotations

import logging

from fastapi import Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_context import can_access_agent
from tinyagentos.shared_folder_directory import Member, caller

logger = logging.getLogger(__name__)
BASE = "/api/shared-folders"


def not_found() -> JSONResponse:
    return JSONResponse({"error": "not found"}, status_code=404)


async def devices_follow(request: Request, folder_id: int) -> JSONResponse | None:
    """Bring the containers in line after a change of the folder or its members.

    The change itself stands. None when every container followed; otherwise the
    answer that says so, with the containers that did not, while the controller
    tries again by itself.
    """
    containers = getattr(request.app.state, "share_containers", None)
    if containers is None:
        return None
    try:
        behind = [r for r in await containers.reconcile_folder(folder_id)
                  if r["status"] == "failed"]
    except Exception:  # noqa: BLE001 - said to the caller, the reason is in the log
        logger.exception("shared folder %s: the containers did not follow", folder_id)
        behind = [{"container": None, "error": "see the log of taOS"}]
    if not behind:
        return None
    return JSONResponse({
        "id": folder_id,
        "status": "changed, containers not in line",
        "error": "The change is done, but not every container followed. taOS tries again by itself.",
        "still_attached": [r["container"] for r in behind if r["container"]],
        "reasons": [r.get("error") or "" for r in behind],
    }, status_code=502)


async def member_for(request: Request) -> Member | None:
    """The caller of a route, a skill or a tool: one way to one identity."""
    await request.app.state.shared_folders.bind()
    return await caller(request)


async def who(request: Request) -> Member | None:
    """The caller. An agent that speaks of another agent is treated as nobody."""
    member = await member_for(request)
    named = request.query_params.get("agent_name")
    if member is not None and member.kind == "agent" and named is not None:
        directory = request.app.state.shared_folders.directory
        if await directory.agent_id_for(named) != member.id:
            return None
    return member


async def may_add_agent(request: Request, member: Member | None, ref: str,
                        agent_id: str | None) -> bool:
    """Only somebody who controls an agent puts it into a folder.

    What is checked is *agent_id*, the agent that is added: another agent may have the text *ref* as its name.
    """
    if member is None or member.kind != "person":
        return False
    if agent_id is None:
        return await can_access_agent(request, ref)
    return await can_access_agent(request, agent_id, exact=True)
