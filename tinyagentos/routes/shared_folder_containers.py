"""Attach and detach a shared folder inside a container taOS made (N2).

POST and DELETE under a folder's ``containers`` address, for the owner of the
share or an admin (card 6). The work is done by ``app.state.share_containers``,
which finds the container by the taOS record and its own project and asks
``SharedFolderManager.allows`` for every right (bindings 2 and 3). A failed
attach is an error for the caller, never only a line in the log (card 4).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.routes.shared_folders import BASE, not_found, who
from tinyagentos.shared_folder_containers import ShareContainerError
from tinyagentos.shared_folder_directory import Member

router = APIRouter()

# The two skill-exec dispatch entries (shared_folder_attach / detach) live in
# routes/skill_exec.py, which imports the implementations from
# tools/shared_folder_tools: a route module must not change another module's
# dispatch table at import time (lead decision on review 2 of tsk-22mzqu).


async def _member_for(request: Request) -> Member | None:
    """The caller of a skill or tool call, resolved exactly as the route's
    ``who`` does, so the MCP call and the API take one path to one identity."""
    await request.app.state.shared_folders.bind()
    from tinyagentos.shared_folder_directory import caller
    return await caller(request)


class AttachRequest(BaseModel):
    agent: str  # the agent whose container gets the folder, by name or id


def _refused(exc: ShareContainerError) -> JSONResponse:
    return JSONResponse({"error": exc.message}, status_code=exc.code)


@router.post(BASE + "/{folder_id}/containers")
async def attach_folder_to_container(request: Request, folder_id: int,
                                     body: AttachRequest,
                                     member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if not await mgr.allows(member, folder_id, "manage"):
        return not_found()
    try:
        answer = await request.app.state.share_containers.attach(
            member, folder_id, body.agent)
    except ShareContainerError as exc:
        return _refused(exc)
    return answer


@router.delete(BASE + "/{folder_id}/containers/{agent}")
async def detach_folder_from_container(request: Request, folder_id: int,
                                       agent: str,
                                       member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if not await mgr.allows(member, folder_id, "manage"):
        return not_found()
    try:
        return await request.app.state.share_containers.detach(
            member, folder_id, agent)
    except ShareContainerError as exc:
        return _refused(exc)
