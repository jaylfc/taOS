"""Read-only lease-liveness queries for tsk-qokywl round 2.

The queue's lease-renewal loop (scheduler/gpu_arbiter.py) needs three
questions answered about a lease before it extends it:

- has the lease lapsed (its TTL elapsed, or it is gone)?
- is the worker the lease reserves still accepting heartbeats?
- while the worker is offline: is it back yet, or has the lease lapsed?

They live here, not in cluster/manager.py, because manager.py is at its
file-size baseline and a growth there is a lead call. The functions are pure
read-only helpers over a manager's lease dict and worker table; the manager's
``lease_expired`` / ``lease_worker_live`` methods delegate to them.
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tinyagentos.cluster.manager import ClusterManager

# Round 4: the outage wait's LAST look lands a small margin before the lease's
# expiry, not at it, so the renewal that follows still finds the lease live.
# The margin is a small fraction of the poll interval, so it scales with the
# scaled-down tests (0.05 s poll) and stays tiny against the 10 s production
# poll and the 300 s lease TTL.
_FINAL_LOOK_FRACTION = 0.1


async def lease_expired(mgr: "ClusterManager", lease_id: str) -> bool:
    """True when the lease is gone or its TTL has elapsed.

    A lease that is absent counts as expired (nothing left to keep). The
    renew loop uses this to tell "the lease has lapsed and the job must end"
    apart from "the worker is offline but the lease still has time, so do not
    extend it yet".
    """
    async with mgr._lease_lock:
        lease = mgr._leases.get(lease_id)
        if lease is None:
            return True
        return lease.expires_at <= time.time()


async def lease_worker_live(mgr: "ClusterManager", lease_id: str) -> bool:
    """True when the worker this lease reserves may keep its lease extended.

    Round 2: the queue's lease-renewal loop must not extend a lease whose
    worker has gone offline — a machine that never comes back would otherwise
    hold its card and hang its submitter for ever. The loop asks this before
    each renewal and stops extending while the answer is False, so the lease
    lapses at its own expiry and the job is ended.

    Round 3: ONLY status ``offline`` and a MISSING worker may stop the
    extension. A draining worker is alive and is meant to finish its jobs
    ("Tasks will complete before the update"), and the same goes for updating
    and yielded workers: their leases go on renewing. A lease that is unknown
    or already gone reports False (nothing to keep). The worker is looked up by
    the lease's resource_id prefix.
    """
    async with mgr._lease_lock:
        lease = mgr._leases.get(lease_id)
        if lease is None:
            return False
        resource_id = lease.resource_id
    parsed = mgr._parse_resource_id(resource_id)
    if parsed is None:
        return False
    worker_name, _resource = parsed
    worker = mgr._workers.get(worker_name)
    if worker is None:
        return False
    return worker.status != "offline"


async def lease_outage_wait(mgr: "ClusterManager", lease_id: str, poll_s: float,
                            stop_event: asyncio.Event) -> str:
    """Watch an offline worker's lease until it resolves. Returns an action.

    Round 3: while the worker is offline the renewal loop must not sleep out a
    full renew interval and miss a worker that comes back with lease time
    remaining. It calls this, which re-checks every *poll_s* (up to the lease
    expiry) and reports what the loop should do next:

    - ``"renew"``  the worker is back: renew at once.
    - ``"lapsed"`` the lease expired while the worker stayed offline: end the
      job right after the expiry.
    - ``"stop"``   the loop was stopped: exit.

    Each wait is clamped to the lease's remaining life so the last check lands
    at (or just after) the expiry: a job ends within a poll interval of the
    lapse, not at the next full-interval look.

    Round 4: clamping the LAST wait to the full remaining life lands it AT the
    expiry, where the renewal that follows is refused (``renew_lease`` rejects a
    lapsed lease), so a worker that returns during that final wait is missed and
    its job is cancelled even though it came back with the lease effectively
    still live. The wait is therefore clamped to the remaining life minus a
    small margin (``_FINAL_LOOK_FRACTION`` of the poll interval), so the look
    that follows lands while the lease is still live: a worker back in the last
    window is renewed, not missed. The lapse check itself is unchanged -- the job
    still ends only once the lease has genuinely expired.
    """
    while not stop_event.is_set():
        async with mgr._lease_lock:
            lease = mgr._leases.get(lease_id)
            remaining = None if lease is None else lease.expires_at - time.time()
        if remaining is None:
            return "lapsed"
        # Round 4: hold a small margin back from the expiry so the look that
        # follows still finds the lease live and can renew a worker that just
        # came back. The margin is a fraction of the poll interval, so it scales
        # with the scaled-down tests.
        margin = poll_s * _FINAL_LOOK_FRACTION
        delay = max(0.0, min(poll_s, remaining - margin))
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=delay)
        except asyncio.TimeoutError:
            pass  # poll interval elapsed: re-check below
        if stop_event.is_set():
            return "stop"
        if await lease_worker_live(mgr, lease_id):
            return "renew"
        if await lease_expired(mgr, lease_id):
            return "lapsed"
        # still offline, the lease has time left: poll again
    return "stop"
