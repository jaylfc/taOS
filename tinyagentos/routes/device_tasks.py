"""``GET /api/device/v1/tasks`` and the switch for the ``tasks:read`` right.

The right is off for every device until its signed-in owner switches it on.
No admin bypass in either direction.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.device_auth import device_scope
from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.device_scopes import TASKS_READ, effective_scopes
from tinyagentos.device_tasks import BadCursor, list_device_tasks, parse_cursor

router = APIRouter()


@router.get("/api/device/v1/tasks")
async def device_tasks(
    request: Request, next: str | None = None, device: dict = Depends(device_scope(TASKS_READ))
):
    try:
        after = parse_cursor(next) if next is not None else None
    except BadCursor:
        return JSONResponse({"error": "invalid cursor"}, status_code=422)
    return await list_device_tasks(request.app.state, device["user_id"], after)


def _signed_in_person(request: Request) -> str:
    """A session cookie only: not the host token, an agent or a device."""
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="authentication required")
    if getattr(request.state, "via", None) != "session":
        raise HTTPException(status_code=403, detail="a signed-in person is required")
    return user_id


class TasksReadIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    enabled: bool


@router.put("/api/devices/{device_id}/tasks-read")
async def set_tasks_read(
    device_id: str, body: TasksReadIn, request: Request,
    user_id: str = Depends(_signed_in_person),
):
    store = request.app.state.device_store
    device = await store.get(device_id)
    if device is None or device["revoked"] or device["user_id"] != user_id:
        return JSONResponse({"error": "not found"}, status_code=404)
    stored = await store.change_scope(device_id, TASKS_READ, body.enabled)
    if stored is None:  # deleted since it was read
        return JSONResponse({"error": "not found"}, status_code=404)
    await announce(request.app.state, user_id, CHANGED, device_id)
    scopes = sorted(effective_scopes(stored))
    return {"device_id": device_id, "tasks_read": TASKS_READ in scopes, "scopes": scopes}
