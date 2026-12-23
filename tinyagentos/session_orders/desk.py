"""Takes the requests of devices and hands signed orders to the places.

Requests wait in memory only: they are worth nothing after a minute, and a list
of folders is neither stored nor logged. After a restart of the controller a
start that was handed out reads "unknown" and is never given out again.

Where places come from is not decided here. ``app.state.session_places`` has
``for_owner(user_id) -> [{"id", "name", "state"}]``; while it is missing there are none.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field

from tinyagentos.coding_start.catalogue import HARNESSES, mode_of
from tinyagentos.coding_start.orders import PREFIX, PURPOSE, NotAccepted, check_choices
from tinyagentos.device_scopes import SESSIONS_START, effective_scopes
from tinyagentos.hub import identity
from tinyagentos.order_pin import check_for, tell
from tinyagentos.rate_limit import MovingWindowLimiter
from tinyagentos.session_orders.store import WAITING_S

OPEN_PER_PLACE = 3
LISTS, LISTS_S = 180, 600.0
AGAIN_S = 15.0  # an unconfirmed End is sent again
_KEEP_S = 120.0  # an answer waits so long for its device
_TRUST = ("known", "new", "ask", "computer")
_STARTED = ("started", "at-computer", "failed", "refused", "unknown")
_now = time.monotonic  # both replaced in tests
_wall = time.time


# Shown on the device as they are. Programs go by the ``state`` beside them.
_LOOK_THERE = "it cannot be used yet, taOS says why under Cluster, Devices"
NOT_READY = {
    "off": "its list of coding sessions is switched off in taOS",
    "offline": "it cannot be reached right now",
    "setting-up": "it is still being set up, try again in a minute",
}


class Refused(Exception):
    def __init__(self, status: int, error: str, **more):
        super().__init__(error)
        self.status, self.body = status, {"error": error, **more}


@dataclass
class Waiting:
    id: str
    kind: str
    device_id: str
    user_id: str
    place_id: str
    choices: dict
    at: float
    handed: bool = False
    answer: dict | None = None
    said: asyncio.Event = field(default_factory=asyncio.Event)


async def places_for(app_state, user_id: str) -> dict[str, dict]:
    """The person's own places by id: ``name``, and ``state`` where it is known."""
    source = getattr(app_state, "session_places", None)
    return {p["id"]: p for p in await source.for_owner(user_id)} if source is not None else {}


def _name(device: dict) -> str:
    name = "".join(c for c in device.get("display_name") or "" if c.isprintable())[:64].strip()
    return name or "a device"


def needs_pin(choices: dict) -> bool:
    mode = mode_of(choices["tool"], choices["mode"])
    return mode is None or mode.needs_pin or choices["trust"]


