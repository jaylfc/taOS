from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.auth_context import (
    agent_bound_name,
    can_access_agent,
    is_human_admin,
    resolve_agent_owner,
)

logger = logging.getLogger(__name__)

router = APIRouter()

# What a caller may do with one folder, weakest first. CONTROL (delete, give
# and take access) belongs to the folder's owner and to administrators only.
READ, WRITE, CONTROL = 1, 2, 3


class CreateFolderRequest(BaseModel):
    name: str
    description: str = ""
    agents: list[str] | None = None


class GrantAccessRequest(BaseModel):
    agent_name: str
    permission: str = "readwrite"


class SetOwnerRequest(BaseModel):
    username: str


async def _rights(request: Request, folder: dict, access: dict[str, str]) -> int:
    """The caller's rights on *folder*; 0 means it does not exist for them.

    *access* is the folder's ``{agent name: permission}``. An agent token has
    what its own agent was given. A person has what they own, plus what their
    own agents were given. A folder with no recorded owner (made before owners
    were recorded) is under an administrator's control, and people whose agents
    already had access to it keep exactly that access.
    """
    def granted(agent: str) -> int:
        if agent not in access:
            return 0
        return WRITE if access[agent] == "readwrite" else READ

    bound = agent_bound_name(request)
    if bound:
        return granted(bound)
    if is_human_admin(request):
        return CONTROL
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        return 0
    if folder["owner_type"] == "user" and folder["owner_name"] == user_id:
        return CONTROL
    best = 0
    # Configured agents only: a grant left behind by a deleted agent must not
    # pass to whoever registers its name as a handle.
    config = getattr(request.app.state, "config", None)
    for agent in getattr(config, "agents", None) or []:
        name = agent.get("name")
        if granted(name) > best and await resolve_agent_owner(request, name) == user_id:
            best = granted(name)
    return best


async def _require(request: Request, folder: dict | None, needed: int) -> dict:
    """*folder*, or 404 when the caller may not know it exists, 403 when the
    caller may see it but not do this."""
    have = 0
    if folder is not None:
        grants = await request.app.state.shared_folders.access_by_folder()
        have = await _rights(request, folder, grants.get(folder["id"], {}))
    if not have:
        raise HTTPException(status_code=404, detail="Folder not found")
    if have < needed:
        raise HTTPException(status_code=403, detail="forbidden")
    return folder


async def _require_agents(request: Request, names: list[str]) -> None:
    for name in names:
        if not await can_access_agent(request, name):
            raise HTTPException(status_code=403, detail="forbidden")


@router.get("/api/shared-folders")
async def list_shared_folders(request: Request, agent_name: str | None = None):
    bound = agent_bound_name(request)
    if bound and agent_name and agent_name != bound:
        raise HTTPException(status_code=403, detail="forbidden")
    mgr = request.app.state.shared_folders
    grants = await mgr.access_by_folder()
    return [
        folder for folder in await mgr.list_folders(agent_name=agent_name)
        if await _rights(request, folder, grants.get(folder["id"], {}))
    ]


@router.post("/api/shared-folders")
async def create_shared_folder(request: Request, body: CreateFolderRequest):
    mgr = request.app.state.shared_folders
    agents = [name.strip() for name in body.agents or []]
    await _require_agents(request, agents)
    bound = agent_bound_name(request)
    if bound:
        # The folder belongs to the agent's owner; the agent works in it.
        agents = [bound]
    owner = getattr(request.state, "user_id", None) or ""
    try:
        if not is_human_admin(request) and (mgr.storage_dir / mgr._safe_label(body.name)).exists():
            # Also a directory without a record: its files are not the caller's.
            return JSONResponse({"error": f"Folder '{body.name}' already exists"}, status_code=409)
        folder_id = await mgr.create_folder(
            name=body.name,
            description=body.description,
            owner_type="user" if owner else "global",
            owner_name=owner,
            agents=list(dict.fromkeys(agents)),
        )
    except ValueError:
        # _safe_label rejected a traversal name: clean 400, not a 500 + trace.
        return JSONResponse({"error": "Invalid folder name"}, status_code=400)
    except Exception as e:
        if "UNIQUE constraint" in str(e):
            return JSONResponse({"error": f"Folder '{body.name}' already exists"}, status_code=409)
        raise
    return {"id": folder_id, "status": "created"}


