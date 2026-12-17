"""Device-link management routes (Settings), owner session only.

  - GET    /api/settings/device-link/identity
  - GET    /api/settings/device-link/peers
  - POST   /api/settings/device-link/bundles   (offer a link bundle)
  - POST   /api/settings/device-link/peers     (redeem a bundle)
  - PATCH  /api/settings/device-link/peers/{peer_did}
  - DELETE /api/settings/device-link/peers/{peer_did}
  - POST   /api/settings/device-link/flush
  - POST   /api/settings/device-link/peers/{peer_did}/revoke
  - GET    /api/settings/device-link/audit
  - POST   /api/settings/device-link/decisions/answer

Every route requires a signed-in owner session (``require_owner_session``):
agent tokens, the host token, registry tokens and device bearers get 403.
A person only ever sees and changes their own links.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tinyagentos.device_link import DeviceLinkAuthError, DeviceLinkStore
from tinyagentos.device_link_bundle import LinkError, create_bundle, redeem_outbound
from tinyagentos.device_link_decisions import UNLOCK_FRESH_SECS
from tinyagentos.device_link_policy import require_owner_session
from tinyagentos.routes.cluster_sso import revoke_node_sessions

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
    answer_enabled: bool | None = None
    excluded_sources: list[str] | None = None


class ForwardAnswerIn(BaseModel):
    """What the person chose. Lock state is never part of the request."""

    origin_did: str = Field(..., min_length=3, max_length=128)
    origin_id: str = Field(..., min_length=1, max_length=128)
    answer: Any = None
    other_value: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)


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
        answer_enabled=body.answer_enabled,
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
    # tsk-fmz7xa: unpairing a node ends every session it vouched for.
    await revoke_node_sessions(request.app, peer_did)
    deleted_rows = await request.app.state.notifications.delete_mirrored_by_origin(peer_did)
    return {"ok": True, "peer_did": peer_did, "deleted_mirrored": deleted_rows}


@settings_router.post("/flush")
async def flush_device_link_outbox(request: Request) -> dict[str, Any]:
    return await get_store(request).flush_now(local_user_id=request.state.user_id)


@settings_router.post("/peers/{peer_did}/revoke")
async def revoke_device_link_peer(request: Request, peer_did: str):
    await _own_peer(request, peer_did)
    await get_store(request).revoke_peer(peer_did)
    # tsk-fmz7xa: unpairing a node ends every session it vouched for.
    await revoke_node_sessions(request.app, peer_did)
    return {"ok": True, "peer_did": peer_did, "status": "revoked"}


@settings_router.get("/audit")
async def list_device_link_audit(request: Request, limit: int = 100):
    store = get_store(request)
    if getattr(request.state, "is_admin", False):
        return {"items": await store.list_audit(limit=limit)}
    own = [p["peer_did"] for p in await store.list_peers(local_user_id=request.state.user_id)]
    return {"items": await store.list_audit(limit=limit, peer_dids=own)}


@settings_router.post("/decisions/answer")
async def forward_mirrored_decision_answer(request: Request, body: ForwardAnswerIn):
    """Sign and forward the person's answer, using THIS controller's own lock state."""
    from tinyagentos.routes.auth import console_lock_snapshot

    store = get_store(request)
    peer = await store.get_peer(body.origin_did)
    if peer is None or peer["local_user_id"] != request.state.user_id:
        raise HTTPException(status_code=404, detail="origin peer not linked")
    locked, lock_session_id, unlocked_at = console_lock_snapshot()
    if locked:
        return JSONResponse({"error": "device_locked"}, status_code=403)
    if time.time() - unlocked_at > UNLOCK_FRESH_SECS:
        return JSONResponse({"error": "stale_lock_state"}, status_code=403)
    try:
        status_code, resp_body = await store.forward_decision_answer(
            origin_did=body.origin_did,
            origin_id=body.origin_id,
            answer=body.answer,
            lock_session_id=lock_session_id,
            unlocked_at_ts=int(unlocked_at),
            other_value=body.other_value,
            note=body.note,
        )
    except DeviceLinkAuthError as exc:
        return JSONResponse({"error": exc.code}, status_code=exc.status_code)
    if status_code == 200 or (status_code == 409 and resp_body.get("error") == "already_answered"):
        notif_store = getattr(request.app.state, "notifications", None)
        if notif_store is not None:
            await notif_store.archive_mirrored_by_origin_item(
                origin_did=body.origin_did,
                origin_id=f"decision:{body.origin_id}",
                user_id=peer["local_user_id"],
            )
    return JSONResponse(resp_body, status_code=status_code)