class Desk:
    def __init__(self, app_state):
        self._state = app_state
        self._orders: dict[str, Waiting] = {}
        self._lists = MovingWindowLimiter(LISTS, LISTS_S)
        self._one_by_one: dict[str, asyncio.Lock] = {}  # per person, for the PIN
        self._wrong: dict[tuple[str, str], tuple[float, Refused]] = {}
        self._ended_all: dict[tuple[str, str], int] = {}  # by owner and place, the date of the newest End all

    @property
    def _store(self):
        return self._state.session_order_store

    def _tidy(self) -> None:
        now = _now()
        self._orders = {k: o for k, o in self._orders.items() if now - o.at < WAITING_S + _KEEP_S}
        self._wrong = {k: v for k, v in self._wrong.items() if now - v[0] < 600}

    # -- from a device -------------------------------------------------------

    async def may(self, device: dict, place_id: str) -> dict:
        """The place, or Refused. The same answer for a place of
        somebody else, one that is not ticked and one that does not exist."""
        place = (await places_for(self._state, device["user_id"])).get(place_id)
        if place is None or place_id not in await self._store.places_of(device["device_id"]):
            raise Refused(404, "no such machine")
        return place

    @staticmethod
    def _ready(place: dict) -> None:
        if place.get("state", "ready") != "ready":
            raise Refused(409, NOT_READY.get(place["state"], _LOOK_THERE), state=place["state"])

    async def ask(self, device: dict, place_id: str, kind: str, choices: dict) -> str:
        """A list, a new folder or the tools. Returns the id to ask for the answer."""
        place = await self.may(device, place_id)
        self._shape(kind, choices)
        self._ready(place)
        if not self._lists.check(device["user_id"]):
            raise Refused(429, "too many requests", retry_after=int(self._lists.retry_after(device["user_id"])) + 1)
        self._room(device["user_id"], place_id)
        return self._put(uuid.uuid4().hex, kind, device, place_id, choices)

    async def start(self, device: dict, place_id: str, choices: dict, request_key: str, pin: str | None) -> dict:
        place = await self.may(device, place_id)
        place_name = place["name"]
        self._shape("start", choices)
        if mode_of(choices["tool"], choices["mode"]) is None:
            raise Refused(422, "this tool or mode is not offered")
        device_id, user_id = device["device_id"], device["user_id"]
        async with self._one_by_one.setdefault(user_id, asyncio.Lock()):
            # The same request again, because the answer got lost: the same answer.
            if (before := await self._store.find(device_id, request_key)) is not None:
                return before
            if (failed := self._wrong.get((device_id, request_key))) is not None:
                raise failed[1]
            self._ready(place)  # before a PIN is asked or an hour's start is counted for nothing
            self._room(user_id, place_id)
            if not await self._store.room(user_id):
                raise Refused(429, "too many starts in this hour")
            asks = needs_pin(choices)
            if not asks and pin is not None:
                raise Refused(422, "no PIN is needed for this")
            if asks:
                await self._check_pin(device, request_key, pin)
            made = await self._store.claim(
                request_key=request_key, device_id=device_id, device_name=_name(device), user_id=user_id, place_id=place_id,
                place_name=place_name, tool=choices["tool"], mode=choices["mode"],
                risky=mode_of(choices["tool"], choices["mode"]).needs_pin)
            if made is None:
                raise Refused(429, "too many starts in this hour")
            self._put(made["id"], "start", device, place_id, choices)
        tool, mode = HARNESSES[made["tool"]], mode_of(made["tool"], made["mode"])
        await tell(self._state, user_id, f"{made['device_name']} starts {tool.name} on {place_name}",
                   f"Mode: {mode.name}. " + ("It asks for nothing before it acts. " if made["risky"] else "")
                   + "If that was not you, end it and remove the device under Cluster, Devices.",
                   "warning" if made["risky"] else "info")
        return made

    async def _check_pin(self, device: dict, request_key: str, pin: str | None) -> None:
        if pin is None:
            raise Refused(403, "pin_needed")
        got = await check_for(self._state, device["user_id"], pin, _name(device))
        if got.ok:
            return
        failed = Refused(403, f"pin_{got.reason}", left=got.left, wait_s=round(got.wait_s))
        self._wrong[(device["device_id"], request_key)] = (_now(), failed)
        raise failed

    async def answer_for(self, device: dict, order_id: str, wait_s: float) -> dict | None:
        """What came of an order of this very device."""
        self._tidy()
        order, start = self._orders.get(order_id), await self._store.get(order_id)
        place_id = start["place_id"] if start is not None else order.place_id if order is not None else ""
        if place_id not in await self._store.places_of(device["device_id"]):
            return None
        if order is not None and order.device_id == device["device_id"] and order.answer is None:
            left = order.at + WAITING_S - _now() if not order.handed else wait_s
            try:
                await asyncio.wait_for(order.said.wait(), max(0.0, min(wait_s, left)))
            except TimeoutError:
                pass
        start = await self._store.get(order_id)
        if start is not None:
            return {k: start[k] for k in ("id", "state", "error")} if start["device_id"] == device["device_id"] else None
        if order is None or order.device_id != device["device_id"]:
            return None
        if order.answer is not None:
            return {"id": order_id, "state": "answered", "answer": order.answer}
        late = _now() - order.at > (WAITING_S if not order.handed else WAITING_S + 30)
        return {"id": order_id, "state": "failed" if late else "waiting", **({"error": "no answer from the machine"} if late else {})}

    @staticmethod
    def _shape(kind: str, choices: dict) -> None:
        try:
            check_choices(kind, choices)
        except NotAccepted as exc:
            raise Refused(422, str(exc)) from exc

    def _room(self, user_id: str, place_id: str) -> None:
        self._tidy()
        waiting = [o for o in self._orders.values()
                   if (o.user_id, o.place_id) == (user_id, place_id) and not o.handed and _now() - o.at < WAITING_S]
        if len(waiting) >= OPEN_PER_PLACE:
            raise Refused(429, "the machine has not fetched the last orders yet")

    def _put(self, order_id: str, kind: str, device: dict, place_id: str, choices: dict) -> str:
        self._orders[order_id] = Waiting(order_id, kind, device["device_id"], device["user_id"], place_id, choices, _now())
        self._store.ring(place_id)
        return order_id

    def drop_device(self, device_id: str) -> None:
        self._orders = {k: o for k, o in self._orders.items() if o.device_id != device_id}

    # -- to a place ----------------------------------------------------------

    async def next_order(self, place_id: str, owner: str, running: list[str] | None, *, starts: bool = True,
                         refuse: bool = False) -> dict | None:
        """The next signed order for this place, checked once more. ``owner`` is
        whose place it is. ``running``: None when that was said already. Without
        ``starts`` only an End goes out; ``refuse`` tells those who wait for
        anything else that nothing will come."""
        if running is not None:
            await self._store.running(owner, place_id, set(running))
        end = await self._store.next_end(owner, place_id, AGAIN_S)
        if end is not None:
            choices = {"run": end["run"]} if end["run"] else {}
            if not end["run"]:
                self._ended_all[(owner, place_id)] = int(_wall())
            return self._sign(end["id"], "end" if end["run"] else "end-all", place_id, owner, "controller", "", choices)
        if await self._store.ending_all(owner, place_id):
            return None  # nothing new before the place has answered that
        if int(_wall()) <= self._ended_all.get((owner, place_id), 0):
            return None  # what is ordered in the same second counts as before it
        self._tidy()
        if not starts:
            for order in self._orders.values():
                if refuse and (order.user_id, order.place_id, order.handed) == (owner, place_id, False) and order.answer is None:
                    self._say(order, {"error": "the right was taken away"})
            return None
        for order in sorted(self._orders.values(), key=lambda o: o.at):
            if (order.user_id, order.place_id) != (owner, place_id) or order.handed or _now() - order.at >= WAITING_S:
                continue
            order.handed = True
            device = await self._state.device_store.get(order.device_id)
            allowed = (device is not None and not device["revoked"] and not device.get("blocked")
                       and device["user_id"] == order.user_id == owner and SESSIONS_START in effective_scopes(device))
            if allowed:
                allowed = place_id in await self._store.places_of(device["device_id"]) \
                    and place_id in await places_for(self._state, owner)
            if not allowed:
                if order.kind == "start":
                    await self._store.refuse_waiting(order.id, "the right was taken away")
                self._say(order, {"error": "the right was taken away"})
                continue
            if order.kind == "start" and not await self._store.hand_out(order.id):
                continue
            return self._sign(order.id, order.kind, place_id, owner, order.device_id, _name(device), order.choices)
        return None

    @staticmethod
    def _sign(order_id: str, kind: str, place_id: str, owner: str, device_id: str, device_name: str, choices: dict) -> dict:
        body = json.dumps({**choices, "purpose": PURPOSE, "kind": kind, "id": order_id, "place": place_id, "owner": owner,
                           "device": device_id, "device_name": device_name, "issued": int(_wall())}, sort_keys=True)
        return {"order": body, "signature": identity.sign(PREFIX + body.encode())}

    async def answered(self, place_id: str, owner: str, order_id: str, got: object) -> bool:
        """What the place says about an order it was given. False: it had no such one."""
        if not isinstance(got, dict):
            return False
        order = self._orders.get(order_id)
        if order is not None and ((order.user_id, order.place_id) != (owner, place_id) or not order.handed or order.answer is not None):
            return False
        start = await self._store.get(order_id)
        if start is not None:
            state = got.get("result") if got.get("result") in _STARTED else "unknown"
            pid = got.get("pid") if type(got.get("pid")) is int and 0 < got["pid"] < 2**31 else None
            done = await self._store.answered(order_id, owner, place_id, "failed" if state == "refused" else state, _line(got.get("error")), pid)
            if done and order is not None:
                self._say(order, {})
            return done
        if order is not None:
            self._say(order, clean(order.kind, got))
            return True
        said = got.get("result") if got.get("result") in ("ended", "not-ours", "still-running") else "unknown"
        return await self._store.end_answered(owner, place_id, order_id, said, got.get("others_may_run") is True)

    @staticmethod
    def _say(order: Waiting, answer: dict) -> None:
        order.answer = answer
        order.said.set()


