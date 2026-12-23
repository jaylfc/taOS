"""The coding sessions list for a device, and the switch for that right.

``sessions:read`` is off for every device until its signed-in owner switches it
on here. No admin bypass in either direction.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.coding_live.agent_sessions import sessions_with_agents
from tinyagentos.coding_live.limits import list_limited
from tinyagentos.device_auth import device_scope
from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.device_scopes import SESSIONS_READ, effective_scopes
from tinyagentos.routes.coding_collectors import signed_in_person
from tinyagentos.routes.device_state import _get_owner_buffer

router = APIRouter()


@router.get("/api/device/v1/coding-sessions")
async def device_coding_sessions(
    request: Request, device: dict = Depends(device_scope(SESSIONS_READ))
):
    owner_id = device["user_id"]
    if (limited := list_limited(request, owner_id)) is not None:
        return limited
    # Taken before the read, so a resume from it repeats rather than misses.
    cursor = _get_owner_buffer(owner_id)["next_id"] - 1
    sessions = await sessions_with_agents(request.app.state, owner_id)
    return {"sessions": sessions, "cursor": str(cursor)}


class SessionsReadIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    enabled: bool


@router.put("/api/devices/{device_id}/sessions-read")
async def set_sessions_read(
    device_id: str, body: SessionsReadIn, request: Request,
    user_id: str = Depends(signed_in_person),
):
    store = request.app.state.device_store
    device = await store.get(device_id)
    if device is None or device["revoked"] or device["user_id"] != user_id:
        return JSONResponse({"error": "not found"}, status_code=404)
    stored = await store.change_scope(device_id, SESSIONS_READ, body.enabled)
    if stored is None:  # deleted since it was read
        return JSONResponse({"error": "not found"}, status_code=404)
    await announce(request.app.state, user_id, CHANGED, device_id)
    scopes = sorted(effective_scopes(stored))
    return {"device_id": device_id, "sessions_read": SESSIONS_READ in scopes, "scopes": scopes}
