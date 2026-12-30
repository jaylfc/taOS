"""tsk-qokywl round 3: a draining worker keeps its jobs; a short outage survives.

Two faults a real machine hits in the round-2 renew loop:

1. A DRAINING worker is alive and is meant to finish its jobs ("Tasks will
   complete before the update", manager.py detail_map). Round 2's
   ``lease_worker_live`` was True only for ``online`` / ``update-available``,
   so a draining (or updating, or yielded) worker's leases stopped being
   extended and every job longer than the 300 s TTL was cancelled. Only status
   ``offline`` and a MISSING worker may stop the extension; draining, updating
   and yielded go on renewing.

2. A SHORT outage still killed the job. The loop looked every 200 s while the
   lease lived 300 s: worker offline exactly at a look and back 10 s later,
   the next look falls at 400 s, the lease lapsed at 300 s, the job was
   cancelled. While the worker is offline the loop must look again every
   poll interval (up to the expiry), renew at once when the worker is back,
   and end the job right after the expiry -- not at the next full-interval
   look.

These drive the REAL ``_renew_lease_loop`` with short intervals, like the
round-2 file. Scales: 200 s look -> 0.3-0.6 s, 300 s lease -> 0.5-0.7 s.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from tinyagentos.cluster import lease_liveness
from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.scheduler.gpu_arbiter import GpuArbiter

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(20)]


def _worker(name: str, *, free_vram: int = 8000, status: str = "online") -> WorkerInfo:
    w = WorkerInfo(name=name, url=f"http://{name}:9000", capabilities=["llm-chat"], free_vram_mb=free_vram)
    w.status = status
    w.last_heartbeat = time.time()
    return w


def _arbiter(mgr: ClusterManager, *, renew_s: float, poll_s: float = 0.05) -> GpuArbiter:
    arb = GpuArbiter(cluster_manager=mgr, vram_probe=lambda: (8192, 8192))
    arb._RENEW_INTERVAL_S = renew_s
    arb._OFFLINE_POLL_S = poll_s  # the offline fast-poll; production is 10.0
    return arb


async def _claim(mgr: ClusterManager, *, ttl: float):
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=ttl, required_vram_mb=4000,
    )
    assert lease is not None
    return lease


def _run_loop(arb: GpuArbiter, lease, task: asyncio.Task):
    """Start the real renew loop; return (loop_task, stop, future, cancelled_at)."""
    future = asyncio.get_event_loop().create_future()
    cancelled_at: list[float] = []
    task.add_done_callback(lambda _t: cancelled_at.append(time.monotonic()))
    stop = asyncio.Event()
    loop_task = asyncio.create_task(
        arb._renew_lease_loop(
            lease.lease_id, stop, task, future, epoch=getattr(lease, "epoch", None),
        )
    )
    return loop_task, stop, future, cancelled_at


async def _shutdown(loop_task: asyncio.Task, stop: asyncio.Event) -> None:
    stop.set()
    loop_task.cancel()
    try:
        await loop_task
    except asyncio.CancelledError:
        pass


# ---------------------------------------------------------------------------
# Point 1: only "offline" and a missing worker stop the extension.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("status", ["draining", "updating", "yielded", "online", "update-available"])
async def test_status_keeps_renewing_the_lease(status: str):
    """A worker in *status* is alive: the loop keeps renewing its lease.

    Draining workers are meant to finish their jobs before the update, so
    their leases must stay extended; the same goes for updating and yielded.
    online / update-available are the round-2 controls and must keep passing.

    Round 4: assert the renewal actually LANDS (expires_at grows), not merely
    that the lease did not lapse -- a long-lived lease that was never renewed
    would also pass the old assertion.
    """
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await _claim(mgr, ttl=1.0)
    mgr._workers["gpu-node"].status = status
    before_expiry = lease.expires_at

    arb = _arbiter(mgr, renew_s=0.2)
    task = asyncio.Task(asyncio.sleep(30))
    loop_task, stop, _future, _at = _run_loop(arb, lease, task)

    # Longer than the 1 s TTL: if the loop stopped extending, the lease would
    # lapse and the task would be cancelled by now.
    await asyncio.sleep(1.6)
    try:
        assert not task.cancelled(), (
            f"status {status!r} is alive: its leases must keep renewing "
            "(only offline / missing may stop the extension)"
        )
        assert not await lease_liveness.lease_expired(mgr, lease.lease_id), (
            f"status {status!r}: the lease lapsed -- the loop stopped renewing"
        )
        # Round 4: the renewal must have landed -- the expiry moved forward.
        assert lease.expires_at > before_expiry, (
            f"status {status!r}: expires_at did not grow -- the lease was never "
            "renewed (it only looked alive because the TTL was long)"
        )
    finally:
        await _shutdown(loop_task, stop)
        task.cancel()


async def test_missing_worker_stops_renewing():
    """Control: a worker that is GONE still stops the extension (round 2).

    Round 4: also assert the submitter's arbiter_future is cancelled, so the
    caller gets an answer rather than hanging.
    """
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await _claim(mgr, ttl=0.5)

    arb = _arbiter(mgr, renew_s=0.2)
    task = asyncio.Task(asyncio.sleep(30))
    loop_task, stop, future, _at = _run_loop(arb, lease, task)

    del mgr._workers["gpu-node"]  # the worker disappears entirely

    try:
        await asyncio.wait_for(asyncio.shield(loop_task), timeout=3.0)
    except asyncio.TimeoutError:
        pytest.fail("the loop kept a missing worker's lease alive")
    assert task.cancelled(), "a missing worker's job must end on lapse"
    assert future.cancelled(), "the submitter's future must be cancelled, not left hanging"


async def test_offline_worker_stops_renewing():
    """Control: status offline still stops the extension (round 2).

    Round 4: also assert the submitter's arbiter_future is cancelled.
    """
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await _claim(mgr, ttl=0.5)
    mgr._workers["gpu-node"].status = "offline"

    arb = _arbiter(mgr, renew_s=0.2)
    task = asyncio.Task(asyncio.sleep(30))
    loop_task, stop, future, _at = _run_loop(arb, lease, task)

    try:
        await asyncio.wait_for(asyncio.shield(loop_task), timeout=3.0)
    except asyncio.TimeoutError:
        pytest.fail("the loop kept an offline worker's lease alive")
    assert task.cancelled(), "an offline worker's job must end on lapse"
    assert future.cancelled(), "the submitter's future must be cancelled, not left hanging"


# ---------------------------------------------------------------------------
# Point 2: a short outage survives; a dead machine ends right after expiry.
# ---------------------------------------------------------------------------
async def test_offline_at_the_look_back_before_expiry_job_lives():
    """Worker offline exactly at a look, back 10 s-scale later, before expiry.

    The round-2 loop's next full look falls after the lapse, so the job died
    even though the worker came back with lease time remaining. The loop must
    re-look while offline and renew at once when the worker is back.
    """
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await _claim(mgr, ttl=0.5)  # lease lives 0.5 s (scaled 300 s)
    before_expiry = lease.expires_at

    # Offline BEFORE the loop's first look (0.3 s in), back at 0.33 s -- after
    # the look that found it offline, before the 0.5 s expiry.
    mgr._workers["gpu-node"].status = "offline"
    arb = _arbiter(mgr, renew_s=0.3)
    task = asyncio.Task(asyncio.sleep(30))
    loop_task, stop, _future, _at = _run_loop(arb, lease, task)

    await asyncio.sleep(0.33)
    mgr._workers["gpu-node"].status = "online"
    mgr._workers["gpu-node"].last_heartbeat = time.time()

    # Past the lapse the round-2 loop would have hit (0.6 s look) and cancelled.
    await asyncio.sleep(0.6)
    try:
        assert not task.cancelled(), (
            "the worker came back before the expiry: the job must live"
        )
        assert lease.lease_id in mgr._leases
        # Round 4: the worker's return must have produced a renewal -- the
        # expiry grew. Without this the test could pass with no renewal at all.
        assert lease.expires_at > before_expiry, (
            "expires_at did not grow -- the worker came back but the lease was "
            "never renewed"
        )
    finally:
        await _shutdown(loop_task, stop)
        task.cancel()


async def test_never_back_job_ends_right_after_the_expiry():
    """Worker never comes back: the job ends within seconds of the expiry.

    Not at the next full-interval look: the loop re-looks while offline, so
    the cancellation lands right after the lease lapses.
    """
    mgr = ClusterManager()
    mgr._workers["gpu-node"] = _worker("gpu-node")
    lease = await _claim(mgr, ttl=0.7)  # expiry at ~0.7 s
    mgr._workers["gpu-node"].status = "offline"

    arb = _arbiter(mgr, renew_s=0.6)
    task = asyncio.Task(asyncio.sleep(30))
    loop_task, stop, future, cancelled_at = _run_loop(arb, lease, task)

    start = time.monotonic()
    try:
        await asyncio.wait_for(asyncio.shield(loop_task), timeout=4.0)
    except asyncio.TimeoutError:
        pytest.fail("the loop never ended a dead worker's job")
    finally:
        await _shutdown(loop_task, stop)

    assert task.cancelled()
    # Round 4: the submitter's future must be cancelled too, not left hanging.
    assert future.cancelled(), "the submitter's future must be cancelled on lapse"
    # The round-2 loop's first look after the 0.7 s lapse falls at 1.2 s
    # (0.6 s interval). The fast-poll must end the job well before that:
    # within half a look interval of the lapse.
    lapse_at = start + 0.7
    assert cancelled_at, "the task was never cancelled"
    assert cancelled_at[0] - lapse_at <= 0.3, (
        f"job ended {cancelled_at[0] - lapse_at:.2f} s after the lapse -- "
        "that is the next full-interval look, not 'right after the expiry'"
    )
