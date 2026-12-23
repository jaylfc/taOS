"""The orders for what a worker's root helper does as root INSIDE a container:
install the program that starts sessions, and tell it where this controller is.

Both are signed under prefixes of their own, so neither can be used as the order
for a credential. The worker says when one is needed. It is not believed further:
an order goes only to a container that a present owner ticked, and not often.
"""
from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from tinyagentos.coding_live import orders
from tinyagentos.coding_live.containers import end_container, key_fingerprint, suspended
from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.routes.coding_collector_workers import _ORDER_LIVES, _UUID, Ask, _refuse, _worker
from tinyagentos.session_orders import places
from tinyagentos.session_orders.places import is_place, may_have_line, seen, settle

router = APIRouter()

SETUP_EVERY_S = 3600.0  # a container can always claim that something is missing in it
AGAIN_S = 600.0  # after one that could not be done, and for an address
_ADDRESS = r"^https://(?:[A-Za-z0-9][A-Za-z0-9.-]{0,252}|\[[0-9A-Fa-f:.]{2,45}\])(?::[0-9]{1,5})?$"
# The helper's words for what a container lacks. Nothing else of it is ever shown.
# "unfinished" is the worker's: the helper itself failed or took too long.
Missing = Literal["systemd", "python3", "openssl", "person", "tuiui", "folders", "user-bus", "service", "transfer", "unfinished"]


class Wanted(Ask):
    id: str = Field(min_length=1, max_length=64)
    instance_uuid: str = Field(pattern=_UUID)
    do: Literal["setup", "address"]
    address: str = Field(pattern=_ADDRESS, max_length=300)


class Result(Ask):
    id: str = Field(min_length=1, max_length=64)
    result: Literal["ok"] | Missing


async def _asked(request: Request, model):
    if request.url.scheme != "https":
        return _refuse("only over https", 403)
    return await _worker(request, model)


@router.post("/api/cluster/session-place/setup")
async def setup_order(request: Request):
    """``setup`` for a container that may have a credential. ``address`` also for one
    that only waits for an End, or the End would never reach it."""
    who = await _asked(request, Wanted)
    if isinstance(who, JSONResponse):
        return who
    name, key, body = who
    state = request.app.state
    records, know = state.app_containers, seen(state)
    know.asked[name] = places._now()
    record = await records.get(body.id)
    if record is None or record["node"] != name or not is_place(record) or suspended(record, key):
        return _refuse("not a container to serve", 404)
    if not await records.pin_uuid(body.id, body.instance_uuid):
        await records.suspend(body.id, "the instance changed")
        await end_container(state, body.id)
        return _refuse("not a container to serve", 404)

    async def allowed(record: dict | None) -> bool:
        if record is None or await state.cluster_pairing.get_signing_key(name) != key:
            return False
        if body.do == "address" and await settle(state, body.id) in ("open", "ending"):
            return True
        return bool(await may_have_line(state, record, key, await state.session_order_store.ticked_on(body.id, record["owner_id"])))

    async with records.record_lock:  # not while a name is being re-made
        if not await allowed(await records.get(body.id)):
            return _refuse("not a container to serve", 404)
        now, what = places._now(), (body.id, body.do)
        pause = SETUP_EVERY_S if body.do == "setup" and body.id not in know.missing else AGAIN_S
        if what in know.setups and now - know.setups[what] < pause:
            return _refuse("this was ordered a short while ago", 429)
        serial = await records.next_serial(body.id)
        record = await records.get(body.id)
        if serial is None or record is None:
            return _refuse("not a container to serve", 404)
        know.setups[what] = now
        return orders.signed(orders.SETUP if body.do == "setup" else orders.ADDRESS, "order", {
            "worker": name, "pairing": key_fingerprint(key), "project": record["project"], "container": record["backend_ref"],
            "uuid": record["instance_uuid"], "uid": record["uid"], "gid": record["gid"], "address": body.address,
            "serial": serial, "expires": int(time.time()) + _ORDER_LIVES, "nonce": body.nonce})


@router.post("/api/cluster/session-place/setup-result")
async def setup_result(request: Request):
    """What came of a setup. Only for the words on the owner's page."""
    who = await _asked(request, Result)
    if isinstance(who, JSONResponse):
        return who
    name, key, body = who
    state = request.app.state
    record, know = await state.app_containers.get(body.id), seen(state)
    if record is None or record["node"] != name or suspended(record, key) or (body.id, "setup") not in know.setups:
        return _refuse("no such setup", 404)
    before = know.missing.pop(body.id, None)
    if body.result != "ok":
        know.missing[body.id] = body.result
    if know.missing.get(body.id) != before and record["owner_id"]:
        await announce(state, record["owner_id"], CHANGED, "")
    return {"ok": True}
