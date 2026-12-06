"""Device-link routes: wire endpoints and Settings management endpoints.

Wire routes (``wire_router``):
  - POST /api/device-link/v1/notifications
  - POST /api/device-link/v1/notifications/state
  Mounted on the existing controller port (6969), CSRF-exempt and session-exempt,
  authenticated strictly by paired peer token + Ed25519 envelope signature +
  per-endpoint domain separator + replay nonce store.

Settings routes (``settings_router``):
  - GET    /api/settings/device-link/identity
  - GET    /api/settings/device-link/peers
  - POST   /api/settings/device-link/peers
  - PATCH  /api/settings/device-link/peers/{peer_did}
  - DELETE /api/settings/device-link/peers/{peer_did}
  - POST   /api/settings/device-link/flush
  Mounted behind normal session/admin auth + CSRF.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from tinyagentos.device_link import (
    DOMAIN_DECISION_ANSWER,
    DOMAIN_NOTIFICATIONS,
    DOMAIN_NOTIFICATIONS_STATE,
    DeviceLinkAuthError,
    DeviceLinkStore,
)

logger = logging.getLogger(__name__)

wire_router = APIRouter(prefix="/api/device-link/v1", tags=["device-link"])
settings_router = APIRouter(prefix="/api/settings/device-link", tags=["device-link-settings"])


def _get_store(request: Request) -> DeviceLinkStore:
    store = getattr(request.app.state, "device_link", None)
    if store is None:
        raise HTTPException(status_code=503, detail="device-link unavailable")
    return store


def _require_owner(request: Request) -> str:
    uid = getattr(request.state, "user_id", None)
    is_admin = getattr(request.state, "is_admin", False)
    if not uid and not is_admin:
        raise HTTPException(status_code=401, detail="authentication required")
    return str(uid or "admin")


class PeerCreateIn(BaseModel):
    peer_did: str = Field(..., min_length=3, max_length=128)
    name: str = Field(default="", max_length=128)
    base_url: str = Field(..., min_length=8, max_length=512)
    pubkey_pem: str = Field(..., min_length=32, max_length=4096)
    inbound_token: str = Field(..., min_length=8, max_length=512)
    outbound_token: str = Field(..., min_length=8, max_length=512)
    local_user_id: str | None = None
    excluded_sources: list[str] | None = None


class PeerPatchIn(BaseModel):
    name: str | None = None
    send_enabled: bool | None = None
    receive_enabled: bool | None = None
    excluded_sources: list[str] | None = None


class ForwardDecisionAnswerIn(BaseModel):
    origin_did: str = Field(..., min_length=3, max_length=128)
    origin_id: str = Field(..., min_length=1, max_length=128)
    answer: Any
    unlocked: bool = True
    lock_session_id: int = Field(..., ge=1)
    unlocked_at_ts: int
    other_value: str | None = None
    note: str | None = None


# ---------------------------------------------------------------------------
# Wire routes (signed envelopes, same port 6969, CSRF-exempt)
# ---------------------------------------------------------------------------


@wire_router.post("/notifications")
async def receive_mirrored_notifications(request: Request):
    store = _get_store(request)
    try:
        envelope = await request.json()
    except Exception:
        return JSONResponse({"error": "malformed_json"}, status_code=400)
    try:
        peer = await store.verify_inbound(
            auth_header=request.headers.get("authorization", ""),
            envelope=envelope,
            expected_domain=DOMAIN_NOTIFICATIONS,
            require_receive_opt_in=True,
        )
    except DeviceLinkAuthError as exc:
        return JSONResponse({"error": exc.code, "detail": exc.detail}, status_code=exc.status_code)

    payload = envelope.get("payload")
    if not isinstance(payload, dict):
        return JSONResponse({"error": "invalid_payload"}, status_code=400)
    origin_did = str(payload.get("origin_did") or "")
    if origin_did != peer["peer_did"]:
        return JSONResponse({"error": "origin_mismatch"}, status_code=403)
    items = payload.get("items")
    if not isinstance(items, list) or len(items) > 50:
        return JSONResponse({"error": "invalid_items"}, status_code=400)

    notif_store = request.app.state.notifications
    stored_ids: list[int] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        origin_id = str(item.get("origin_id") or "")
        if not origin_id:
            continue
        lid = await notif_store.add_mirrored(
            origin_did=origin_did,
            origin_id=origin_id,
            title=str(item.get("title") or ""),
            message=str(item.get("message") or ""),
            level=str(item.get("level") or "info"),
            source=str(item.get("source") or "system"),
            data=item.get("data") if isinstance(item.get("data"), dict) else None,
            user_id=peer["local_user_id"],
            timestamp=item.get("timestamp"),
        )
        if lid is not None:
            stored_ids.append(lid)

    return {"ok": True, "stored": len(stored_ids), "ids": stored_ids}


@wire_router.post("/notifications/state")
async def receive_notification_state(request: Request):
    store = _get_store(request)
    try:
        envelope = await request.json()
    except Exception:
        return JSONResponse({"error": "malformed_json"}, status_code=400)
    try:
        peer = await store.verify_inbound(
            auth_header=request.headers.get("authorization", ""),
            envelope=envelope,
            expected_domain=DOMAIN_NOTIFICATIONS_STATE,
            require_receive_opt_in=True,
        )
    except DeviceLinkAuthError as exc:
        return JSONResponse({"error": exc.code, "detail": exc.detail}, status_code=exc.status_code)

    payload = envelope.get("payload")
    if not isinstance(payload, dict):
        return JSONResponse({"error": "invalid_payload"}, status_code=400)
    origin_did = str(payload.get("origin_did") or "")
    origin_id = str(payload.get("origin_id") or "")
    state = str(payload.get("state") or "")
    if not origin_did or not origin_id or state not in ("read", "dismissed", "answered"):
        return JSONResponse({"error": "invalid_state_payload"}, status_code=400)
    # Authorize state update against peer relationship: the peer may either
    # report state back for an item originated by THIS controller, or push
    # state for an item originated by THAT peer.
    if origin_did not in (store.device_id, peer["peer_did"]):
        return JSONResponse({"error": "origin_mismatch"}, status_code=403)

    notif_store = request.app.state.notifications
    applied_state, affected = await notif_store.apply_mirrored_state(
        origin_did=origin_did,
        origin_id=origin_id,
        state=state,
        user_id=peer["local_user_id"],
        local_did=store.device_id,
        auth_requests=getattr(request.app.state, "auth_requests", None),
        agent_scope_requests=getattr(request.app.state, "agent_scope_requests", None),
    )

    # If this controller is the origin, fan out the resolved state to all other
    # opted-in peers (excluding the peer that reported it).
    if origin_did == store.device_id and affected > 0 and applied_state in ("read", "dismissed", "answered"):
        await store.enqueue_state_sync(
            origin_did=origin_did,
            origin_id=origin_id,
            state=applied_state,
            user_id=peer["local_user_id"],
            exclude_peer_did=peer["peer_did"],
        )

    return {"ok": True, "state": applied_state, "affected": affected}


@wire_router.post("/decisions/answer")
async def receive_device_link_decision_answer(request: Request):
    """Receive and verify a signed decision answer from a paired device (Card B)."""
    store = _get_store(request)
    try:
        envelope = await request.json()
    except Exception:
        await store.record_audit(
            answering_did="unknown",
            origin_id="",
            outcome="refused",
            refusal_code="malformed_json",
        )
        return JSONResponse({"error": "malformed_json"}, status_code=400)

    raw_payload = envelope.get("payload") if isinstance(envelope, dict) else {}
    hint_did = str(envelope.get("sender_did") or (raw_payload.get("answering_did") if isinstance(raw_payload, dict) else "") or "unknown") if isinstance(envelope, dict) else "unknown"
    hint_origin_id = str(raw_payload.get("origin_id") or "") if isinstance(raw_payload, dict) else ""

    try:
        peer = await store.verify_inbound(
            auth_header=request.headers.get("authorization", ""),
            envelope=envelope,
            expected_domain=DOMAIN_DECISION_ANSWER,
            require_receive_opt_in=False,
        )
    except DeviceLinkAuthError as exc:
        await store.record_audit(
            answering_did=hint_did,
            origin_id=hint_origin_id,
            outcome="refused",
            refusal_code=exc.code,
        )
        return JSONResponse({"error": exc.code, "detail": exc.detail}, status_code=exc.status_code)

    peer_did = peer["peer_did"]
    if not store.check_answer_rate_limit(peer_did):
        await store.record_audit(
            answering_did=peer_did,
            origin_id=hint_origin_id,
            outcome="refused",
            refusal_code="rate_limited",
        )
        return JSONResponse({"error": "rate_limited", "detail": "too many answer attempts"}, status_code=429)

    payload = envelope.get("payload")
    if not isinstance(payload, dict):
        await store.record_audit(
            answering_did=peer_did,
            origin_id="",
            outcome="refused",
            refusal_code="invalid_payload",
        )
        return JSONResponse({"error": "invalid_payload"}, status_code=400)

    origin_did = str(payload.get("origin_did") or "")
    origin_id = str(payload.get("origin_id") or "")
    answering_did = str(payload.get("answering_did") or "")

    if answering_did != peer_did:
        await store.record_audit(
            answering_did=peer_did,
            origin_id=origin_id,
            outcome="refused",
            refusal_code="sender_mismatch",
        )
        return JSONResponse({"error": "sender_mismatch", "detail": "answering_did does not match peer"}, status_code=403)

    if origin_did != store.device_id:
        await store.record_audit(
            answering_did=peer_did,
            origin_id=origin_id,
            outcome="refused",
            refusal_code="wrong_origin",
        )
        return JSONResponse({"error": "wrong_origin", "detail": "origin_did does not match this controller"}, status_code=403)

    if not origin_id:
        await store.record_audit(
            answering_did=peer_did,
            origin_id="",
            outcome="refused",
            refusal_code="invalid_payload",
        )
        return JSONResponse({"error": "invalid_payload", "detail": "origin_id is required"}, status_code=400)

    decision_store = getattr(request.app.state, "decision_store", None)
    if decision_store is None:
        return JSONResponse({"error": "decisions_unavailable"}, status_code=503)

    existing = await decision_store.get(origin_id)
    kind = str(((existing or {}).get("metadata") or {}).get("kind") or "") if isinstance(existing, dict) else ""

    # Verify lock gate before applying the answer.
    try:
        lock_session_id = await store.check_lock_gate(
            peer_did,
            unlocked=payload.get("unlocked"),
            lock_session_id=payload.get("lock_session_id"),
            unlocked_at_ts=payload.get("unlocked_at_ts"),
        )
    except DeviceLinkAuthError as exc:
        await store.record_audit(
            answering_did=peer_did,
            origin_id=origin_id,
            kind=kind,
            outcome="refused",
            refusal_code=exc.code,
        )
        return JSONResponse({"error": exc.code, "detail": exc.detail}, status_code=exc.status_code)

    from tinyagentos.routes.decisions import apply_device_link_decision_answer

    status_code, body, refusal_code = await apply_device_link_decision_answer(
        request,
        peer=peer,
        decision_id=origin_id,
        answer=payload.get("answer"),
        other_value=payload.get("other_value"),
        note=payload.get("note"),
    )
    if refusal_code is not None:
        await store.record_audit(
            answering_did=peer_did,
            origin_id=origin_id,
            kind=kind,
            outcome="refused",
            refusal_code=refusal_code,
        )
        return JSONResponse(body, status_code=status_code)

    await store.advance_lock_session_id(peer_did, lock_session_id)
    await store.record_audit(
        answering_did=peer_did,
        origin_id=origin_id,
        kind=kind,
        outcome="accepted",
        refusal_code=None,
    )
    return JSONResponse(body, status_code=status_code)


# ---------------------------------------------------------------------------
# Settings / admin management routes
# ---------------------------------------------------------------------------


@settings_router.get("/identity")
async def get_device_link_identity(request: Request):
    _require_owner(request)
    store = _get_store(request)
    return store.identity()


@settings_router.get("/peers")
async def list_device_link_peers(request: Request):
    uid = _require_owner(request)
    store = _get_store(request)
    if getattr(request.state, "is_admin", False):
        return {"peers": await store.list_peers()}
    return {"peers": await store.list_peers(local_user_id=uid)}


@settings_router.post("/peers", status_code=201)
async def add_device_link_peer(request: Request, body: PeerCreateIn):
    uid = _require_owner(request)
    store = _get_store(request)
    target_uid = body.local_user_id if (body.local_user_id and getattr(request.state, "is_admin", False)) else uid
    try:
        peer = await store.add_peer(
            peer_did=body.peer_did,
            name=body.name,
            base_url=body.base_url,
            local_user_id=target_uid,
            inbound_token=body.inbound_token,
            outbound_token=body.outbound_token,
            pubkey_pem=body.pubkey_pem,
            excluded_sources=body.excluded_sources,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return peer


@settings_router.patch("/peers/{peer_did}")
async def update_device_link_peer(request: Request, peer_did: str, body: PeerPatchIn):
    uid = _require_owner(request)
    store = _get_store(request)
    existing = await store.get_peer(peer_did)
    if existing is None or (not getattr(request.state, "is_admin", False) and existing["local_user_id"] != uid):
        raise HTTPException(status_code=404, detail="peer not found")
    updated = await store.update_peer(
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
    uid = _require_owner(request)
    store = _get_store(request)
    existing = await store.get_peer(peer_did)
    if existing is None or (not getattr(request.state, "is_admin", False) and existing["local_user_id"] != uid):
        raise HTTPException(status_code=404, detail="peer not found")
    await store.remove_peer(peer_did)
    deleted_rows = await request.app.state.notifications.delete_mirrored_by_origin(peer_did)
    return {"ok": True, "peer_did": peer_did, "deleted_mirrored": deleted_rows}


@settings_router.post("/peers/{peer_did}/revoke")
async def revoke_device_link_peer(request: Request, peer_did: str):
    uid = _require_owner(request)
    store = _get_store(request)
    existing = await store.get_peer(peer_did)
    if existing is None or (not getattr(request.state, "is_admin", False) and existing["local_user_id"] != uid):
        raise HTTPException(status_code=404, detail="peer not found")
    await store.revoke_peer(peer_did)
    return {"ok": True, "peer_did": peer_did, "status": "revoked"}


@settings_router.get("/audit")
async def list_device_link_audit(request: Request, limit: int = 100):
    _require_owner(request)
    store = _get_store(request)
    return {"items": await store.list_audit(limit=limit)}


@settings_router.post("/decisions/answer")
async def forward_mirrored_decision_answer(request: Request, body: ForwardDecisionAnswerIn):
    """Sign and forward a decision answer from this unlocked controller to the origin."""
    uid = _require_owner(request)
    if not body.unlocked:
        return JSONResponse({"error": "device_locked", "detail": "device must be unlocked to answer"}, status_code=403)
    store = _get_store(request)
    peer = await store.get_peer(body.origin_did)
    if peer is None or (not getattr(request.state, "is_admin", False) and peer["local_user_id"] != uid):
        return JSONResponse({"error": "unknown_origin_peer", "detail": "origin peer not linked"}, status_code=404)
    try:
        status_code, resp_body = await store.forward_decision_answer(
            origin_did=body.origin_did,
            origin_id=body.origin_id,
            answer=body.answer,
            unlocked=body.unlocked,
            lock_session_id=body.lock_session_id,
            unlocked_at_ts=body.unlocked_at_ts,
            other_value=body.other_value,
            note=body.note,
        )
    except DeviceLinkAuthError as exc:
        return JSONResponse({"error": exc.code, "detail": exc.detail}, status_code=exc.status_code)

    # Clear the local mirrored decision notification once origin confirms answered
    # (or reports already_answered so stale local cards refresh cleanly).
    if status_code == 200 or (status_code == 409 and resp_body.get("error") == "already_answered"):
        notif_store = getattr(request.app.state, "notifications", None)
        if notif_store is not None:
            await notif_store.archive_mirrored_by_origin_item(
                origin_did=body.origin_did,
                origin_id=f"decision:{body.origin_id}",
                user_id=peer["local_user_id"],
            )
    return JSONResponse(resp_body, status_code=status_code)


@settings_router.post("/flush")
async def flush_device_link_outbox(request: Request) -> dict[str, Any]:
    _require_owner(request)
    store = _get_store(request)
    return await store.flush_now()
