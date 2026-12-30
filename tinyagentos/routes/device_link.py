"""Device-link wire routes (controller to controller, same port as the API).

  - POST /api/device-link/v1/notifications
  - POST /api/device-link/v1/notifications/state
  - POST /api/device-link/v1/decisions/answer
  - POST /api/device-link/v1/link/redeem

CSRF-exempt and session-exempt. Authentication is not done here: the router's
``SignedWireRoute`` (tinyagentos/device_link_wire.py) verifies the paired peer
token, envelope signature, domain, recipient, timestamp and nonce before a
handler runs, and puts the verified peer on ``request.state.dl_peer``.
Management routes live in routes/device_link_settings.py.
"""
from __future__ import annotations

import json
import logging
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.device_link import DeviceLinkAuthError
from tinyagentos.device_link_bundle import LinkError, redeem_inbound
from tinyagentos.device_link_wire import SignedWireRoute
from tinyagentos.routes.device_link_settings import get_store, settings_router  # noqa: F401

logger = logging.getLogger(__name__)

wire_router = APIRouter(prefix="/api/device-link/v1", tags=["device-link"], route_class=SignedWireRoute)

MAX_ITEMS = 50
MAX_TITLE = 300
MAX_MESSAGE = 4000
MAX_DATA_JSON = 16000
MAX_AGE_SECS = 7 * 86400
FUTURE_SKEW_SECS = 60


def _clamp_timestamp(raw) -> int:
    now = int(time.time())
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return now
    return int(min(max(float(raw), now - MAX_AGE_SECS), now + FUTURE_SKEW_SECS))


def _clean_data(raw):
    if not isinstance(raw, dict):
        return None
    try:
        return raw if len(json.dumps(raw)) <= MAX_DATA_JSON else None
    except (TypeError, ValueError):
        return None


@wire_router.post("/notifications")
async def receive_mirrored_notifications(request: Request):
    peer = request.state.dl_peer
    payload = request.state.dl_envelope.get("payload")
    if not isinstance(payload, dict):
        return JSONResponse({"error": "invalid_payload"}, status_code=400)
    origin_did = str(payload.get("origin_did") or "")
    if origin_did != peer["peer_did"]:
        return JSONResponse({"error": "origin_mismatch"}, status_code=403)
    items = payload.get("items")
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        return JSONResponse({"error": "invalid_items"}, status_code=400)

    notif_store = request.app.state.notifications
    stored_ids: list[int] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        origin_id = str(item.get("origin_id") or "")[:128]
        if not origin_id:
            continue
        lid = await notif_store.add_mirrored(
            origin_did=origin_did,
            origin_id=origin_id,
            title=str(item.get("title") or "")[:MAX_TITLE],
            message=str(item.get("message") or "")[:MAX_MESSAGE],
            level=str(item.get("level") or "info")[:32],
            source=str(item.get("source") or "system")[:128],
            data=_clean_data(item.get("data")),
            user_id=peer["local_user_id"],
            timestamp=_clamp_timestamp(item.get("timestamp")),
        )
        if lid is not None:
            stored_ids.append(lid)
    return {"ok": True, "stored": len(stored_ids), "ids": stored_ids}


