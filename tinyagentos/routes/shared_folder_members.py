"""The members of a shared folder, for its owners and admins."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.routes.shared_folders import (
    BASE, devices_follow, may_add_agent, not_found, who,
)
from tinyagentos.shared_folder_directory import MACHINE_OWNER, Member
from tinyagentos.shared_folder_members import LastOwner

router = APIRouter()

_PERMISSIONS = {"view": "view", "read": "view", "change": "change", "readwrite": "change"}


class OwnerRequest(BaseModel):
    username: str


class MemberRequest(BaseModel):
    member_type: str | None = None  # "person" or "agent"
    member_id: str | None = None
    agent_name: str | None = None  # an agent by name, stored by its id
    permission: str = "change"
    subfolder: str = ""
    owner: bool | None = None


def _bad(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


@router.get(BASE + "/{folder_id}/access")
async def list_members(request: Request, folder_id: int,
                       member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if not await mgr.allows(member, folder_id, "manage"):
        return not_found()
    rows = await mgr.members(folder_id)
    containers = getattr(request.app.state, "share_containers", None)
    for row in rows:
        kind, member_id = row["member_type"], row["member_id"]
        live = (await mgr.directory.is_live(Member(kind, member_id))
                and await mgr.member_row(folder_id, kind, member_id) is not None)
        row["status"] = "unknown" if kind == "unknown" else "active" if live else "unavailable"
        row["name"] = await mgr.directory.label(kind, member_id)
        # Amendment 7 / review 2 defect 8: an agent member shows what INCUS has
        # (the device, or why there is none), not what the member is eligible
        # for. Persons and unknowns have no device.
        row["attached"] = None
        row["not_attached_because"] = None
        if kind == "agent" and containers is not None:
            attached, reason = await containers.attachment_state(folder_id, member_id)
            row["attached"] = attached
            row["not_attached_because"] = reason
    return {"members": rows}


@router.post(BASE + "/{folder_id}/access")
async def set_folder_member(request: Request, folder_id: int, body: MemberRequest,
                            member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if not await mgr.allows(member, folder_id, "manage"):
        return not_found()
    kind = "agent" if body.agent_name else body.member_type
    ref = body.agent_name or body.member_id or ""
    if kind == "person":
        found = MACHINE_OWNER if ref == MACHINE_OWNER else mgr.directory.person_id_for(ref)
    elif kind == "agent":
        found = await mgr.directory.agent_id_for(ref)
        # an agent that is a member already may be changed by any owner
        if ((found is None or await mgr.member_row(folder_id, kind, found) is None)
                and not await may_add_agent(request, member, ref, found)):
            return _bad("forbidden", 403)
    else:
        return _bad("member_type is 'person' or 'agent'")
    if found is None:
        return _bad(f"no {kind} '{ref}'")
    permission = _PERMISSIONS.get(body.permission)
    if permission is None:
        return _bad("permission is 'view' or 'change'")
    try:
        await mgr.set_member(folder_id, kind, found, permission, body.subfolder, body.owner)
    except ValueError as exc:
        return _bad(str(exc))
    except LastOwner:
        return _bad("a folder keeps at least one owner", 409)
    return await devices_follow(request, folder_id) or {"status": "granted", "member_type": kind, "member_id": found}


@router.delete(BASE + "/{folder_id}/access/{member_type}/{member_id:path}")
async def remove_folder_member(request: Request, folder_id: int, member_type: str,
                               member_id: str, member: Member | None = Depends(who)):
    mgr = request.app.state.shared_folders
    if not await mgr.allows(member, folder_id, "manage"):
        return not_found()
    try:
        removed = await mgr.remove_member(folder_id, member_type, member_id)
    except LastOwner:
        return _bad("a folder keeps at least one owner", 409)
    if not removed:
        return not_found()
    return await devices_follow(request, folder_id) or {"status": "removed"}


@router.delete(BASE + "/{folder_id}/access/{agent_name}")
async def remove_agent_by_name(request: Request, folder_id: int, agent_name: str,
                               member: Member | None = Depends(who)):
    """The address of beta.65: an agent by name, or an old name nobody matched."""
    mgr = request.app.state.shared_folders
    if not await mgr.allows(member, folder_id, "manage"):
        return not_found()
    agent_id = await mgr.directory.agent_id_for(agent_name)
    if agent_id is None:  # an agent that is stopped or gone can still be taken out
        members = {m["member_id"] for m in await mgr.members(folder_id) if m["member_type"] == "agent"}
        same = members & await mgr.directory.agents_named(agent_name)
        agent_id = same.pop() if len(same) == 1 else None
    removed = bool(agent_id) and await mgr.remove_member(folder_id, "agent", agent_id)
    removed = await mgr.remove_member(folder_id, "unknown", agent_name) or removed
    if not removed:
        return not_found()
    return await devices_follow(request, folder_id) or {"status": "revoked"}


@router.put(BASE + "/{folder_id}/owner")
async def set_folder_owner(request: Request, folder_id: int, body: OwnerRequest,
                           member: Member | None = Depends(who)):
    """Give a folder to one person instead of the owners it has. Administrators only."""
    mgr = request.app.state.shared_folders
    if member is None or not mgr.directory.is_admin(member):
        return _bad("forbidden", 403)
    if not await mgr.allows(member, folder_id, "manage"):
        return not_found()
    person = mgr.directory.person_id_for(body.username)
    if person is None:
        return _bad("user not found", 404)
    await mgr.set_owner(folder_id, person)
    # Review 2, defect 4: the agents of the owners before have no part in the
    # folder any more, so their containers lose the device at once.
    return await devices_follow(request, folder_id) or {"status": "updated", "owner": body.username}
