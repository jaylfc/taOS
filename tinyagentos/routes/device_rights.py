"""What a paired device may do, as its owner sees and changes it.

Changes come from the signed-in owner only: a session cookie, never the host
token, an agent or a device, and no admin bypass. The device's open event
stream reads the rights again on every poll, so a change applies at once.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.device_scopes import (
    ACTIVITY_READ,
    AGENTS_READ,
    DECISIONS_ANSWER,
    EMBEDDED_NEVER,
    SESSIONS_CONTENT,
    SESSIONS_READ,
    SESSIONS_STEPS,
    TASKS_READ,
    effective_scopes,
)

router = APIRouter()

RIGHTS = (AGENTS_READ, DECISIONS_ANSWER, SESSIONS_READ, SESSIONS_CONTENT, SESSIONS_STEPS, TASKS_READ, ACTIVITY_READ)
# What the person may add on the pairing card itself. The rest is the default. Not SESSIONS_STEPS: that one is
# switched on later, with its own warning.
PAIRING_EXTRAS = frozenset({SESSIONS_READ, SESSIONS_CONTENT, TASKS_READ, ACTIVITY_READ})


async def pairing_extras(request: Request, decision: dict) -> frozenset[str]:
    """The extra rights switched on where a pairing request was approved.

    Empty unless the signed-in person the request was addressed to sent them
    with their answer.
    """
    if (
        getattr(request.state, "via", None) != "session"
        or getattr(request.state, "user_id", None) != decision.get("user_id")
    ):
        return frozenset()
    try:
        asked = (await request.json()).get("device_rights")
        return PAIRING_EXTRAS.intersection(a for a in asked if isinstance(a, str))
    except (ValueError, TypeError, AttributeError):
        return frozenset()


def _signed_in_person(request: Request) -> str:
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="authentication required")
    if getattr(request.state, "via", None) != "session":
        raise HTTPException(status_code=403, detail="a signed-in person is required")
    return user_id


async def _own_device(request: Request, device_id: str, user_id: str) -> dict | None:
    device = await request.app.state.device_store.get(device_id)
    if device is None or device["revoked"] or device["user_id"] != user_id:
        return None
    return device


def _view(device: dict) -> dict:
    held = effective_scopes(device)
    never = EMBEDDED_NEVER if device["platform"] == "embedded" else frozenset()
    return {
        "device_id": device["device_id"],
        "platform": device["platform"],
        "last_seen": device.get("last_seen"),
        "rights": [{"right": r, "on": r in held} for r in RIGHTS if r not in never],
    }


@router.get("/api/devices/{device_id}/rights")
async def get_rights(device_id: str, request: Request, user_id: str = Depends(_signed_in_person)):
    device = await _own_device(request, device_id, user_id)
    if device is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return _view(device)


class RightIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    right: str
    enabled: bool


@router.put("/api/devices/{device_id}/rights")
async def set_right(
    device_id: str, body: RightIn, request: Request, user_id: str = Depends(_signed_in_person)
):
    device = await _own_device(request, device_id, user_id)
    if device is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    if body.right not in {r["right"] for r in _view(device)["rights"]}:
        return JSONResponse({"error": "unknown right for this device"}, status_code=422)
    store = request.app.state.device_store
    changed = await store.change_scope(device_id, body.right, body.enabled)
    if changed is None:  # deleted since it was read
        return JSONResponse({"error": "not found"}, status_code=404)
    await announce(request.app.state, user_id, CHANGED, device_id)
    return _view(changed)
