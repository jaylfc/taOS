"""tsk-qokywl round 2 (lead bus 17491): the queue's renew loop must not
extend a lease forever while its worker is offline.

Round 1 kept a worker's leases through a heartbeat-timeout blip (the sweep
lapses them if the worker never returns). But the queue's own
gpu_arbiter._renew_lease_loop kept RENEWING the lease every 200 s regardless:
a queue job on a machine that never comes back renews for ever, so the card
stays held and the submitter hangs.

Wanted (lead): a short gap survives, but while the worker is offline the
queue's loop does NOT extend the lease; it lapses, then the job is cancelled
and the submitter gets an answer.

These tests drive the REAL _renew_lease_loop with a short interval:
  - gap survives: a brief offline blip the worker returns from -> renewals
    keep the lease (round-1 behaviour preserved for the blip case);
  - dead machine ends: the worker stays offline -> the loop stops extending,
    the lease lapses, the task is cancelled and the submitter's future is
    resolved (no hang).
"""

from __future__ import annotations

import asyncio
import time

import pytest

from tinyagentos.cluster.manager import ClusterManager, HEARTBEAT_TIMEOUT
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.cluster import lease_liveness
from tinyagentos.scheduler.gpu_arbiter import GpuArbiter

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(20)]


def _worker(name: str, *, free_vram: int = 8000, status: str = "online") -> WorkerInfo:
    w = WorkerInfo(name=name, url=f"http://{name}:9000", capabilities=["llm-chat"], free_vram_mb=free_vram)
    w.status = status
    w.last_heartbeat = time.time()
    return w


def _arbiter_with_manager(mgr: ClusterManager) -> GpuArbiter:
    arb = GpuArbiter(cluster_manager=mgr, vram_probe=lambda: (8192, 8192))
    # Short interval so the test does not wait the production 200 s.
    arb._RENEW_INTERVAL_S = 0.2
    return arb


async def test_dead_worker_lease_lapses_loop_stops_extending():
    """A worker that stays offline: the renew loop must NOT keep the lease.

    The lease has a short TTL. While the worker is offline the loop stops
    extending it, so it lapses at its own expiry. The loop then returns
    (having cancelled the task and resolved the future) instead of renewing
    for ever.
    """
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1, required_vram_mb=4000,
    )
    assert lease is not None

    # The worker goes offline and STAYS offline.
    mgr._workers["gpu-node"].last_heartbeat = time.time() - HEARTBEAT_TIMEOUT - 5
    mgr._workers["gpu-node"].status = "offline"

    arb = _arbiter_with_manager(mgr)

    task = asyncio.Task(asyncio.sleep(30))
    arbiter_future = asyncio.get_event_loop().create_future()

    stop = asyncio.Event()
    loop_task = asyncio.create_task(
        arb._renew_lease_loop(
            lease.lease_id, stop, task, arbiter_future,
            epoch=getattr(lease, "epoch", None),
        )
    )

    # The worker stays offline. The lease's 1 s TTL elapses. The loop must stop
    # extending and return (cancel the task, resolve the future) rather than
    # renewing for ever.
    try:
        await asyncio.wait_for(asyncio.shield(loop_task), timeout=3.0)
    except asyncio.TimeoutError:
        pytest.fail(
            "renew loop kept renewing an offline worker's lease for over 3 s "
            "(it must stop extending while the worker is offline)"
        )

    # The lease has lapsed (its TTL elapsed and was not extended). Removal from
    # the dict is the monitor sweep's job (tested in round 1); here we assert the
    # lapse the renew loop acts on.
    assert await lease_liveness.lease_expired(mgr, lease.lease_id), "the lease must lapse while the worker stays offline"
    # The task was cancelled and the submitter's future resolved (no hang).
    assert task.cancelled(), "the running task must be cancelled on lease loss"
    assert arbiter_future.cancelled(), "the submitter must not wait for ever"


async def test_brief_offline_gap_lease_survives():
    """A brief offline blip the worker returns from: renewals keep the lease.

    Round-1 behaviour for the blip case is preserved: while the worker is
    briefly offline but the lease still has time, a renewal that finds the
    worker back online keeps extending. The loop must not cancel on a blip.
    """
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=30, required_vram_mb=4000,
    )
    assert lease is not None

    arb = _arbiter_with_manager(mgr)
    arb._OFFLINE_POLL_S = 0.05
    task = asyncio.Task(asyncio.sleep(30))
    arbiter_future = asyncio.get_event_loop().create_future()

    stop = asyncio.Event()
    loop_task = asyncio.create_task(
        arb._renew_lease_loop(
            lease.lease_id, stop, task, arbiter_future,
            epoch=getattr(lease, "epoch", None),
        )
    )

    # Worker goes offline briefly, then comes BACK (heartbeat refreshed).
    mgr._workers["gpu-node"].last_heartbeat = time.time() - HEARTBEAT_TIMEOUT - 5
    mgr._workers["gpu-node"].status = "offline"
    await asyncio.sleep(0.5)
    while_offline = lease.expires_at
    mgr._workers["gpu-node"].last_heartbeat = time.time()
    mgr._workers["gpu-node"].status = "online"

    # The loop must see it and renew: the expiry moves on.
    for _ in range(100):
        if mgr._leases[lease.lease_id].expires_at > while_offline:
            break
        await asyncio.sleep(0.05)
    else:
        pytest.fail("the lease was not renewed after the worker came back")

    # The lease is still held and the task is still running (no cancel on a blip).
    assert lease.lease_id in mgr._leases, "a brief blip must not lapse the lease"
    assert not task.cancelled(), "a brief blip must not cancel the task"

    stop.set()
    loop_task.cancel()
    try:
        await loop_task
    except asyncio.CancelledError:
        pass