@wire_router.post("/notifications/state")
async def receive_notification_state(request: Request):
    store = get_store(request)
    peer = request.state.dl_peer
    payload = request.state.dl_envelope.get("payload")
    if not isinstance(payload, dict):
        return JSONResponse({"error": "invalid_payload"}, status_code=400)
    origin_did = str(payload.get("origin_did") or "")
    origin_id = str(payload.get("origin_id") or "")
    state = str(payload.get("state") or "")
    rev = payload.get("rev")  # which version of a counted-up entry was read
    rev = rev if isinstance(rev, int) else None
    if not origin_did or not origin_id or state not in ("read", "dismissed", "answered"):
        return JSONResponse({"error": "invalid_state_payload"}, status_code=400)
    # The peer may report state back for an item originated by THIS controller,
    # or push state for an item originated by THAT peer.
    if origin_did not in (store.device_id, peer["peer_did"]):
        return JSONResponse({"error": "origin_mismatch"}, status_code=403)
    if origin_did == store.device_id and not await store.was_sent_to(peer["peer_did"], origin_id):
        # A peer may only report state for items this controller mirrored to it.
        return JSONResponse({"error": "unknown_item"}, status_code=404)

    notif_store = request.app.state.notifications
    applied_state, affected = await notif_store.apply_mirrored_state(
        origin_did=origin_did,
        origin_id=origin_id,
        state=state,
        rev=rev,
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
            rev=rev,
            user_id=peer["local_user_id"],
            exclude_peer_did=peer["peer_did"],
        )

    return {"ok": True, "state": applied_state, "affected": affected}


@wire_router.post("/link/redeem")
async def redeem_link_bundle(request: Request):
    """The one wire route with no paired peer yet: proof is the bootstrap token plus a key signature."""
    store = get_store(request)
    try:
        envelope = await request.json()
    except Exception:
        return JSONResponse({"error": "malformed_json"}, status_code=400)
    try:
        return await redeem_inbound(store, envelope)
    except LinkError as exc:
        return JSONResponse({"error": exc.code}, status_code=exc.status_code)


@wire_router.post("/decisions/answer")
async def receive_device_link_decision_answer(request: Request):
    """Apply a verified, signed decision answer from a paired device.

    The route class has already verified the paired token, signature, domain,
    recipient, timestamp, nonce and the link's answer toggle.
    """
    store = get_store(request)
    peer = request.state.dl_peer
    peer_did = peer["peer_did"]
    payload = request.state.dl_envelope.get("payload")
    payload = payload if isinstance(payload, dict) else {}
    origin_id = payload.get("origin_id") if isinstance(payload.get("origin_id"), str) else ""
    ctx = {"kind": ""}

    async def refuse(code: str, status: int, detail: str = "") -> JSONResponse:
        await store.record_audit(
            answering_did=peer_did, origin_id=origin_id, kind=ctx["kind"], outcome="refused", refusal_code=code,
        )
        return JSONResponse({"error": code, "detail": detail or code}, status_code=status)

    if not store.check_answer_rate_limit(peer_did):
        return await refuse("rate_limited", 429, "too many answer attempts")
    if not payload:
        return await refuse("invalid_payload", 400)
    if payload.get("answering_did") != peer_did:
        return await refuse("sender_mismatch", 403, "answering_did does not match peer")
    if payload.get("origin_did") != store.device_id:
        return await refuse("wrong_origin", 403, "origin_did does not match this controller")
    if not origin_id or len(origin_id) > 128:
        return await refuse("invalid_payload", 400, "origin_id is required")

    decision_store = getattr(request.app.state, "decision_store", None)
    if decision_store is None:
        return JSONResponse({"error": "decisions_unavailable"}, status_code=503)
    existing = await decision_store.get(origin_id)
    meta = existing.get("metadata") if isinstance(existing, dict) else None
    ctx["kind"] = str(meta.get("kind") or "") if isinstance(meta, dict) else ""

    try:
        lock_session_id = await store.check_lock_gate(
            peer_did,
            unlocked=payload.get("unlocked"),
            lock_session_id=payload.get("lock_session_id"),
            unlocked_at_ts=payload.get("unlocked_at_ts"),
        )
    except DeviceLinkAuthError as exc:
        return await refuse(exc.code, exc.status_code, exc.detail)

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
        return await refuse(refusal_code, status_code, str(body.get("detail") or ""))
    await store.advance_lock_session_id(peer_did, lock_session_id)
    await store.record_audit(
        answering_did=peer_did, origin_id=origin_id, kind=ctx["kind"], outcome="accepted", refusal_code=None,
    )
    return JSONResponse(body, status_code=status_code)
