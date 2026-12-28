"""The signed-in owner's side of pairing a small device: what to show in the
dialog, and the answer to it.

GET  /api/devices/pair-requests/active          -- the one request to show now
POST /api/devices/pair-requests/{id}/decision   -- approve or deny it

Registered before the device's own pair routes, so ``active`` is never read as
a request id. Both need a signed-in session of the owner the request is
addressed to; a token of any kind is refused.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.auth_context import CurrentUser
from tinyagentos.device_link_policy import require_owner_session
from tinyagentos.device_pair_requests_store import _live_status
from tinyagentos.device_pairing_qr import (
    SCAN_MAX_FAILURES,
    code_for,
    end_if_certificate_changed,
    pair_ref,
    retire_notifications,
    secure_port,
)
from tinyagentos.middleware.csrf import verify_csrf
from tinyagentos.routes.decisions import AnswerIn, _bind_request, answer_decision
from tinyagentos.routes.device_pair_requests import _admin_user_id
from tinyagentos.routes.device_rights import PAIRING_EXTRAS

router = APIRouter()
_NO_STORE = {"Cache-Control": "no-store"}


class PairDecision(BaseModel):
    approve: bool
    closed: bool = False  # with approve false: the dialog was closed, not Deny


async def _require_owner(request: Request) -> str:
    user_id = await require_owner_session(request)
    if user_id != _admin_user_id(request):
        raise HTTPException(status_code=403, detail="only the owner can pair a device")
    return user_id


@router.get("/api/devices/pair-requests/active")
async def active_pair_request(request: Request):
    """The oldest request waiting for this owner, one at a time, or null."""
    owner = await _require_owner(request)
    store = request.app.state.device_pair_requests
    # No event says "ran out", so this poll retires notifications: while a
    # request is open, and once more after the last one is gone.
    open_now = await store.count_pending() > 0
    retired = True
    if open_now or getattr(request.app.state, "pair_requests_open", True):
        retired = await retire_notifications(request.app.state, owner)
    request.app.state.pair_requests_open = open_now or not retired
    record = await store.dialog_candidate(owner)
    while record and await end_if_certificate_changed(request.app.state, record):
        record = await store.dialog_candidate(owner)
    if record is None:
        return JSONResponse({"request": None}, headers=_NO_STORE)
    scanned = bool(record["scanned_ts"])
    locked = not scanned and record["scan_failures"] >= SCAN_MAX_FAILURES
    code, reason = (None, None) if scanned or locked else code_for(request, record)
    pin = record["pair_method"] == "pin"
    return JSONResponse({"request": {
        "id": record["id"],
        "ref": pair_ref(record["id"]),
        "display_name": record["display_name"],
        "platform": record["platform"],
        "address": record["requester_ip"],
        "verify_code": record["verify_code"],
        "state": "scanned" if scanned else "locked" if locked else "waiting",
        "expires_at": record["expires_at_ts"],
        "pair_method": record["pair_method"],
        "qr_text": None if pin else code,
        "pin": code if pin else None,
        "qr_unavailable_reason": reason,
        "secure_port": None if scanned or locked else secure_port(request),
        "ask_rights": sorted(PAIRING_EXTRAS),
    }}, headers=_NO_STORE)


@router.post("/api/devices/pair-requests/{pair_request_id}/decision",
             dependencies=[Depends(verify_csrf)])
async def decide_pair_request(request: Request, pair_request_id: str, body: PairDecision):
    """Answer the request's Decision: the same code, and so the same refusal of
    an approval before the scan, as answering it in Decisions."""
    owner = await _require_owner(request)
    store = request.app.state.device_pair_requests
    record = await store.get(pair_request_id)
    if record is None or record["dialog_user"] != owner or not record["decision_id"]:
        raise HTTPException(status_code=404, detail="pair request not found")
    if _live_status(record) != "pending" or await end_if_certificate_changed(
        request.app.state, record
    ):
        return JSONResponse({"error": "this request has ended"}, status_code=409)
    # Written with the refusal itself, so only the answer that wins says how.
    request.state.pair_closed = body.closed
    await _bind_request(request)
    answered = await answer_decision(
        record["decision_id"],
        AnswerIn(value="approve" if body.approve else "deny"),
        request,
        CurrentUser(user_id=owner, is_admin=True),
    )
    if isinstance(answered, JSONResponse):
        return answered
    # A device removed or blocked in this moment has taken the row with it.
    row = await store.get(pair_request_id)
    return {"status": row["status"] if row else ("accepted" if body.approve else "denied")}
