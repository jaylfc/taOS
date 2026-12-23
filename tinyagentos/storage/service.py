"""Storage service: adopt a mounted filesystem, set a content kind's home.

Engine for the routes and taosctl.  Errors are ``StorageError`` carrying the
HTTP status the route maps them to, so every refusal has one plain reason.
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

from tinyagentos.storage import connected, eligibility, homes, inventory
from tinyagentos.storage.store import AlreadyAdopted, StorageAreaStore

# Environment variables that override a stored home (and so make set-home a no-op).
ENV_OVERRIDES = {"models": "TAOS_MODELS_ROOT", "model-archive": "TAOS_ARCHIVE_ROOT"}

# Folder, under an area's mount point, that taOS owns for each content kind.
KIND_DIRS = {
    "models": "taos/models", "model-archive": "taos/model-archive",
    "backups": "taos/backups", "media": "taos/media",
}


# Kinds whose home is recorded but that no part of taOS reads or writes yet.
INACTIVE_KINDS = ("backups", "media")


def _inactive(content: list[str]) -> list[str]:
    return [k for k in content if k in INACTIVE_KINDS]


def _activity(kind: str) -> dict:
    if kind not in INACTIVE_KINDS:
        return {"active": True, "note": None}
    return {"active": False, "note": f"not active yet: the {kind} home is recorded, but taOS "
                                     f"does not put {kind} there yet; nothing has moved"}


class StorageError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


async def _live_areas() -> list[dict]:
    try:
        return await asyncio.to_thread(inventory.collect)
    except inventory.InventoryError as exc:
        raise StorageError(503, str(exc)) from exc


async def _live_area(area_id: str) -> dict:
    for area in await _live_areas():
        if area["id"] == area_id:
            return area
    raise StorageError(404, f"no drive with id {area_id!r} is attached to this machine")


async def list_areas(store: StorageAreaStore) -> list[dict]:
    adopted = {a["id"]: a for a in await store.list()}
    out = []
    for area in await _live_areas():
        rec = adopted.get(area["id"])
        out.append({**area, "adopted": rec is not None,
                    "adopted_name": rec["name"] if rec else None,
                    "content": rec["content"] if rec else [],
                    "not_active_yet": _inactive(rec["content"]) if rec else []})
    return out


async def adopt(store: StorageAreaStore, area_id: str, name: str, content: list[str]) -> dict:
    name = (name or "").strip()
    if not name:
        raise StorageError(422, "give the area a name")
    area = await _live_area(area_id)
    if area["is_system"]:
        raise StorageError(409, f"{area['name']} is part of the system disk "
                                f"({area['system_reason']}) and cannot be adopted")
    if area["read_only"]:
        raise StorageError(409, f"{area['name']} is read-only and cannot be adopted")
    if not area["mount_point"]:
        raise StorageError(409, f"{area['name']} is not mounted; mount it first (taOS does not mount drives yet)")
    if not area["stable_id"]:
        raise StorageError(409, f"{area['name']} has no filesystem UUID or serial to identify it by")
    try:
        kinds = eligibility.validate_content(area["fstype"], content)
    except ValueError as exc:
        raise StorageError(422, str(exc)) from exc
    try:
        rec = await store.adopt(area_id=area_id, name=name, mount_point=area["mount_point"],
                                fstype=area["fstype"], encrypted=area["encrypted"], content=kinds)
        return {**rec, "not_active_yet": _inactive(kinds)}
    except AlreadyAdopted as exc:
        raise StorageError(409, f"{area_id} is already adopted") from exc


def _seed(kind: str) -> list[Path]:
    if kind == "models":
        from tinyagentos.installers.model_paths import models_root
        return [models_root()]
    if kind == "model-archive":
        from tinyagentos.cluster.model_archive import _archive_root
        return [_archive_root()]
    return []


async def set_home(store: StorageAreaStore, kind: str, area_id: str) -> dict:
    if kind not in eligibility.PHASE1_KINDS:
        raise StorageError(422, f"{kind!r} has no storage home in this phase "
                                f"(available: {', '.join(eligibility.PHASE1_KINDS)})")
    env = ENV_OVERRIDES.get(kind)
    if env and os.environ.get(env):
        raise StorageError(409, f"{env} is set on this machine and overrides any stored "
                                f"home for {kind}; unset it and restart once, then retry")
    rec = await store.get(area_id)
    if rec is None:
        raise StorageError(409, f"{area_id} is not adopted; adopt it first")
    if kind not in rec["content"]:
        raise StorageError(409, f"{rec['name']} was not adopted for {kind}")
    live = await _live_area(area_id)
    if live["mount_point"] != rec["mount_point"] or live["read_only"] or live["is_system"]:
        raise StorageError(409, f"{rec['name']} is not mounted at {rec['mount_point']} (or is read-only); "
                                "refusing to place data on it")
    target = Path(rec["mount_point"]) / KIND_DIRS[kind]
    # Blocking work (lsblk, mkdir, a durable write) stays off the event loop.
    entry = await asyncio.to_thread(_place, kind, rec, target)
    return {"kind": kind, **entry, **_activity(kind)}


def _place(kind: str, rec: dict, target: Path) -> dict:
    drive = {"area_id": rec["id"], "mount_point": rec["mount_point"], "name": rec["name"]}
    try:
        connected.check(drive, target)
        target.mkdir(parents=True, exist_ok=True)
    except connected.DriveNotConnected as exc:
        raise StorageError(409, str(exc)) from exc
    except OSError as exc:
        raise StorageError(409, f"cannot create {target}: {exc}") from exc
    if not os.access(target, os.W_OK):
        raise StorageError(409, f"{target} is not writable by taOS")
    return homes.set_home(kind, target, area_id=rec["id"], mount_point=rec["mount_point"],
                          name=rec["name"], seed_roots=_seed(kind))


def _available(home: str) -> bool:
    """True only when the drive the home was put on is the one mounted there."""
    try:
        connected.require(home)
    except connected.DriveNotConnected:
        return False
    return True


def describe_content() -> dict:
    out = {}
    for kind in eligibility.PHASE1_KINDS:
        e = homes.entry(kind)
        if e is None:
            continue
        env = ENV_OVERRIDES.get(kind)
        # An entry without a home is reported as unavailable here (the API
        # refuses writes to it), never guessed at.
        home = e.get("home")
        out[kind] = {**e, "available": _available(home) if home else False,
                     **_activity(kind),
                     "env_override": env if env and os.environ.get(env) else None}
    return {"kinds": list(eligibility.PHASE1_KINDS), "content": out}
