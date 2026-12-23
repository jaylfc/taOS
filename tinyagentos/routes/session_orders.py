"""Starting and ending coding sessions from a paired device.

``sessions:start`` is in no default set and pairing never gives it. The signed-in
owner ticks the machines for one device here; that is the right, without a
machine there is none. No admin bypass. A device can end sessions, never answer
for the owner: the log and the switch are for a signed-in browser only.
"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from tinyagentos.coding_start.catalogue import HARNESSES, mode_of
from tinyagentos.device_auth import device_scope
from tinyagentos.device_removal import CHANGED, announce
from tinyagentos.device_scopes import SESSIONS_START, effective_scopes
from tinyagentos.routes.coding_collectors import signed_in_person
from tinyagentos.session_orders.desk import Desk, Refused, places_for
from tinyagentos.session_orders.places import settle_all
from tinyagentos.session_orders.store import OVER

router = APIRouter()

ORDERS = "/api/device/v1/session-orders"
_KEY = re.compile(r"[0-9a-f]{32}")
_MAX_BODY = 16 * 1024
_SHOWN = ("id", "place_id", "place_name", "device_name", "tool", "mode", "risky", "state", "error", "pid", "made_at", "others_may_run")
_may_start = device_scope(SESSIONS_START)


def desk(app_state) -> Desk:
    found = getattr(app_state, "session_order_desk", None)
    if found is None:
        found = app_state.session_order_desk = Desk(app_state)
    return found


def _no(exc: Refused) -> JSONResponse:
    return JSONResponse(exc.body, status_code=exc.status)


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not found"}, status_code=404)


async def _typed(request: Request) -> dict | None:
    """Read by hand: the framework's own error would send back the PIN."""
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


def _shown(start: dict) -> dict:
    tool, mode = HARNESSES.get(start["tool"]), mode_of(start["tool"], start["mode"])
    return {**{k: start[k] for k in _SHOWN}, "tool_name": tool.name if tool else start["tool"], "mode_name": mode.name if mode else start["mode"],
            **({"ending": start["ending"]} if "ending" in start else {})}


# -- a device ----------------------------------------------------------------


@router.get("/api/device/v1/session-places")
async def device_places(request: Request, device: dict = Depends(_may_start)):
    store = request.app.state.session_order_store
    ticked = await store.places_of(device["device_id"])
    places = await places_for(request.app.state, device["user_id"])
    starts = await store.list_starts(device["user_id"])
    return {"places": [p for i, p in places.items() if i in ticked],
            "sessions": [_shown(s) for s in starts if s["state"] not in OVER and s["place_id"] in ticked]}


@router.post(ORDERS, status_code=202)
async def device_order(request: Request, device: dict = Depends(_may_start)):
    data = await _typed(request)
    if data is None or not all(isinstance(data.get(k), str) for k in ("place", "kind")):
        return JSONResponse({"error": "not an order"}, status_code=422)
    place, kind, key, pin = data.pop("place"), data.pop("kind"), data.pop("request_key", None), data.pop("pin", None)
    try:
        if kind in ("folders", "make-folder", "tools") and key is None and pin is None:
            return {"id": await desk(request.app.state).ask(device, place, kind, data), "state": "waiting"}
        if (kind != "start" or not isinstance(key, str) or not _KEY.fullmatch(key)
                or not (pin is None or isinstance(pin, str))):
            raise Refused(422, "not an order")
        start = await desk(request.app.state).start(device, place, data, key, pin)
        return {k: start[k] for k in ("id", "state", "error")}
    except Refused as exc:
        return _no(exc)


@router.get(ORDERS + "/{order_id}")
async def device_answer(order_id: str, request: Request, wait: float = 0, device: dict = Depends(_may_start)):
    got = await desk(request.app.state).answer_for(device, order_id, wait if 0 <= wait <= 20 else 0)
    return got if got is not None else _not_found()


class EndIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    run: str | None = None  # without one: all of them


async def _end_all(app_state, user_id: str, among: set[str] | None = None) -> None:
    """Everywhere, also on machines that are not theirs any more. Not where
    nothing was ever set up: that End would wait, and end what starts later."""
    store = app_state.session_order_store
    for place_id in sorted(await store.reached(user_id)):
        if among is None or place_id in among:
            await store.ask_end(user_id, place_id)


