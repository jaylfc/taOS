"""GET /api/activity/devices -- unified view of every cluster device."""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, is_dataclass

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos import device_stats
from tinyagentos.cluster import identity

router = APIRouter()


def _to_dict(value):
    if value is None:
        return None
    if is_dataclass(value) and not isinstance(value, type):
        try:
            return asdict(value)
        except (TypeError, ValueError):
            return None
    if isinstance(value, dict):
        return value
    if hasattr(value, "__dict__"):
        try:
            return dict(value.__dict__)
        except Exception:
            return None
    return None


@router.get("/api/activity/devices")
async def activity_devices(request: Request):
    cluster = request.app.state.cluster_manager
    # As in GET /api/cluster/workers: hardware and figures of the machines are for administrators, everybody else
    # sees which machines there are. The controller's own figures are in /api/activity for all who are signed in.
    is_admin = bool(getattr(request.state, "is_admin", False))
    now = time.time()

    controller_stats = None
    controller_sampled_at = None
    controller_updated_at = now
    controller_online = True
    controller_hardware = _to_dict(getattr(request.app.state, "hardware_profile", None))

    local = cluster.get_worker("local") if cluster is not None else None
    if local is not None and not (await identity.row_identity(request.app.state, local))["is_controller"]:
        local = None   # a paired computer of that name: one of the workers
    if local is not None:
        controller_online = getattr(local, "status", "online") == "online"
        controller_updated_at = getattr(local, "last_heartbeat", None) or now
        if getattr(local, "hardware", None):
            controller_hardware = _to_dict(local.hardware)
        controller_stats = getattr(local, "stats", None)
        controller_sampled_at = getattr(local, "stats_sampled_at", None)

    if controller_stats is None:
        try:
            controller_stats, controller_sampled_at = await asyncio.to_thread(
                device_stats.device_sample, controller_hardware)
        except Exception:
            controller_stats = None

    controller_age = None
    if controller_sampled_at is not None:
        controller_age = max(0.0, time.monotonic() - controller_sampled_at)

    try:
        controller_name = identity.controller_name(getattr(request.app.state, "config", None))
    except Exception:
        controller_name = "controller"

    devices = []
    devices.append({
        "id": "local",
        "name": controller_name,
        "role": "controller",
        "online": bool(controller_online),
        "updated_at": controller_updated_at,
        "age_seconds": controller_age if controller_age is not None else max(0.0, now - controller_updated_at),
        "hardware": controller_hardware if controller_hardware is not None else {},
        "stats": controller_stats,
    })

    workers = []
    if cluster is not None:
        for w in cluster.get_workers():
            if w is local:
                continue
            workers.append(w)
    workers.sort(key=lambda w: str(getattr(w, "name", "")))

    for w in workers:
        stats = getattr(w, "stats", None)
        sampled_at = getattr(w, "stats_sampled_at", None)
        updated_at = getattr(w, "last_heartbeat", None) or now
        if sampled_at is not None:
            age = max(0.0, time.monotonic() - sampled_at)
        else:
            age = max(0.0, now - updated_at)
        hardware = getattr(w, "hardware", None)
        hardware = _to_dict(hardware) if hardware is not None else {}
        online = getattr(w, "status", "offline") not in ("offline", "stale")   # one with an update waiting still works
        name = getattr(w, "name", "")
        devices.append({
            "id": name,
            "name": name,
            "role": "worker",
            "online": bool(online),
            "updated_at": updated_at,
            "age_seconds": age,
            "hardware": hardware if is_admin else {},
            "stats": stats if is_admin else None,
        })

    return JSONResponse({"devices": devices})
