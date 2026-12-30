"""Claim-side card-lock discipline for tsk-4orsmy (BUILD 4/5).

A GPU queue job and a VRAM claim can both want the same card. The card's
per-card lock (``broker.lock_for(uuid)``) is the shared primitive: a running
job holds it from admission to finish, so a claim that takes the same lock
across its store (a) can never be run over by a job that starts on the card
while the lease is being stored, and (b) refuses - never stops - when a job
already holds the card.

Kept out of ``lease_swap.py`` on purpose: that file is at the 500-line cap for
unbaselined modules, and the size-ratchet valve says new logic belongs in a
new module rather than growing a baselined file.
"""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


async def claim_take_card(manager, resource: str, need_swap: bool):
    """Take the card's per-card lock for a claim, or refuse (tsk-4orsmy BUILD 4/5).

    Returns ``(card_lock, refused)``. ``card_lock`` is held across the grant's
    store, so the queue's admission re-checks the lease inside it and a claim can
    never be run over by a job that starts on the same card. ``refused`` is True
    when a queue job (or another claim) already holds the card: the claim is
    refused and the job is never stopped (BUILD 5). ``(None, False)`` when no
    broker is wired - no queue means no card lock, the old behaviour stands.

    Only an ALREADY-BUILT broker is used: a claim never builds the queue (that is
    a route's job) and must not fail when there is no queue to lock against.
    """
    broker = getattr(manager, "_gpu_broker", None)
    if broker is None:
        return None, False
    lock = _claim_card_lock(broker, manager, resource)
    if lock.locked():
        logger.debug("claim: a queue job runs on %s; the claim is refused", resource)
        return None, True
    if need_swap:
        return None, False  # make_room_for_lease takes the card lock itself
    await lock.acquire()  # free: taken without yielding, so the check above is atomic
    return lock, False


def _claim_card_lock(broker, manager, resource: str):
    device = manager.gpu_device(resource)
    uuid = (device or {}).get("uuid") or resource.partition(":")[2]
    return broker.lock_for(uuid)
