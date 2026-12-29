"""Read-only lease-liveness queries for tsk-qokywl round 2.

The queue's lease-renewal loop (scheduler/gpu_arbiter.py) needs two questions
answered about a lease before it extends it:

- has the lease lapsed (its TTL elapsed, or it is gone)?
- is the worker the lease reserves still accepting heartbeats?

They live here, not in cluster/manager.py, because manager.py is at its
file-size baseline and a growth there is a lead call. The functions are pure
read-only helpers over a manager's lease dict and worker table; the manager's
``lease_expired`` / ``lease_worker_live`` methods delegate to them.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tinyagentos.cluster.manager import ClusterManager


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
    """True when the worker this lease reserves is still accepting heartbeats.

    tsk-qokywl round 2: the queue's lease-renewal loop must not extend a lease
    whose worker has gone offline — a machine that never comes back would
    otherwise hold its card and hang its submitter for ever. The loop asks this
    before each renewal and stops extending while the answer is False, so the
    lease lapses at its own expiry and the job is ended.

    A lease that is unknown or already gone reports False (nothing to keep).
    The worker is looked up by the lease's resource_id prefix; a worker that is
    missing, offline, fenced or draining reports False.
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
    return worker.status in ("online", "update-available")
