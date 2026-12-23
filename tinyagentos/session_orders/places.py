"""Where coding sessions can be started: recorded containers on paired workers.

What a person ticks on a device is the permission; there is no other switch.
"""
from __future__ import annotations

import json
import logging
import time

from tinyagentos.auth import AuthStoreCorruptError
from tinyagentos.coding_live.containers import key_fingerprint, owner_of, suspended
from tinyagentos.device_scopes import SESSIONS_START, effective_scopes

logger = logging.getLogger(__name__)
READY_S = 60.0  # a place that has not polled for so long is offline
ASKED_S = 600.0
SETTING_UP_S = 120.0
_HELPER_READS = 64 * 1024 - 1024  # what the root helper takes at once, with room for the rest of its input
_now = time.monotonic  # replaced in tests


def is_place(record: dict) -> bool:
    return record["runtime"] == "lxc" and record["node"] != "local" and record["purpose"] == "list"


class Seen:
    """What only this run of the controller knows; polls bring it back."""

    def __init__(self):
        self.polled: dict[str, float] = {}  # by place
        self.polls: dict[str, object] = {}  # by place, the one that waits
        self.asked: dict[str, float] = {}  # by worker: it knows how to supply places
        self.waits: dict[str, float] = {}  # by place: ticked, without a credential since
        self.setups: dict[tuple[str, str], float] = {}  # by place and what: when an order was signed
        self.missing: dict[str, str] = {}  # by place: why its last setup could not be done
        self.no_room: dict[str, set[str]] = {}  # by worker: places its list had no room for


def seen(app_state) -> Seen:
    found = getattr(app_state, "session_places_seen", None)
    if found is None:
        found = app_state.session_places_seen = Seen()
    return found


async def _ticked(app_state, user_id: str, devices: set[str]) -> bool:
    """On one device at least that is this person's now and may start."""
    for device_id in devices:
        device = await app_state.device_store.get(device_id)
        if device is not None and not device["revoked"] and not device.get("blocked") and device["user_id"] == user_id \
                and SESSIONS_START in effective_scopes(device):
            return True
    return False


async def _as_recorded(app_state, line: dict) -> dict | None:
    """The record, if the machine is still the one the line was issued to."""
    record = await app_state.app_containers.get(line["place_id"])
    if record is None or not is_place(record) or record["node"] != line["worker"]:
        return None
    key = await app_state.cluster_pairing.get_signing_key(record["node"])
    return None if key is None or suspended(record, key) or key_fingerprint(key) != line["key_fp"] else record


async def standing(app_state, line: dict, devices: set[str], last: bool) -> str:
    """The first that is so. Absent from the accounts says nothing by itself: a
    lost or older restored file looks the same. Then nothing new is asked."""
    if (record := await _as_recorded(app_state, line)) is None:
        return "dropped"
    user_id = line["user_id"]
    try:
        if app_state.auth.get_user_by_id(user_id) is None:
            return "removed" if last else "held"
        owner = owner_of(app_state, record)
    except AuthStoreCorruptError:
        return "held"
    if record["owner_id"] != user_id:  # no way leads there today
        return "removed"
    if owner != user_id or record["collector_off"] or not await _ticked(app_state, user_id, devices):
        return "ending"
    return "open"


async def settle(app_state, place_id: str) -> str:
    async def now(line, devices, last):
        return await standing(app_state, line, devices, last)
    return await app_state.session_order_store.settle(place_id, now)


async def settle_all(app_state, *, worker: str | None = None, user_id: str | None = None) -> None:
    """One place that cannot be looked at does not keep the others waiting."""
    store = getattr(app_state, "session_order_store", None)
    if store is None or store._db is None:
        return
    try:
        lines = await store.lines(worker=worker, user_id=user_id)
    except Exception:  # what called this is done and must not fail; the sweep comes again
        logger.warning("could not look for the places to settle", exc_info=True)
        return
    for line in lines:
        try:
            await settle(app_state, line["place_id"])
        except Exception:
            logger.warning("could not settle the place %s", line["place_id"], exc_info=True)


