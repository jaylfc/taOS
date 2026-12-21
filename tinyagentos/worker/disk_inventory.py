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


def _partition_rows(children: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for child in children:
        if not isinstance(child, dict):
            continue
        mountpoints = child.get("mountpoints") or []
        rows.append(
            {
                "fstype": child.get("fstype") or "",
                "mountpoints": [m for m in mountpoints if m],
                "avail_bytes": int(child.get("fsavail") or 0),
                "use_pct": child.get("fsuse%") or "",
            }
        )
    return rows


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
        rotational = str(rota_raw) == "1" if rota_raw is not None else False
        disks.append(
            {
                "id": _disk_id(serial, name),
                "model": row.get("model") or "",
                "size_bytes": size_bytes,
                "rotational": rotational,
                "transport": row.get("tran") or "",
                "partitions": _partition_rows(row.get("children") or []),
            }
        )
    return disks