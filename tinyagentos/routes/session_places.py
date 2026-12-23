"""The way between the start orders and the containers they are for.

A place fetches orders with a credential of its own, which opens nothing else.
Its worker fetches that credential for it, signed like the collector's. Owner
and place always come from the credential's line, never from a body.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field

from tinyagentos.coding_live import orders
from tinyagentos.coding_live.containers import end_container, key_fingerprint
from tinyagentos.device_auth import extract_bearer
from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.routes.coding_collector_workers import _ORDER_LIVES, Fetch, _refuse, _worker
from tinyagentos.routes.coding_collectors import _no_port, _pin
from tinyagentos.routes.session_orders import desk
from tinyagentos.session_orders import lines as place_lines, places
from tinyagentos.session_orders.places import is_place, may_have_line, seen, settle, standing

router = APIRouter()

PURPOSE = "session-start"
WAIT_S = 25.0
LOOK_S = 5.0  # so often a waiting poll checks again by itself
_MAX_BODY = 128 * 1024  # a list of 200 folder names
_MAX_RUNNING = 500
_MAX_ENDED = 100
_ID = re.compile(r"[0-9a-f]{32}")


class Supply(Fetch):
    helper_version: str = Field(default="", max_length=32)  # the worker's claim


def _dropped() -> JSONResponse:
    """The one answer after which a place ends sessions by itself. Only for a
    credential whose line is known to be gone."""
    return JSONResponse({"error": "place_dropped"}, status_code=401)


async def _line(request: Request) -> dict | JSONResponse:
    if request.url.scheme != "https":
        return _refuse("only over https", 403)
    token = extract_bearer(request) or ""
    line = await request.app.state.session_order_store.by_credential(token) if token.startswith(place_lines.PREFIX) else "unknown"
    if line == "gone":
        return _dropped()
    return line if isinstance(line, dict) else JSONResponse({"error": "invalid_place_credential"}, status_code=401)


async def _object(request: Request) -> dict | None:
    body = bytearray()
    async for part in request.stream():
        body += part
        if len(body) > _MAX_BODY:
            return None
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


@router.post("/api/session-place/v1/next")
async def next_order(request: Request):
    """The next order for this place, or 204 after a while."""
    line = await _line(request)
    if isinstance(line, JSONResponse):
        return line
    body = await _object(request)
    # The version is the place's own claim. Nothing is decided by it.
    running = body.get("running") if body is not None and {"running"} <= body.keys() <= {"running", "version", "ended"} else None
    if not isinstance(running, list) or len(running) > _MAX_RUNNING or not all(isinstance(r, str) and _ID.fullmatch(r) for r in running):
        return _refuse("the request body is not as expected", 400)
    ended = body.get("ended", [])
    if not isinstance(ended, list) or len(ended) > _MAX_ENDED or not all(
            isinstance(e, dict) and e.keys() == {"id", "why"} and all(isinstance(v, str) for v in e.values()) for e in ended):
        return _refuse("the request body is not as expected", 400)
    state, place_id = request.app.state, line["place_id"]
    store, know, mine = state.session_order_store, seen(state), object()
    know.polls[place_id] = mine
    store.ring(place_id)  # a poll from before this one ends
    until, first = time.monotonic() + WAIT_S, True
    try:
        while True:
            bell = store.bell(place_id)  # before looking, so that nothing is missed
            try:
                if know.polls.get(place_id) is not mine:
                    return _refuse("another poll of this place has begun", 409)
                if not first:  # the credential may have been replaced or dropped
                    line = await _line(request)
                    if isinstance(line, JSONResponse):
                        return line
                now = await settle(state, place_id)
                if now in ("none", "dropped"):
                    return await _line_gone(request)
                if first and ended:  # confirmed to the place by any 200 or 204
                    await store.ended_there(line["user_id"], place_id, {e["id"]: e["why"] for e in ended})
                if not line["stale"]:
                    know.polled[place_id] = places._now()
                if await request.is_disconnected():
                    return Response(status_code=204)  # nobody would get the order
                got = await desk(state).next_order(place_id, line["user_id"], running if first else None,
                                                   starts=now == "open" and not line["stale"], refuse=now == "ending")
                if got is not None:
                    return got
                first = False
                left = until - time.monotonic()
                if left <= 0:
                    return Response(status_code=204)
                try:
                    await asyncio.wait_for(bell.wait(), min(left, LOOK_S))
                except TimeoutError:
                    pass
            finally:
                store.put_away(place_id, bell)
    finally:
        if know.polls.get(place_id) is mine:
            del know.polls[place_id]


@router.post("/api/session-place/v1/answer")
async def answer(request: Request):
    """What came of an order. 404: we know no such order, no use to repeat it."""
    line = await _line(request)
    if isinstance(line, JSONResponse):
        return line
    body = await _object(request)
    if body is None or body.keys() != {"id", "answer"} or not isinstance(body["id"], str) or not isinstance(body["answer"], dict):
        return _refuse("the request body is not as expected", 400)
    if await settle(request.app.state, line["place_id"]) in ("none", "dropped"):
        return await _line_gone(request)
    if not await desk(request.app.state).answered(line["place_id"], line["user_id"], body["id"], body["answer"]):
        return _refuse("no such order", 404)
    return {"ok": True}


async def _line_gone(request: Request) -> Response:
    """What is known about the credential now that its line went away."""
    line = await _line(request)
    return line if isinstance(line, JSONResponse) else Response(status_code=503)


@router.post("/api/cluster/session-place/credential")
async def worker_credential(request: Request):
    """The order to write one container's start credential, or ``unchanged``.

    A NEW one only for a container that a present owner ticked. Renewing asks
    less: also a line that is ending needs a changed certificate, or its End
    orders never arrive."""
    if request.url.scheme != "https":
        return _refuse("collect this over https", 403)
    who = await _worker(request, Supply)
    if isinstance(who, JSONResponse):
        return who
    name, key, body = who
    if (pin := _pin(request)) is None:
        return _no_port()
    state = request.app.state
    records, store = state.app_containers, state.session_order_store
    seen(state).asked[name] = places._now()
    record = await records.get(body.id)
    if record is None or record["node"] != name or not is_place(record) or places.suspended(record, key):
        return _refuse("not a container to serve", 404)
    if not await records.pin_uuid(body.id, body.instance_uuid):
        await records.suspend(body.id, "the instance changed")
        await end_container(state, body.id)
        return _refuse("not a container to serve", 404)
    await settle(state, body.id)
    line = await store.line(body.id)
    pinned = f"{pin['server_cert_fingerprint']}\n{pin['tls_port']}"
    renewal = bool(line and body.file_sha256 and body.file_sha256 in (line["file_sha"], line["prev_file_sha"]))
    if renewal:
        owner = line["user_id"]
        if body.file_sha256 == line["file_sha"] and line["pin"] == pinned \
                and place_lines._clock() - line["issued_at"] < place_lines.RENEW_S:
            return {"unchanged": True}
    else:
        owner = await may_have_line(state, record, key, await store.ticked_on(body.id, record["owner_id"]))
        if not owner:
            return _refuse("not a container to serve", 404)
    # Everything that can fail comes first; the one write is last.
    credential = place_lines.new_credential()
    content = f"{credential}\n{pinned}\n{body.id}\n{owner}\n"
    digest = hashlib.sha256(content.encode()).hexdigest()
    serial = await records.next_serial(body.id)
    record = await records.get(body.id)
    if serial is None or record is None:
        return _refuse("not a container to serve", 404)
    order = orders.signed(orders.ORDER, "order", {
        "purpose": PURPOSE, "worker": name, "pairing": key_fingerprint(key),
        "project": record["project"], "container": record["backend_ref"],
        "uuid": record["instance_uuid"], "uid": record["uid"], "gid": record["gid"],
        "content_sha256": digest, "serial": serial,
        "expires": int(time.time()) + _ORDER_LIVES, "nonce": body.nonce})

    async def still(line: dict, last: bool) -> bool:  # both asked inside the write
        return line["user_id"] == owner and await standing(state, line, set(), last) not in ("dropped", "held")

    async def allowed(devices: set[str]) -> bool:
        now = await records.get(body.id)
        return await state.cluster_pairing.get_signing_key(name) == key and await may_have_line(state, now, key, devices) == owner

    async with records.record_lock:  # not while a name is being re-made
        if renewal:
            outcome = await store.renew_place(body.id, credential=credential, file_sha=digest, pin=pinned, held=body.file_sha256, allowed=still)
        else:
            outcome = await store.issue_place(body.id, owner, worker=name, key_fp=key_fingerprint(key), credential=credential,
                                              file_sha=digest, pin=pinned, allowed=allowed)
    if outcome == "full":
        return _refuse("too many containers", 409)
    if outcome != "issued":
        return _refuse("not a container to serve", 404)
    if not renewal:  # ready once it has polled with this one
        seen(state).polled.pop(body.id, None)
        seen(state).waits[body.id] = places._now()
    await announce(state, owner, CHANGED, "")
    return {**order, "content": content}