async def may_have_line(app_state, record: dict | None, key: bytes | None, devices: set[str]) -> str:
    """Who a NEW credential for this container would be for, or ""."""
    if record is None or key is None or not is_place(record) or record["collector_off"] or suspended(record, key):
        return ""
    try:
        owner = owner_of(app_state, record)
    except AuthStoreCorruptError:
        return ""
    return owner if owner and await _ticked(app_state, owner, devices) else ""


async def files_for(app_state, worker: str, key: bytes) -> list[dict]:
    """The containers whose start credential this worker looks after. Also those
    that only wait for an End: a new certificate has to reach them. One that cannot
    be looked at is left out, which tells the worker nothing: this goes out with
    the list for the collectors, and trouble here must not hold that up."""
    store = getattr(app_state, "session_order_store", None)
    if store is None or store._db is None:
        return []
    out, had = [], set()
    for r in await app_state.app_containers.list(node=worker, runtime="lxc"):
        try:
            state = await settle(app_state, r["id"])
            if state in ("open", "ending"):
                had.add(r["id"])
            else:
                state = "open" if await may_have_line(app_state, r, key, await store.ticked_on(r["id"], r["owner_id"])) else ""
        except Exception:
            logger.warning("could not look at the place %s", r["id"], exc_info=True)
            continue
        if state in ("open", "ending"):
            out.append({"id": r["id"], "project": r["project"], "name": r["backend_ref"], "instance_uuid": r["instance_uuid"],
                        "uid": r["uid"], "gid": r["gid"], "purposes": ["session-start"]})
    return sorted(out, key=lambda f: f["id"] not in had)  # what has a credential keeps its room


def with_room(app_state, worker: str, listed: dict, files: list[dict]) -> list[dict]:
    """As many as fit behind the list for the collectors. The root helper takes the
    whole answer at once and refuses a longer one, which would stop the collectors."""
    def size(value) -> int:  # as text inside the JSON the helper gets
        return len(json.dumps(json.dumps(value, separators=(",", ":"))))

    left, fit = _HELPER_READS - size(listed), []
    for f in files:
        left -= size(f)
        if left < 0:
            break
        fit.append(f)
    out = {f["id"] for f in files[len(fit):]}
    if out and out != seen(app_state).no_room.get(worker):
        logger.warning("%d places on %s are left out: its list is full", len(out), worker)
    seen(app_state).no_room[worker] = out
    return fit


class Places:
    """``app.state.session_places``."""

    def __init__(self, app_state):
        self._state = app_state

    async def for_owner(self, user_id: str) -> list[dict]:
        """All of them, also those that are off now: a page sends its whole list
        of ticks, and one that is missing would lose its tick."""
        state, out = self._state, []
        for r in await state.app_containers.list(runtime="lxc"):
            if is_place(r) and owner_of(state, r) == user_id:
                out.append({"id": r["id"], "name": f"{r['backend_ref']} on {r['node']}", "state": (now := await self._state_of(r, user_id)),
                            **({"missing": seen(state).missing[r["id"]]} if now == "setup-refused" else {})})
        return out

    async def _state_of(self, r: dict, user_id: str) -> str:
        state, know, now = self._state, seen(self._state), _now()
        key = await state.cluster_pairing.get_signing_key(r["node"])
        if key is None or suspended(r, key) or r["collector_off"]:
            return "off"
        if not await _ticked(state, user_id, await state.session_order_store.ticked_on(r["id"], user_id)):
            know.waits.pop(r["id"], None)
            return "not-ticked"
        line = await state.session_order_store.line(r["id"])
        if line is not None and now - know.polled.get(r["id"], -READY_S) < READY_S:
            know.waits.pop(r["id"], None)
            return "ready"
        if r["id"] in know.missing and now - know.asked.get(r["node"], -ASKED_S) < ASKED_S:
            return "setup-refused"
        if r["id"] in know.no_room.get(r["node"], ()):
            return "no-room"
        since = know.waits.setdefault(r["id"], now)
        if line is not None and r["id"] in know.polled:
            return "offline"
        asked = now - know.asked.get(r["node"], -ASKED_S) < ASKED_S
        if now - since < SETTING_UP_S or (asked and line is None):
            return "setting-up"
        if asked or not await state.coding_live_store.asked_lately(r["node"]):
            return "offline"
        return "root-step"  # the worker is there, but does not know of places
