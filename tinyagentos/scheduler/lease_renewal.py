"""The queue's lease-renewal loop, split out of scheduler/gpu_arbiter.py.

tsk-qokywl round 3, option (b): the renewal loop is moved here, in a commit of
its own, so gpu_arbiter.py stays under its file-size baseline. Nothing about
the loop's behaviour changes -- this is the same code, in its own module next
to gpu_arbiter.py.

The loop periodically renews a GPU lease while a job runs, and ends the job
when the lease is lost:

- it renews every ``renew_interval_s`` so the lease never expires mid-run
  (the claim TTL is 300 s);
- before each renewal it asks ``lease_liveness.lease_worker_live`` whether the
  worker the lease reserves is still alive -- only status ``offline`` and a
  missing worker may stop the extension (round 3: draining, updating and
  yielded workers are alive and meant to finish their jobs);
- while the worker is offline it does not sleep out a full interval: it
  re-checks every ``offline_poll_s`` (up to the lease expiry), renews at once
  when the worker comes back, and ends the job right after the expiry -- not
  at the next full-interval look (round 3: a short outage must not kill a job
  that would otherwise have recovered);
- on a renewal failure it retries once before declaring the lease lost, so a
  single transient network blip does not kill a healthy running task;
- a renewal that is refused while the lease lives on (the engine that made room
  did not confirm it) does not end the job either: it is tried again, closer and
  closer together, until the old expiry is reached.

``task_to_cancel`` and ``arbiter_future`` are cancelled together on lease loss
so the running GPU work stops and the submitter's future resolves rather than
hanging (taOS #1984).
"""
from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from tinyagentos.cluster import lease_liveness
from tinyagentos.cluster.gpu_hold import seconds_left

if TYPE_CHECKING:
    from tinyagentos.cluster.manager import ClusterManager

logger = logging.getLogger(__name__)


async def renew_lease_loop(
    cluster_manager: "ClusterManager | None",
    lease_id: str,
    stop_event: asyncio.Event,
    task_to_cancel: asyncio.Task | None = None,
    arbiter_future: asyncio.Future | None = None,
    epoch: str | None = None,
    renew_interval_s: float = 200.0,
    offline_poll_s: float = 10.0,
) -> None:
    """Periodically renew *lease_id* until *stop_event* is set.

    Renews every *renew_interval_s* so the lease never expires mid-run. When
    *task_to_cancel* is provided and a renewal failure or expiry is detected
    the referenced task is cancelled so it does not keep executing GPU work
    without a valid lease, and *arbiter_future* is cancelled too so the
    submitter does not hang forever (``_propagate`` skips already-cancelled
    futures, so the lease-loss path must resolve the future directly).
    """
    wait_s = renew_interval_s
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=wait_s)
            return  # stop_event set -- exit cleanly
        except asyncio.TimeoutError:
            wait_s = renew_interval_s  # it's time to renew
        # Do NOT extend a lease whose worker is offline. While offline,
        # lease_outage_wait re-checks every offline_poll_s (up to the expiry),
        # so a worker back in time is renewed at once and a lapsed lease ends
        # the job right after the expiry, not at the next full-interval look.
        if cluster_manager is not None:
            try:
                worker_live = await lease_liveness.lease_worker_live(
                    cluster_manager, lease_id,
                )
            except Exception:
                worker_live = True  # cannot tell -- keep the old behaviour
            if not worker_live:
                try:
                    outage = await lease_liveness.lease_outage_wait(
                        cluster_manager, lease_id,
                        offline_poll_s, stop_event,
                    )
                except Exception:
                    outage = "renew"  # cannot tell -- keep the old behaviour
                if outage == "stop":
                    return
                if outage == "lapsed":
                    logger.warning(
                        "gpu-arbiter: worker for lease %s is offline and the "
                        "lease lapsed -- cancelling running task", lease_id,
                    )
                    if task_to_cancel is not None and not task_to_cancel.done():
                        task_to_cancel.cancel()
                    if arbiter_future is not None and not arbiter_future.done():
                        arbiter_future.cancel()
                    return
                if outage == "renew":
                    logger.info(
                        "gpu-arbiter: worker for lease %s is back -- renewing at once",
                        lease_id,
                    )
        try:
            if cluster_manager is not None:
                renewed = await cluster_manager.renew_lease(
                    lease_id, ttl_seconds=300, epoch=epoch,
                )
                if renewed is None and (left := seconds_left(cluster_manager, lease_id, epoch)) > 0:
                    # Refused, not lost: the task runs on under the old expiry, and
                    # the tries come closer together until that is reached.
                    wait_s = min(renew_interval_s, max(1.0, left / 2))
                    logger.warning(
                        "gpu-arbiter: renewal of lease %s was refused; it runs for "
                        "another %.0fs, next try in %.0fs", lease_id, left, wait_s,
                    )
                    continue
                if renewed is None:
                    logger.warning(
                        "gpu-arbiter: lease %s expired mid-renewal -- "
                        "cancelling running task", lease_id,
                    )
                    if task_to_cancel is not None and not task_to_cancel.done():
                        task_to_cancel.cancel()
                    if arbiter_future is not None and not arbiter_future.done():
                        arbiter_future.cancel()
                    return
                logger.debug("gpu-arbiter: renewed lease %s", lease_id)
        except Exception:
            logger.warning(
                "gpu-arbiter: failed to renew lease %s -- retrying once",
                lease_id,
            )
            # One retry before declaring lease loss -- a single transient
            # network blip shouldn't kill a healthy running task.
            try:
                if cluster_manager is not None:
                    renewed2 = await cluster_manager.renew_lease(
                        lease_id, ttl_seconds=300, epoch=epoch,
                    )
                    if renewed2 is not None:
                        logger.info(
                            "gpu-arbiter: lease %s renewal succeeded on retry",
                            lease_id,
                        )
                        continue
            except Exception:
                pass
            logger.exception(
                "gpu-arbiter: failed to renew lease %s after retry -- "
                "cancelling running task", lease_id,
            )
            if task_to_cancel is not None and not task_to_cancel.done():
                task_to_cancel.cancel()
            if arbiter_future is not None and not arbiter_future.done():
                arbiter_future.cancel()
            return
