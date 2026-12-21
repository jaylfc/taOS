"""Read-only disk inventory for the worker heartbeat (tsk-bguwkt).

One ``lsblk -J -b`` call, one dict per ``TYPE=disk`` row, never the raw serial
or device name. The function is read-only by construction: it runs exactly one
argv (the ``lsblk`` below) and nothing else, so it can never mutate the host.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import subprocess
import time
from typing import Any, Callable

from tinyagentos.cluster.worker_protocol import MAX_DISK_INVENTORY_ENTRIES

logger = logging.getLogger(__name__)

# One lsblk call: JSON, byte sizes, the fields the Cluster app shows.
_LSBLK_ARGV = [
    "lsblk", "-J", "-b",
    "-o", "NAME,TYPE,SIZE,MODEL,SERIAL,ROTA,TRAN,FSTYPE,MOUNTPOINTS,FSAVAIL,FSUSE%",
]


def _disk_id(serial: str, name: str) -> str:
    """Stable non-reversible id: sha256(serial) or sha256(name), first 12 hex.

    The raw serial and the device name are never returned; the id is a hash of
    one of them, so two workers report the same disk consistently without
    exposing the serial.
    """
    basis = serial if serial else name
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:12]


def _partition_row(node: dict) -> dict:
    mountpoints = node.get("mountpoints") or []
    return {
        "fstype": node.get("fstype") or "",
        "mountpoints": [m for m in mountpoints if m],
        "avail_bytes": int(node.get("fsavail") or 0),
        "use_pct": node.get("fsuse%") or "",
    }


def _nested_rows(children: list[dict]) -> list[dict]:
    """Rows for descendants deeper than a direct child (lead 13069 item C).

    A nested layer (part -> crypt -> lvm) is walked recursively; a node is
    listed when it carries a filesystem or a mountpoint, so the mounted leaf
    is not dropped, and container layers without either are skipped.
    """
    rows: list[dict] = []
    for child in children:
        if not isinstance(child, dict):
            continue
        mounts = [m for m in (child.get("mountpoints") or []) if m]
        if child.get("fstype") or mounts:
            rows.append(_partition_row(child))
        rows.extend(_nested_rows(child.get("children") or []))
    return rows


def _partition_rows(children: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for child in children:
        if not isinstance(child, dict):
            continue
        rows.append(_partition_row(child))
        rows.extend(_nested_rows(child.get("children") or []))
    return rows


def _rotational(rota_raw: Any) -> bool:
    """ROTA in every shape lsblk has produced (lead 13069 item A).

    util-linux 2.41 on taoscw1 reports it as a JSON bool (``"rota": true``);
    older versions used "1"/"0" strings or ints. Pre-fix, only the string
    ``"1"`` counted, so a JSON bool ``true`` became ``"True"`` and every HDD
    read ``rotational=False``. bool is checked before int (bool subclasses
    it in Python); anything unrecognised reads as not rotational.
    """
    if rota_raw is None:
        return False
    if isinstance(rota_raw, bool):
        return rota_raw
    if isinstance(rota_raw, int):
        return rota_raw != 0
    if isinstance(rota_raw, str):
        return rota_raw.strip() == "1"
    return False


# Whether the over-cap log line has already been written (CR 4999710109): the
# cut is logged once, not on every refresh.
_cap_logged = False


def cap_disk_inventory(disks: list) -> list:
    """Cut the inventory at the controller limit before sending (CR 4999710109).

    A worker with more than ``MAX_DISK_INVENTORY_ENTRIES`` rows used to send
    them all and be rejected with a 400 (failed registration + every heartbeat).
    Cut at the SHARED constant (worker_protocol) so the two cannot drift; the
    cut is logged once.
    """
    global _cap_logged
    if len(disks) > MAX_DISK_INVENTORY_ENTRIES:
        if not _cap_logged:
            _cap_logged = True
            logger.info(
                "disk inventory cut from %d to %d entries (controller limit)",
                len(disks),
                MAX_DISK_INVENTORY_ENTRIES,
            )
        return disks[:MAX_DISK_INVENTORY_ENTRIES]
    return disks


# Disk inventory refresh interval (tsk-bguwkt). The heartbeat runs every 5 s;
# lsblk is a host syscall, so the list is refreshed at most every 60 s.
_REFRESH_INTERVAL_S = 60
# Module-level cache: (monotonic deadline, list). None until first probe.
_disks_cache: tuple[float, list] | None = None


def _reset_disk_cache() -> None:
    """Clear the cached inventory (test seam)."""
    global _disks_cache
    _disks_cache = None


def cached_disk_inventory() -> list:
    """The disk list, refreshed at most every ``_REFRESH_INTERVAL_S``.

    Never raises: a failure degrades to the previous (or empty) list so a stuck
    lsblk cannot break registration or the heartbeat. Async callers go through
    ``cached_disk_inventory_async`` so a slow lsblk never blocks the loop.
    """
    global _disks_cache
    now = time.monotonic()
    if _disks_cache is not None and now < _disks_cache[0]:
        return _disks_cache[1]
    try:
        _disks_cache = (now + _REFRESH_INTERVAL_S, cap_disk_inventory(disk_inventory()))
    except Exception:  # noqa: BLE001
        _disks_cache = (now + _REFRESH_INTERVAL_S, _disks_cache[1] if _disks_cache is not None else [])
    return _disks_cache[1]


async def cached_disk_inventory_async() -> list:
    """The disk list without blocking the event loop (CR 4999710097).

    A cache hit returns immediately; only a real refresh (the lsblk call) runs
    in a worker thread via ``asyncio.to_thread``.
    """
    if _disks_cache is not None and time.monotonic() < _disks_cache[0]:
        return _disks_cache[1]
    return await asyncio.to_thread(cached_disk_inventory)


def disk_inventory(run: Callable[..., Any] = subprocess.run) -> list[dict]:
    """Return one dict per physical disk, or ``[]`` on any error.

    Fields per disk: ``id`` (hashed serial, or hashed name when no serial),
    ``model``, ``size_bytes``, ``rotational`` (bool), ``transport``, and
    ``partitions`` (a list of ``{fstype, mountpoints, avail_bytes, use_pct}``).
    Only ``TYPE=disk`` rows are returned; loop/part/rom rows are skipped.
    """
    try:
        proc = run(_LSBLK_ARGV, capture_output=True, text=True, timeout=10)
        if proc.returncode != 0:
            return []
        data = json.loads(proc.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []

    disks: list[dict] = []
    for row in data.get("blockdevices", []):
        if not isinstance(row, dict):
            continue
        if row.get("type") != "disk":
            continue
        name = row.get("name") or ""
        serial = row.get("serial") or ""
        try:
            size_bytes = int(row.get("size") or 0)
        except (TypeError, ValueError):
            size_bytes = 0
        rota_raw = row.get("rota")
        rotational = _rotational(rota_raw)
        children = row.get("children") or []
        # A filesystem on the WHOLE disk has no children (lead 13069 item B):
        # lsblk puts fstype/mountpoints/fsavail/fsuse% on the disk row itself.
        # When the disk row carries one, it is reported as a single partition
        # entry so its usage is not lost (taoscw1's sdc: whole-disk btrfs).
        disk_mounts = [m for m in (row.get("mountpoints") or []) if m]
        if row.get("fstype") or disk_mounts:
            partitions = [_partition_row(row)] + _partition_rows(children)
        else:
            partitions = _partition_rows(children)
        disks.append(
            {
                "id": _disk_id(serial, name),
                "model": row.get("model") or "",
                "size_bytes": size_bytes,
                "rotational": rotational,
                "transport": row.get("tran") or "",
                "partitions": partitions,
            }
        )
    return disks