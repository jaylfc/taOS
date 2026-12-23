"""Coding sessions collectors of recorded containers: who owns one, when it
ends, and what a person switched off."""
from __future__ import annotations

import hashlib

from tinyagentos.coding_live import store as live_store
from tinyagentos.coding_live.container_lines import MAX_CONTAINERS_PER_USER
from tinyagentos.device_removal import CHANGED, _settle, announce

_SILENT_S = 600  # how long a container may send nothing before it is said


def key_fingerprint(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:16]


def owner_of(app_state, record: dict) -> str:
    """Who the record names, while that person is still there (and, for a
    container taken over by hand, still an admin). Never anyone else."""
    user = app_state.auth.get_user_by_id(record["owner_id"]) if record["owner_id"] else None
    if user is None or (record["created_by"] == "takeover" and not user.get("is_admin")):
        return ""
    return record["owner_id"]


def suspended(record: dict, key: bytes) -> bool:
    """Set aside, or recorded under another pairing than the present one."""
    return bool(record["suspended"]) or record["pairing_fp"] != key_fingerprint(key)


async def still_stands(app_state, collector: dict) -> bool:
    """False once the worker's pairing or the container's record is gone."""
    if not collector["container_id"]:
        return True
    key = await app_state.cluster_pairing.get_signing_key(collector["worker"])
    record = await app_state.app_containers.get(collector["container_id"])
    if key is not None and record is not None and not suspended(record, key) \
            and not record["collector_off"] \
            and owner_of(app_state, record) == collector["user_id"] \
            and key_fingerprint(key) == collector["key_fp"]:
        return True
    await app_state.coding_live_store.revoke(collector["user_id"], collector["collector_id"])
    return False


async def remember_off(app_state, user_id: str, collector_id: str, ending: int = 0) -> str | int:
    """A person removes a container's line: no new credential by itself.
    *collector_id* names a line (with or without a credential, even one renewed
    or replaced meanwhile). Returns the container switched off, or "". Sessions
    without checks end there with it: with more of them than *ending*, which the
    person agreed to, nothing is changed and their number is returned."""
    records = getattr(app_state, "app_containers", None)
    if records is None:
        return ""
    target = await app_state.coding_live_store.container_of(user_id, collector_id)
    record = await records.get(target or collector_id)
    if record is None or owner_of(app_state, record) != user_id:
        return ""
    orders = getattr(app_state, "session_order_store", None)
    if orders is None or orders._db is None:
        await records.set_collector_off(record["id"], True)
        return record["id"]
    more = await orders.switch_off(record["id"], ending, lambda: records.set_collector_off(record["id"], True))
    return record["id"] if more is None else more


async def with_containers(app_state, user_id: str, lines: list[dict]) -> list[dict]:
    """*lines* with what only the record knows: containers switched off or set
    aside, those with no credential yet, and those that stay silent."""
    records = getattr(app_state, "app_containers", None)
    if records is None:
        return lines
    store = app_state.coding_live_store
    by_container = {c["container_id"]: c for c in lines if c.get("container_id")}
    admin = bool((app_state.auth.get_user_by_id(user_id) or {}).get("is_admin"))
    for r in await records.list():
        if owner_of(app_state, r) != user_id or r["node"] == "local":
            continue
        key = await app_state.cluster_pairing.get_signing_key(r["node"])
        if r["collector_off"]:
            status, reason = "off", ""
        elif key is None:
            continue  # the worker is revoked or gone
        elif suspended(r, key):
            status, reason = "suspended", r["suspended"] or "paired again"
        elif (line := by_container.get(r["id"])) and line["status"] == "online":
            continue
        else:
            heard = await store.last_heard(r["id"])
            # One taOS made itself may have nothing that sends yet: say
            # something once it has been given a credential.
            if line is None and heard is None and r["created_by"] != "takeover":
                continue
            if live_store._clock() - (heard or r["created_at"]) <= _SILENT_S:
                status, reason = "setting_up", ""
            else:
                full = line is None and sum(map(bool, (c.get("container_id") for c in lines))) \
                    >= MAX_CONTAINERS_PER_USER
                if full:
                    reason = "the limit of containers is reached"
                elif not await store.asked_lately(r["node"]):
                    # Without its setup step a worker asks for nothing at all.
                    reason = ("the machine has not asked for it, check that it is on and that "
                              "its collector setup step has run")
                else:
                    reason = ("nothing for over 10 minutes, check that the machine and "
                              "container are running")
                status = "not_sending"
            if line:
                if status == "not_sending" or heard is None:
                    line.update(status=status, reason=reason)
                continue
        shown = {
            "collector_id": r["id"], "container_id": r["id"], "worker": r["node"],
            "machine": f"{r['backend_ref']} on {r['node']}", "status": status, "reason": reason,
            "created_at": None, "last_seen_at": None}
        if status == "suspended":
            shown["can_resume"] = admin
        if r["id"] in by_container:
            by_container[r["id"]].update(status=status, reason=reason)
            if status == "suspended":
                by_container[r["id"]]["can_resume"] = admin
        else:
            lines.append(shown)
    return lines


async def end_container(app_state, container_id: str) -> None:
    """End a container's line and tell its owner."""
    store = getattr(app_state, "coding_live_store", None)
    if store is not None and store._db is not None:
        for owner in await store.end_where("container_id", container_id):
            await announce(app_state, owner, CHANGED, "")
    await _settle(app_state)


async def end_worker(app_state, name: str, *, forget: bool) -> None:
    """A revoked, blocked or removed worker's collectors end at once; a removed
    one also loses its records, so that a new machine of that name starts empty."""
    store = getattr(app_state, "coding_live_store", None)
    if store is not None and store._db is not None:
        for owner in await store.end_where("worker", name):
            await announce(app_state, owner, CHANGED, "")
    records = getattr(app_state, "app_containers", None)
    if forget and records is not None and records._db is not None:
        for record in await records.list(node=name):
            await records.delete(record["id"])
    await _settle(app_state, worker=name)
