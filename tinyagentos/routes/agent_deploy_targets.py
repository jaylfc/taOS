"""Where a new agent can run, and how much memory each machine has free."""
from __future__ import annotations

import asyncio
import json
import logging

import psutil
from fastapi import APIRouter, Depends, Request

from tinyagentos import containers
from tinyagentos.auth_context import require_admin
from tinyagentos.deploy_remote import own_sign_in_frameworks

logger = logging.getLogger(__name__)

router = APIRouter()

_MB = 1024 * 1024


def _local_memory() -> tuple[int | None, int | None]:
    try:
        mem = psutil.virtual_memory()
    except (OSError, RuntimeError):
        logger.warning("deploy targets: could not read local memory", exc_info=True)
        return None, None
    return mem.available // _MB, mem.total // _MB


async def _worker_state(name: str, enrolled: set[str]) -> tuple[int | None, int | None, str | None]:
    """(free MB, total MB, why it cannot take a container) from the worker's incus."""
    if name not in enrolled:
        return None, None, "not set up for containers"
    try:
        code, output = await containers._run(["incus", "query", f"{name}:/1.0/resources"], timeout=10)
    except (asyncio.TimeoutError, OSError):
        code, output = 1, ""
    if code != 0:
        logger.info("deploy targets: %s did not answer: %s", name, output)
        return None, None, "not answering"
    try:
        mem = json.loads(output)["memory"]
        total, used = int(mem["total"]), int(mem["used"])
    except (ValueError, KeyError, TypeError):
        logger.info("deploy targets: memory of %s is unknown", name, exc_info=True)
        return None, None, None
    return max(0, total - used) // _MB, total // _MB, None


@router.get("/api/agents/deploy/targets", dependencies=[Depends(require_admin)])
async def deploy_targets(request: Request):
    """``id`` is the ``target_worker`` to send; "" is this controller."""
    cm = getattr(request.app.state, "cluster_manager", None)
    workers = [
        w for w in (cm.get_workers() if cm is not None else [])
        if w.name != "local" and w.kind == "worker" and w.status == "online"
    ]
    enrolled = {r["name"] for r in await containers.remote_list()}
    states = await asyncio.gather(*(_worker_state(w.name, enrolled) for w in workers))
    free, total = _local_memory()
    targets = [
        {"id": "", "name": "This controller", "free_mb": free, "total_mb": total, "unavailable": None}
    ]
    targets += [
        {"id": w.name, "name": w.name, "free_mb": f, "total_mb": t, "unavailable": why}
        for w, (f, t, why) in zip(workers, states)
    ]
    return {"targets": targets, "own_sign_in_frameworks": own_sign_in_frameworks()}
