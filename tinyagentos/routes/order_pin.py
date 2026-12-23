"""The owner sets, opens and removes the PIN for risky orders from devices.

A signed-in browser session only: not the host token, an agent or a device.
There is no route here that tells whether a PIN is right.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from tinyagentos.order_pin import tell
from tinyagentos.routes.coding_collectors import signed_in_person

router = APIRouter()

URL = "/api/order-pin"


_NOT_YOU = "If that was not you, change your password."


async def _typed_pin(request: Request) -> str | None:
    """Read by hand: the framework's own error would send back what was typed."""
    body = bytearray()
    async for part in request.stream():
        body += part
        if len(body) > 256:
            return None
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.keys() != {"pin"} or not isinstance(data["pin"], str):
        return None
    return data["pin"]


@router.get(URL)
async def pin_state(request: Request, user_id: str = Depends(signed_in_person)):
    return await request.app.state.order_pin_store.state(user_id)


@router.put(URL)
async def set_pin(request: Request, user_id: str = Depends(signed_in_person)):
    store = request.app.state.order_pin_store
    pin = await _typed_pin(request)
    if pin is None:
        return JSONResponse({"error": "The PIN needs four digits"}, status_code=422)
    try:
        before = await store.set_pin(user_id, pin)
    except ValueError as exc:  # one of two fixed sentences
        return JSONResponse({"error": str(exc)}, status_code=422)
    await tell(request.app.state, user_id, "Device PIN changed" if before else "Device PIN set", _NOT_YOU)
    return await store.state(user_id)


@router.post(URL + "/unlock")
async def unlock_pin(request: Request, user_id: str = Depends(signed_in_person)):
    store = request.app.state.order_pin_store
    if await store.unlock(user_id):
        await tell(request.app.state, user_id, "Device PIN opened again", _NOT_YOU)
    return await store.state(user_id)


@router.delete(URL)
async def remove_pin(request: Request, user_id: str = Depends(signed_in_person)):
    store = request.app.state.order_pin_store
    if await store.remove(user_id):
        await tell(request.app.state, user_id, "Device PIN removed", _NOT_YOU)
    return await store.state(user_id)
