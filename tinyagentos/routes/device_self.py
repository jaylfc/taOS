"""A device removes its own pairing.

DELETE /api/device/v1/self   -- the device's own Bearer key, no body

Only the key's own device: no id is read from the request. It needs no scope,
so a device with none left can still leave.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response

from tinyagentos.device_auth import _on_device_tls_listener, extract_bearer
from tinyagentos.device_removal import remove_device

router = APIRouter()


@router.delete("/api/device/v1/self", status_code=204)
async def remove_self(request: Request):
    store = request.app.state.device_store
    token = extract_bearer(request)
    device = await store.get_by_token(token) if token else None
    if device is None:
        raise HTTPException(status_code=401, detail="invalid device token")
    if device.get("platform") == "embedded" and not _on_device_tls_listener(request):
        raise HTTPException(status_code=403, detail={"error": "device_tls_required"})
    # The same removal as DELETE /api/devices/{id}; open event streams re-check
    # the key on every tick and end.
    await remove_device(request.app.state, device)
    return Response(status_code=204)
