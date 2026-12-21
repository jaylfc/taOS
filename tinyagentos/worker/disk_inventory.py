"""Read-only disk inventory for the worker heartbeat (tsk-bguwkt).

One ``lsblk -J -b`` call, one dict per ``TYPE=disk`` row, never the raw serial
or device name. The function is read-only by construction: it runs exactly one
argv (the ``lsblk`` below) and nothing else, so it can never mutate the host.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from typing import Any, Callable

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