def _line(v: object, limit: int = 200) -> str:
    return "".join(c for c in v if c.isprintable())[:limit] if isinstance(v, str) else ""


def _path(v: object) -> str | None:
    return v if isinstance(v, str) and len(v) <= 4096 and (not v or v.isprintable()) else None


def clean(kind: str, got: dict) -> dict:
    """Only the fields we know. A place cannot send a device anything else."""
    if "error" in got:
        return {"error": _line(got["error"]) or "it did not work"}
    if kind == "tools":
        # Names and what needs a PIN come from our own list, not from the place.
        out = []
        for tool in got.get("tools") if isinstance(got.get("tools"), list) else []:
            ours = HARNESSES.get(tool.get("id")) if isinstance(tool, dict) and isinstance(tool.get("id"), str) else None
            if ours is None or any(t["id"] == ours.id for t in out):
                continue
            offered = tool.get("version") in ours.tested
            out.append({"id": ours.id, "name": ours.name, "version": tool["version"] if offered else "",
                        "modes": [{"id": m.id, "name": m.name, "detail": m.detail, "risky": m.needs_pin} for m in ours.modes] if offered else []})
        return {"tools": out}
    out = {"trust": got.get("trust") if got.get("trust") in _TRUST else "computer", "trusts": _path(got.get("trusts"))}
    if kind == "make-folder":
        path = _path(got.get("path"))
        return {**out, "path": path} if path else {"error": "it did not work"}
    names = got.get("folders") if isinstance(got.get("folders"), list) else []
    names = [n for n in names if isinstance(n, str) and 0 < len(n) <= 255 and n.isprintable() and "/" not in n]
    return {**out, "folders": names[:200], "more": got.get("more") is True or len(names) > 200}
