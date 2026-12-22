"""A collector asks to send coding sessions; the owner is asked once.

The two routes need no sign-in: asking raises a Decision for the instance
admin, and only the holder of the request's secret learns anything about it.
Approval is a server-owned Decision that a signed-in owner alone can answer.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ConfigDict, Field

from tinyagentos.coding_live import store as live_store
from tinyagentos.decision_events import _close_decision_notification
from tinyagentos.device_pairing_qr import limit_key
from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.rate_limit import MovingWindowLimiter
from tinyagentos.request_sweep import end_card
from tinyagentos.routes.coding_collectors import CollectorIn, _no_port, _pin

logger = logging.getLogger(__name__)
router = APIRouter()

REQUESTS_PATH = "/api/coding-sessions/collector/requests"
KIND = "collector_request"
_SECRET_HEADER = "x-taos-poll-secret"


class AskIn(CollectorIn):
    model_config = ConfigDict(extra="forbid", strict=True)

    poll_secret_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def _now() -> float:
    return live_store._clock()


@router.post(REQUESTS_PATH, status_code=201)
async def ask(body: AskIn, request: Request):
    # imported here: that module imports the decisions routes, which import this one
    from tinyagentos.routes.device_pair_requests import _admin_user_id, _requester_ip

    if (pin := _pin(request)) is None:
        return _no_port()
    owner = _admin_user_id(request)
    decisions = getattr(request.app.state, "decision_store", None)
    if not owner or decisions is None:
        return JSONResponse({"error": "nobody can approve this yet"}, status_code=409)
    limiter = getattr(request.app.state, "collector_request_limiter", None)
    if limiter is None:
        limiter = request.app.state.collector_request_limiter = MovingWindowLimiter(3, 600)
    key = limit_key(_requester_ip(request))
    if not limiter.check(key):
        raise HTTPException(status_code=429, detail="too many requests from this address",
                            headers={"Retry-After": str(limiter.retry_after(key))})
    store = request.app.state.coding_live_store
    address = _requester_ip(request)
    # Asking again from the same place takes the older card away.
    for old in await store.replace_requests(owner, body.machine, address):
        await end_card(request.app.state, old)
    request_id = await store.add_request(
        owner, body.machine, body.poll_secret_sha256, _now(), address)
    if request_id is None:
        return JSONResponse({"error": "too many open requests"}, status_code=429)
    question = f"Show coding sessions from {body.machine} on your devices?"
    for held in await store.list_collectors(owner):
        if held["machine"] == body.machine:
            question += f" This replaces {body.machine}, added on {held['created_at'][:10]}."
    card = await decisions.create(
        from_agent="@taOSc", question=question, type="approve_deny", priority="blocking",
        project_id=None, user_id=owner,
        metadata={"_server_raised": True, "kind": KIND, "collector_request_id": request_id},
        context=(f"Asked from {address or 'an unknown address'}. It sends the machine's name, "
                 "the folder names and the states of your coding sessions. No contents. "
                 "Allow only if you asked for this."),
    )
    made = {"request_id": request_id, "expires_in": 600, **pin}
    # A newer ask can replace this one at any point up to here and below.
    if not await store.set_request_decision(request_id, card["id"]):
        await end_card(request.app.state, card["id"])
        return made
    notifications = getattr(request.app.state, "notifications", None)
    if notifications is not None:
        try:
            await notifications.add(
                title="Coding sessions", message=question, level="warning",
                source="decisions", user_id=owner, data={"decision_id": card["id"]})
        except Exception:
            logger.warning("collector request: notification failed", exc_info=True)
    if await store.request_state(request_id, _now()) != "pending":
        await end_card(request.app.state, card["id"])
        await _close_decision_notification(request, card)
    return made


@router.get(REQUESTS_PATH + "/{request_id}")
async def poll(request_id: str, request: Request):
    store = request.app.state.coding_live_store
    found = await store.read_request(
        request_id, request.headers.get(_SECRET_HEADER, ""), _now())
    if found is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    if found["status"] != "accepted":
        status = "accepted" if found["status"] == "collected" else found["status"]
        return {"status": status}
    if request.url.scheme != "https":
        return JSONResponse({"error": "collect this over https"}, status_code=403)
    if (pin := _pin(request)) is None:
        return _no_port()
    if not await store.claim_request(request_id):
        return {"status": "accepted"}
    owner, machine = found["owner_id"], found["machine"]
    # A machine that is set up again takes the place of its old credential.
    for old in await store.list_collectors(owner):
        if old["machine"] == machine:
            await store.revoke(owner, old["collector_id"])
    made = None
    try:
        made = await store.create_collector(owner, machine)
    finally:
        if made is None:
            await store.unclaim_request(request_id)
    if made is None:
        return JSONResponse({"error": "too many machines"}, status_code=409)
    await store.approve(owner, made["collector_id"])
    await announce(request.app.state, owner, CHANGED, "")
    return {"status": "accepted", "credential": made["credential"], **pin}


async def apply_collector_answer(request: Request, decision: dict, value) -> bool:
    """Side effect of answering the card. True: the card is handled here and
    nothing of it goes to the agent bus."""
    meta = decision.get("metadata") or {}
    if meta.get("kind") != KIND or not meta.get("_server_raised"):
        return False
    try:
        store = request.app.state.coding_live_store
        owner = decision.get("user_id") or ""
        allow = value == "approve"
        machine = await store.answer_request(
            meta.get("collector_request_id", ""), owner, allow, _now())
        if machine and allow:
            # One Allow per name: other cards for it would take its place.
            for old in await store.replace_requests(owner, machine):
                await end_card(request.app.state, old)
            await announce(request.app.state, owner, CHANGED, "")
    except Exception:
        logger.warning("collector request: answer could not be applied", exc_info=True)
    return True