@router.delete("/api/shared-folders/{folder_id}")
async def delete_shared_folder(request: Request, folder_id: int):
    mgr = request.app.state.shared_folders
    await _require(request, await mgr.get_folder(folder_id), CONTROL)
    deleted = await mgr.delete_folder(folder_id)
    if not deleted:
        return JSONResponse({"error": "Folder not found"}, status_code=404)
    return {"status": "deleted"}


async def _require_by_name(request: Request, label: str, needed: int) -> None:
    folder = await request.app.state.shared_folders.get_folder_by_name(label)
    if folder is None and is_human_admin(request):
        return  # a directory without a record: the administrator's
    await _require(request, folder, needed)


@router.get("/api/shared-folders/{name}/files")
async def list_shared_folder_files(request: Request, name: str):
    mgr = request.app.state.shared_folders
    try:
        label = mgr._safe_label(name)
    except ValueError:
        return JSONResponse({"error": "Invalid folder name"}, status_code=400)
    await _require_by_name(request, label, READ)
    return mgr.list_files(label)


@router.post("/api/shared-folders/{name}/upload")
async def upload_to_shared_folder(request: Request, name: str, file: UploadFile):
    mgr = request.app.state.shared_folders
    # Both the folder name (URL path) and the upload filename are caller
    # controlled; sanitize each to a contained label so an uploaded file can
    # never be written outside the shared-folder root (path traversal).
    try:
        folder_name = mgr._safe_label(name)
        safe_filename = mgr._safe_label(file.filename or "")
    except ValueError:
        return JSONResponse({"error": "Invalid folder or file name"}, status_code=400)
    await _require_by_name(request, folder_name, WRITE)
    folder_path = mgr.storage_dir / folder_name
    if not folder_path.exists():
        return JSONResponse({"error": f"Folder '{name}' not found"}, status_code=404)
    dest = folder_path / safe_filename
    content = await file.read()
    dest.write_bytes(content)
    return {"status": "uploaded", "name": safe_filename, "size": len(content)}


@router.post("/api/shared-folders/{folder_id}/access")
async def grant_folder_access(request: Request, folder_id: int, body: GrantAccessRequest):
    """Give an agent access: the caller must control the folder and the agent."""
    mgr = request.app.state.shared_folders
    await _require(request, await mgr.get_folder(folder_id), CONTROL)
    agent_name = body.agent_name.strip()
    await _require_agents(request, [agent_name])
    await mgr.grant_access(folder_id, agent_name, body.permission)
    return {"status": "granted"}


@router.delete("/api/shared-folders/{folder_id}/access/{agent_name}")
async def revoke_folder_access(request: Request, folder_id: int, agent_name: str):
    """Take an agent's access away: for whoever controls the folder."""
    mgr = request.app.state.shared_folders
    await _require(request, await mgr.get_folder(folder_id), CONTROL)
    await mgr.revoke_access(folder_id, agent_name)
    return {"status": "revoked"}


@router.put("/api/shared-folders/{folder_id}/owner")
async def set_folder_owner(request: Request, folder_id: int, body: SetOwnerRequest):
    """Record who owns a folder. Administrators only.

    Folders made before owners were recorded have none; this is how their
    person gets them back.
    """
    if not is_human_admin(request):
        raise HTTPException(status_code=403, detail="forbidden")
    mgr = request.app.state.shared_folders
    if await mgr.get_folder(folder_id) is None:
        raise HTTPException(status_code=404, detail="Folder not found")
    person = request.app.state.auth.find_user(body.username)
    if person is None:
        raise HTTPException(status_code=404, detail="user not found")
    await mgr.set_owner(folder_id, person["id"])
    return {"status": "updated", "owner": body.username}
