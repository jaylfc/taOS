"""Device-link management routes (Settings), owner session only.

  - GET    /api/settings/device-link/identity
  - GET    /api/settings/device-link/peers
  - POST   /api/settings/device-link/bundles   (offer a link bundle)
  - POST   /api/settings/device-link/peers     (redeem a bundle)
  - PATCH  /api/settings/device-link/peers/{peer_did}
  - DELETE /api/settings/device-link/peers/{peer_did}
  - POST   /api/settings/device-link/flush

Every route requires a signed-in owner session (``require_owner_session``):
agent tokens, the host token, registry tokens and device bearers get 403.
A person only ever sees and changes their own links.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from tinyagentos.device_link import DeviceLinkStore
from tinyagentos.device_link_bundle import LinkError, create_bundle, redeem_outbound
from tinyagentos.device_link_policy import require_owner_session

logger = logging.getLogger(__name__)

settings_router = APIRouter(
    prefix="/api/settings/device-link",
    tags=["device-link-settings"],
    dependencies=[Depends(require_owner_session)],
)


def get_store(request: Request) -> DeviceLinkStore:
    store = getattr(request.app.state, "device_link", None)
    if store is None:
        raise HTTPException(status_code=503, detail="device-link unavailable")
    return store


class BundleIn(BaseModel):
    base_url: str = Field(..., min_length=8, max_length=512)


class RedeemIn(BaseModel):
    bundle: dict[str, Any]
    my_base_url: str = Field(..., min_length=8, max_length=512)
    name: str = Field(default="", max_length=128)


class PeerPatchIn(BaseModel):
    name: str | None = Field(default=None, max_length=128)
    send_enabled: bool | None = None
    receive_enabled: bool | None = None
    excluded_sources: list[str] | None = None


async def _own_peer(request: Request, peer_did: str) -> dict[str, Any]:
    uid = request.state.user_id
    existing = await get_store(request).get_peer(peer_did)
    if existing is None or existing["local_user_id"] != uid:
        raise HTTPException(status_code=404, detail="peer not found")
    return existing


@settings_router.get("/identity")
async def get_device_link_identity(request: Request):
    return get_store(request).identity()


@settings_router.get("/peers")
async def list_device_link_peers(request: Request):
    return {"peers": await get_store(request).list_peers(local_user_id=request.state.user_id)}


@settings_router.post("/bundles")
async def offer_device_link_bundle(request: Request, body: BundleIn):
    try:
        bundle = await create_bundle(get_store(request), request.state.user_id, body.base_url)
    except LinkError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code)
    return {"bundle": bundle, "expires_in_secs": 600}


@settings_router.post("/peers", status_code=201)
async def redeem_device_link_bundle(request: Request, body: RedeemIn):
    try:
        return await redeem_outbound(
            get_store(request), request.state.user_id, body.bundle, body.my_base_url, body.name
        )
    except LinkError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code)


@settings_router.patch("/peers/{peer_did}")
async def update_device_link_peer(request: Request, peer_did: str, body: PeerPatchIn):
    existing = await _own_peer(request, peer_did)
    updated = await get_store(request).update_peer(
        peer_did,
        name=body.name,
        send_enabled=body.send_enabled,
        receive_enabled=body.receive_enabled,
        excluded_sources=body.excluded_sources,
    )
    if body.receive_enabled is False and existing.get("receive_enabled"):
        await request.app.state.notifications.archive_mirrored_by_origin(
            peer_did, user_id=existing["local_user_id"]
        )
    return updated


@settings_router.delete("/peers/{peer_did}")
async def delete_device_link_peer(request: Request, peer_did: str):
    await _own_peer(request, peer_did)
    await get_store(request).remove_peer(peer_did)
    deleted_rows = await request.app.state.notifications.delete_mirrored_by_origin(peer_did)
    return {"ok": True, "peer_did": peer_did, "deleted_mirrored": deleted_rows}


@settings_router.post("/flush")
async def flush_device_link_outbox(request: Request) -> dict[str, Any]:
    return await get_store(request).flush_now(local_user_id=request.state.user_id)
