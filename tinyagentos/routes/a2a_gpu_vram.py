"""VRAM figures for the A2A GPU lease routes (``routes/a2a_gpu_lease.py``).

A cluster worker that sends per-card rows (tsk-3whzhd) is measured on the card
the lease names: its own free and total memory, never the node's first card or
the sum of its cards. A worker without the rows keeps its single heartbeat
figure; the local controller uses the shared VRAM ledger, then a live probe.
"""
from __future__ import annotations

import asyncio
import logging
import socket

from fastapi import Request

from tinyagentos.cluster.gpu_devices import ANY_RESOURCE, device_views, find_device

logger = logging.getLogger(__name__)


def worker_capacity_mb(worker) -> int | None:
    hw = getattr(worker, "hardware", None)
    if not isinstance(hw, dict):
        return None
    gpu = hw.get("gpu")
    if not isinstance(gpu, dict):
        return None
    vram = gpu.get("vram_mb")
    try:
        vram = int(vram)
    except (TypeError, ValueError):
        return None
    return vram if vram > 0 else None


def resolve_named_resource(cluster, worker, resource: str | None, required_mb: int,
                           *, own_resource: str | None = None, allow_any: bool = True) -> str:
    """The card id a lease resource names: a uuid or ``any`` -> ``gpu-<class>-<n>``.

    Unchanged when it names no card (the inventory check then decides). ``any``
    keeps the caller's own leased card (an idempotent re-claim stays on it)
    and is left as is where it has no meaning (``allow_any=False``: release).
    """
    name = (resource or "").strip()
    resolve = getattr(cluster, "resolve_resource_id", None)
    if worker is None or not name or resolve is None:
        return resource or ""
    if name.casefold() == ANY_RESOURCE:
        if not allow_any:
            return name
        if own_resource:
            return own_resource
    return resolve(f"{worker.name}:{name}", required_mb).partition(":")[2]


async def vram_for_node(request: Request, node: str, worker, resource: str = "",
                        ) -> tuple[int | None, int | None, dict | None]:
    """Return ``(free_mb, capacity_mb, device)`` for *resource* on *node*.

    Any value may be None (unknown). ``device`` is the per-card view the
    figures came from, or None when the worker sends no per-card rows.
    """
    if worker is not None:
        if getattr(worker, "name", "") == "local":
            free = getattr(worker, "free_vram_mb", None)
            local_free, local_total = await local_vram(request)
            capacity = worker_capacity_mb(worker)
            return (local_free if local_free is not None else free, capacity or local_total, None)
        views = device_views(worker)
        if views is not None:
            device = find_device(views, resource)
            if device is None:
                # The worker reports its cards and none is this resource: unknown.
                return None, None, None
            if device["free_mb"] is None:
                # Unmeasured or stale: no figure at all, so admission answers
                # "admitted unverified" instead of using the card's size as room.
                return None, None, device
            return device["free_mb"], device.get("total_mb"), device
        return getattr(worker, "free_vram_mb", None), worker_capacity_mb(worker), None

    if (node or "").strip().casefold() in (
        "local",
        "localhost",
        socket.gethostname().casefold(),
    ):
        free, total = await local_vram(request)
        return free, total, None
    return None, None, None


async def local_vram(request: Request) -> tuple[int | None, int | None]:
    """Probe this host's VRAM: (free_mb, total_mb), either possibly None."""
    ledger = getattr(request.app.state, "vram_reservation", None)
    if ledger is not None:
        try:
            free, total = await asyncio.to_thread(ledger.available_vram)
            return (free if total and total > 0 else None, total if total and total > 0 else None)
        except Exception:  # noqa: BLE001 (fall through to a raw probe)
            logger.debug("gpu-lease: ledger probe failed", exc_info=True)
    try:
        from tinyagentos.system_stats import read_nvidia_vram

        pair = await asyncio.to_thread(read_nvidia_vram)
        if pair is not None:
            used, total = pair
            return max(0, total - used), total
    except Exception:  # noqa: BLE001
        logger.debug("gpu-lease: nvidia-smi probe failed", exc_info=True)
    return None, None
