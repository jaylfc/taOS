"""tsk-qokywl round 4 (lead bus 17651 part C): the last-window renewal miss.

A worker that goes offline shortly before its lease expires and comes back
during the renewal loop's FINAL poll wait is missed: the wait is clamped to
the lease's remaining life, so it lands AT the expiry, and the renewal that
follows is refused (the lease has already lapsed) -- the job is cancelled
even though the worker returned with lease time effectively still there.

Round 4 fix: the final wait ends SHORTLY BEFORE the expiry (a margin), takes
one more look, and renews while the lease still has time. This test drives the
REAL renew loop and asserts the job lives when the worker returns in the last
window.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.scheduler.gpu_arbiter import GpuArbiter

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(20)]


def _worker(name: str, *, free_vram: int = 8000, status: str = "online") -> WorkerInfo:
    w = WorkerInfo(name=name, url=f"http://{name}:9000", capabilities=["llm-chat"], free_vram_mb=free_vram)
    w.status = status
    w.last_heartbeat = time.time()
    return w


def _arbiter(mgr: ClusterManager, *, renew_s: float, poll_s: float) -> GpuArbiter:
    arb = GpuArbiter(cluster_manager=mgr, vram_probe=lambda: (8192, 8192))
    arb._RENEW_INTERVAL_S = renew_s
    arb._OFFLINE_POLL_S = poll_s
    return arb


async def _claim(mgr: ClusterManager, *, ttl: float):
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=ttl, required_vram_mb=4000,
    )
    assert lease is not None
    return lease


async def test_worker_returning_in_the_last_window_is_not_missed():
    """Worker offline, returns during the loop's last poll wait, before expiry.

    Scales: lease 2.0 s, poll 0.5 s, renew-look 0.5 s. The worker goes offline
    at once and returns at 1.6 s -- inside the final poll window (the last 0.5 s
    before the 2.0 s expiry). The round-3 loop clamps that last wait to the
    remaining life, lands at 2.0 s, and the renewal is refused (lease lapsed),
    so the job dies. The fix ends the last wait before the expiry, renews while
    the lease still has time, and the job lives.
    """
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await _claim(mgr, ttl=2.0)
    mgr._workers["gpu-node"].status = "offline"  # offline before the first look

    arb = _arbiter(mgr, renew_s=0.5, poll_s=0.5)
    task = asyncio.Task(asyncio.sleep(30))
    future = asyncio.get_event_loop().create_future()
    stop = asyncio.Event()
    loop_task = asyncio.create_task(
        arb._renew_lease_loop(lease.lease_id, stop, task, future, epoch=getattr(lease, "epoch", None)),
    )

    start = time.monotonic()
    # Return the worker at 1.6 s: inside the final poll window, before expiry.
    await asyncio.sleep(1.6)
    mgr._workers["gpu-node"].status = "online"
    mgr._workers["gpu-node"].last_heartbeat = time.time()

    # Give the loop past the expiry it would have hit on the round-3 code.
    await asyncio.sleep(0.8)
    try:
        assert not task.cancelled(), (
            "the worker returned in the last window before the expiry: the job "
            "must live, not be cancelled by a renewal refused at the lapse"
        )
        assert lease.lease_id in mgr._leases, "the lease must have been renewed"
    finally:
        stop.set()
        loop_task.cancel()
        try:
            await loop_task
        except asyncio.CancelledError:
            pass
        task.cancel()