async def _end_one(app_state, user_id: str, run: str, ticked: set[str] | None = None) -> bool:
    store = app_state.session_order_store
    start = await store.get(run)
    if start is None or start["user_id"] != user_id or (ticked is not None and start["place_id"] not in ticked):
        return False
    if start["state"] not in OVER:
        await store.ask_end(user_id, start["place_id"], run)
    return True


@router.post("/api/device/v1/session-ends", status_code=202)
async def device_end(body: EndIn, request: Request, device: dict = Depends(_may_start)):
    """Never asks for a PIN: stopping has to be easy. Only on its own machines."""
    store = request.app.state.session_order_store
    ticked = await store.places_of(device["device_id"])
    if body.run is None:
        await _end_all(request.app.state, device["user_id"], ticked)
    elif not await _end_one(request.app.state, device["user_id"], body.run, ticked):
        return _not_found()
    return {"asked": True}


# -- the owner ---------------------------------------------------------------


async def _own(request: Request, device_id: str, user_id: str) -> dict | None:
    device = await request.app.state.device_store.get(device_id)
    return None if device is None or device["revoked"] or device["user_id"] != user_id else device


async def _ticks(app_state, device: dict) -> dict:
    ticked = await app_state.session_order_store.places_of(device["device_id"]) if SESSIONS_START in effective_scopes(device) else set()
    places = await places_for(app_state, device["user_id"])
    return {"device_id": device["device_id"], "places": [{**p, "on": i in ticked} for i, p in places.items()]}


@router.get("/api/devices/{device_id}/session-places")
async def get_places(device_id: str, request: Request, user_id: str = Depends(signed_in_person)):
    device = await _own(request, device_id, user_id)
    return _not_found() if device is None else await _ticks(request.app.state, device)


class PlacesIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    places: list[str] = Field(max_length=200)


async def _set_places(app_state, device_id: str, user_id: str, places: set[str]) -> dict | None:
    # Taking away: the right first. Giving: the machines first.
    if not places:
        await app_state.device_store.change_scope(device_id, SESSIONS_START, False)
    await app_state.session_order_store.set_places(device_id, user_id, places)
    device = await app_state.device_store.change_scope(device_id, SESSIONS_START, bool(places))
    if device is None or device["revoked"]:  # removed meanwhile
        await app_state.session_order_store.forget_device(device_id)
        await settle_all(app_state, user_id=user_id)
        return None
    await settle_all(app_state, user_id=user_id)
    await announce(app_state, user_id, CHANGED, device_id)
    return device


@router.put("/api/devices/{device_id}/session-places")
async def set_places(device_id: str, body: PlacesIn, request: Request, user_id: str = Depends(signed_in_person)):
    if await _own(request, device_id, user_id) is None:
        return _not_found()
    wanted = set(body.places)
    if not wanted <= set(await places_for(request.app.state, user_id)):
        return JSONResponse({"error": "no such machine"}, status_code=422)
    device = await _set_places(request.app.state, device_id, user_id, wanted)
    return _not_found() if device is None else await _ticks(request.app.state, device)


@router.get("/api/session-starts")
async def list_starts(request: Request, user_id: str = Depends(signed_in_person)):
    store = request.app.state.session_order_store
    lines = {line["place_id"] for line in await store.lines(user_id=user_id)}
    # Without a line nobody will tell us any more whether it has ended.
    return {"starts": [{**_shown(s), **({} if s["state"] in OVER or s["place_id"] in lines else {"unreachable": True})}
                       for s in await store.list_starts(user_id)]}


@router.post("/api/session-starts/{run}/end", status_code=202)
async def end_start(run: str, request: Request, user_id: str = Depends(signed_in_person)):
    return {"asked": True} if await _end_one(request.app.state, user_id, run) else _not_found()


@router.post("/api/session-starts/stop-all", status_code=202)
async def stop_all(request: Request, user_id: str = Depends(signed_in_person)):
    """End everything that devices started, and no device may start any more."""
    for device_id in await request.app.state.session_order_store.devices_of(user_id):
        await _set_places(request.app.state, device_id, user_id, set())
    await _end_all(request.app.state, user_id)
    return {"asked": True}
