"""Shared folders over HTTP: the folders and the files in them.

Every route asks ``SharedFolderManager.allows`` (through ``find`` or
``list_for``). A folder the caller has no right to and a folder that does not
exist give the same 404.
"""
from __future__ import annotations

import asyncio
import logging
import os

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from tinyagentos.auth_context import can_access_agent
from tinyagentos.shared_folder_directory import Member, caller
from tinyagentos.shared_folder_files import (
    UploadRefused, list_dir, open_file, receive_upload, split_path,
)
from tinyagentos.shared_folders import FolderNameTaken

router = APIRouter()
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
        "status": "changed, containers not in line",
        "error": "The change is done, but not every container followed. taOS tries again by itself.",
        "still_attached": [r["container"] for r in behind if r["container"]],
        "reasons": [r.get("error") or "" for r in behind],
    }, status_code=502)


async def who(request: Request) -> Member | None:
    """The caller. An agent that speaks of another agent is treated as nobody."""
    await request.app.state.shared_folders.bind()
    member = await caller(request)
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


def _names_another(request: Request, member: Member | None) -> bool:
    return member is None and "agent_name" in request.query_params


class CreateFolderRequest(BaseModel):
    name: str
    description: str = ""
    agents: list[str] | None = None


class UpdateFolderRequest(BaseModel):
    name: str | None = None
    description: str | None = None


def _name_answer(exc: Exception) -> JSONResponse:
    if isinstance(exc, FolderNameTaken):
        return JSONResponse({"error": f"Folder '{exc}' already exists"}, status_code=409)
    return JSONResponse({"error": "Invalid folder name"}, status_code=400)


@router.get(BASE)
async def list_shared_folders(request: Request, agent_name: str | None = None,
                              all: bool = False, member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if _names_another(request, member):
        return not_found()
    folders = await mgr.list_for(member)
    if all:  # an owner or admin looking for what they manage
        seen = {folder["id"] for folder in folders}
        folders += [f for f in await mgr.list_for(member, "manage") if f["id"] not in seen]
        folders.sort(key=lambda folder: folder["name"])
    if agent_name and member is not None and member.kind == "person":
        agent = Member("agent", await mgr.directory.agent_id_for(agent_name) or "")
        theirs = {folder["id"]: folder for folder in await mgr.list_for(agent)}
        # the right shown is the agent's, as the filter asks about the agent
        folders = [theirs[folder["id"]] for folder in folders if folder["id"] in theirs]
    return folders


@router.post(BASE)
async def create_shared_folder(request: Request, body: CreateFolderRequest,
                               member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if member is None or not await mgr.directory.is_live(member):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    agents, owner = [], member.id
    if member.kind == "agent":
        # the folder belongs to the agent's person; the agent works in it
        agents, owner = [member.id], await mgr.directory.person_of(member.id)
        if owner is None:
            return JSONResponse({"error": "forbidden"}, status_code=403)
    for ref in body.agents or []:
        agent_id = await mgr.directory.agent_id_for(ref)
        if agent_id != member.id and not await may_add_agent(request, member, ref, agent_id):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        if agent_id is None:
            return JSONResponse({"error": f"no agent '{ref}'"}, status_code=400)
        agents.append(agent_id)
    try:
        folder_id = await mgr.create_folder(
            body.name, body.description, owner_id=owner,
            agents=list(dict.fromkeys(agents)))
    except (ValueError, FolderNameTaken) as exc:
        return _name_answer(exc)
    # an agent named here works in it at once; a refusal shows in the member list and is tried again
    if agents:
        await devices_follow(request, folder_id)
    return {"id": folder_id, "status": "created"}


@router.get(BASE + "/bin")
async def list_binned_folders(request: Request, member: Member | None = Depends(who)):
    return await request.app.state.shared_folders.list_for(member, "restore")


@router.patch(BASE + "/{folder_id}")
async def update_shared_folder(request: Request, folder_id: int, body: UpdateFolderRequest,
                               member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if not await mgr.allows(member, folder_id, "manage"):
        return not_found()
    try:
        await mgr.rename(folder_id, body.name, body.description)
    except (ValueError, FolderNameTaken) as exc:
        return _name_answer(exc)
    # Review 2, defect 4 (replaces card point 3): the device's path becomes the
    # new name; there is no second link.
    return await devices_follow(request, folder_id) or {"status": "updated"}


@router.delete(BASE + "/{folder_id}")
async def delete_shared_folder(request: Request, folder_id: int,
                               member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if not await mgr.allows(member, folder_id, "manage"):
        return not_found()
    await mgr.delete_folder(folder_id)
    # Review 2, defect 4: a folder in the bin is not mounted anywhere.
    return await devices_follow(request, folder_id) or {"status": "deleted"}


@router.post(BASE + "/{folder_id}/restore")
async def restore_shared_folder(request: Request, folder_id: int,
                                member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if not await mgr.allows(member, folder_id, "restore"):
        return not_found()
    name = await mgr.restore(folder_id)
    # Review 2, defect 4: out of the bin, the devices come back in line.
    return await devices_follow(request, folder_id) or {"status": "restored", "name": name}


@router.get(BASE + "/{ref}/files")
async def list_shared_folder_files(request: Request, ref: str, path: str | None = None,
                                   member: Member | None = Depends(who)):
    """Without ``path``: the files at the top. With it (also empty): folders too."""
    mgr = request.app.state.shared_folders
    folder = await mgr.find(member, ref)
    parts = split_path(path)
    if folder is None or parts is None:
        return not_found()
    try:
        return await asyncio.to_thread(
            list_dir, mgr.folder_path(folder), parts, with_folders=path is not None)
    except OSError:
        return not_found()


class _DescriptorResponse(FileResponse):
    """A FileResponse for an already opened file, closed when it has been sent."""

    def __init__(self, fd: int, info: os.stat_result, filename: str):
        super().__init__(f"/proc/self/fd/{fd}", filename=filename, stat_result=info,
                         media_type=FileResponse(filename, filename=filename).media_type,
                         headers={"X-Content-Type-Options": "nosniff"})
        self._fd = fd

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            os.close(self._fd)


@router.get(BASE + "/{ref}/files/{file_path:path}")
async def get_shared_folder_file(request: Request, ref: str, file_path: str,
                                 member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    folder = await mgr.find(member, ref)
    parts = split_path(file_path)
    if folder is None or not parts:
        return not_found()
    try:
        fd, info = await asyncio.to_thread(open_file, mgr.folder_path(folder), parts)
    except OSError:
        return not_found()
    return _DescriptorResponse(fd, info, parts[-1])


@router.post(BASE + "/{ref}/upload", openapi_extra={"requestBody": {"content": {
    "multipart/form-data": {"schema": {"type": "object", "required": ["file"], "properties": {
        "file": {"type": "string", "format": "binary"}}}}}}})
async def upload_to_shared_folder(request: Request, ref: str, path: str = "",
                                  overwrite: bool = False,
                                  member: Member | None = Depends(who)):
    """The body is read only after the right to write there has been checked."""
    mgr = request.app.state.shared_folders
    folder = await mgr.find(member, ref)
    parts = split_path(path)
    if (folder is None or parts is None
            or not await mgr.allows(member, folder["id"], "change", path)):
        return not_found()
    try:
        name, size = await receive_upload(
            request, mgr.folder_path(folder), parts,
            overwrite=overwrite, safe_name=mgr._safe_label)
    except UploadRefused as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status)
    except OSError:  # a link or a file where a directory was asked for
        return not_found()
    return {"status": "uploaded", "name": name, "size": size}
