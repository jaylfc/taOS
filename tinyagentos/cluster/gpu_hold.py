"""The engine-hold lifecycle a VRAM claim leaves behind (tsk-nu7htk round 7).

Round 7 (lead msg 17730 on eeb3ed4b2) refines what happens to an engine hold
around a claim's life:

- point 2: the give-back's "returning" marker ended the moment ``load()``
  answered 202, while the engine was still loading and the card's memory figures
  were from before the unload. The marker now ends only once the engine reports
  READY (a bounded poll) AND a device report NEWER than that moment has arrived.
  A failed load is retried once; if it still fails the card stays blocked until
  the engine's own end of hold plus one newer report. The marker ALWAYS ends: a
  worker or adapter that is gone clears it.
- point 6: a worker without per-card rows keeps one free figure for the node.
  Two plain claims on different cards could both pass the memory check because
  the check ran in the first ``_lease_lock`` section while the lease was stored
  in a second one. The aggregate check is repeated against the stored leases in
  the same locked section that stores the lease.
- point 7: a renewal of a lease WITH an engine hold confirms the engine's
  renewal BEFORE the new expiry is visible, outside ``_lease_lock``, then looks
  again that the lease, its epoch and the record are still the same. A failed
  confirmation refuses the renewal and leaves the expiry as it was (a refusal,
  not "expired"). A new expiry that lies inside the hold already granted needs
  no engine call. Leases without a hold are unchanged.
- point 8: an expired lease the sweep has not taken yet is retired through
  ``take_and_give_back`` under ``_lease_lock`` before a claim on that card
  proceeds; the give-back is never skipped.

Kept in a module of its own (the ``claim_card.py`` pattern): ``manager.py`` sits
at its file-size baseline with zero headroom, and ``lease_swap.py`` is at the
500-line cap, so the round-7 logic cannot grow either of them. This module
depends on ``lease_swap`` (one direction); ``lease_swap`` reaches back into it
only through function-local imports, so there is no import cycle.
"""

from __future__ import annotations

import asyncio
import logging
import time

from tinyagentos.cluster.gpu_devices import vram_refusal
from tinyagentos.cluster.lease_swap import (
    ClaimLease,
    _adapter_for,
    _resolve_broker,
    _unload_timeout,
    hold_seconds,
    take_and_give_back,
)

logger = logging.getLogger(__name__)

# The give-back's bounded poll of the engine's ready state (point 2).
SETTLE_POLL_S = 0.25


# --------------------------------------------------------------------------
# Point 2 addendum (lead msg 17745): the memory figure of a card whose give-back
# marker has ended WITHOUT a report newer than READY must not be used as free.
# Until such a report arrives, a claim on the card is refused "figure too old"
# (the smaller change of the lead's two options). Keyed by resource id.
# --------------------------------------------------------------------------
def mark_figure_stale(manager, resource: str) -> None:
    manager._stale_figure_cards.add(resource)
    manager._stale_figure_cards_at[resource] = time.time()


def figure_fresh(manager, resource: str) -> bool:
    """True when a device report newer than the give-back has arrived for *resource*."""
    if resource not in manager._stale_figure_cards:
        return True
    worker = manager._workers.get(resource.partition(":")[0])
    sampled = getattr(worker, "gpu_devices_sampled_at", None) if worker else None
    marked_at = manager._stale_figure_cards_at.get(resource)
    if sampled is not None and marked_at is not None and sampled > marked_at:
        manager._stale_figure_cards.discard(resource)
        manager._stale_figure_cards_at.pop(resource, None)
        return True
    return False


def stale_figure_refusal(manager, resource: str, required_mb: int):
    """The "figure too old" refusal for a card whose figure predates the give-back.

    Returns the refusal reason when the card's memory figure is stale (no report
    newer than the give-back has arrived), else None. The lead's smaller option
    (msg 17745): refuse rather than recompute the figure. A claim too large for
    any figure is refused by the caller's own ``vram_refusal`` anyway.
    """
    if figure_fresh(manager, resource):
        return None
    return "the memory figure of this card is too old: an engine is loading and no newer report has arrived"


# --------------------------------------------------------------------------
# Point 6: repeat the aggregate memory check where the lease is stored.
# --------------------------------------------------------------------------
def aggregate_refusal(manager, resource: str, required_mb: int):
    """The plain-path memory refusal for *resource*, re-checked at the store.

    Returns a refusal reason or None. For a worker WITH per-card rows this is
    the named card's free memory; for a worker WITHOUT them (one figure for the
    node) it is the aggregate against the worker's stored leases, which is the
    figure two concurrent plain claims could both pass in the first lock section.
    """
    worker = manager._worker_for_resource(resource)
    if worker is None:
        return None
    card = resource.partition(":")[2]
    refusal, _device = vram_refusal(worker, card, required_mb,
                                    manager._active_worker_leases(worker.name))
    return refusal


# --------------------------------------------------------------------------
# Point 8: retire an expired lease (and give its engine back) before a claim.
# --------------------------------------------------------------------------
def retire_expired_for_claim(manager, resource: str) -> bool:
    """Retire an UNSWEPT expired lease on *resource*; True when one was retired.

    A lease whose TTL elapsed but whose sweep has not run yet still holds an
    engine record whose give-back never fired. A claim on that card retires it
    through ``take_and_give_back`` (under ``_lease_lock``, which the caller
    holds) so the engine is given back and the point-2 returning rule decides.
    """
    now = time.time()
    stale = [lid for lid, lease in manager._leases.items()
             if lease.resource_id == resource and lease.expires_at <= now]
    for lid in stale:
        take_and_give_back(manager, lid)
        logger.debug("claim_lease: retired an unswept expired lease %s on %s", lid, resource)
    return bool(stale)


# --------------------------------------------------------------------------
# Point 7: renewal of a lease with an engine hold.
# --------------------------------------------------------------------------
async def renew_with_hold(manager, lease_id: str, ttl_seconds: float, epoch):
    """``renew_lease_with_previous`` with the engine-hold confirmation of point 7.

    A lease WITHOUT an engine hold takes the unchanged path. A lease WITH a hold
    confirms the engine's renewal BEFORE the new expiry is visible, outside
    ``_lease_lock``; a failed confirmation refuses the renewal and leaves the
    expiry as it was (a refusal, not "expired"). A new expiry that lies inside the
    hold already granted needs no engine call. Returns ``(lease, previous_expiry)``.
    """
    async with manager._lease_lock:
        lease = manager._leases.get(lease_id)
        if lease is None:
            return None, None
        if epoch is not None and epoch != lease.epoch:
            logger.warning("lease %s epoch mismatch", lease_id)
            return None, None
        now = time.time()
        if lease.expires_at <= now:
            take_and_give_back(manager, lease_id)  # an expiry gives the engine back
            return None, None
        record = manager._claim_leases.get(lease_id)
        previous_expiry = lease.expires_at
        if record is None:
            lease.expires_at = now + ttl_seconds   # no engine hold: unchanged (point 7)
            return lease, previous_expiry
        new_expiry = now + ttl_seconds
        if new_expiry <= getattr(record, "hold_until", 0.0):
            lease.expires_at = new_expiry          # inside the hold: no engine call
            return lease, previous_expiry

    # Outside the lock: confirm the engine's renewal with the SAME holder (pt 7).
    broker = await _resolve_broker(manager._broker_provider)
    new_hold_s = hold_seconds(ttl_seconds, broker)
    # Taken BEFORE the call: the engine counts from when it heard us, so a later
    # moment would promise a hold that ends sooner than written down here.
    asked_at = time.time()
    confirmed = await _confirm_engine_renewal(broker, record, new_hold_s)

    async with manager._lease_lock:
        lease = manager._leases.get(lease_id)
        record_now = manager._claim_leases.get(lease_id)
        if lease is None or record_now is not record:
            return None, None        # gone or replaced underneath us (the CR #2988 contract)
        if epoch is not None and epoch != lease.epoch:
            return None, None
        if lease.expires_at <= time.time():
            # It ran out while the engine was asked. From that moment the queue may
            # have started a job on the card, so it is not brought back to life.
            take_and_give_back(manager, lease_id)
            return None, None
        if not confirmed:
            # Engine renewal failed: the expiry stays as it was, a clear refusal
            # (not "expired"). previous_expiry tells the caller nothing was replaced.
            logger.info("lease %s: engine hold renewal failed; renewal refused, expiry kept",
                        lease_id)
            return None, previous_expiry
        record.hold_until = asked_at + new_hold_s
        lease.expires_at = time.time() + ttl_seconds
        return lease, previous_expiry


def seconds_left(manager, lease_id: str, epoch: str | None = None) -> float:
    """How long the lease still runs; 0 when it is gone, expired or replaced.

    A refused renewal and a lost lease both answer None. This tells them apart:
    after a refusal the lease lives on until its old expiry.
    """
    lease = (getattr(manager, "_leases", None) or {}).get(lease_id)
    if lease is None or (epoch is not None and epoch != getattr(lease, "epoch", epoch)):
        return 0.0
    return max(0.0, getattr(lease, "expires_at", 0.0) - time.time())


def renewal_refusal(manager, lease_id: str, epoch: str | None = None) -> dict | None:
    """What to tell a caller whose renewal was refused while the lease lives on, else None."""
    if lease_id not in (getattr(manager, "_claim_leases", None) or {}):
        return None   # no engine made room for this lease, so none can have refused
    left = seconds_left(manager, lease_id, epoch)
    if left <= 0:
        return None
    return {
        "error": "the engine that made room for this lease did not confirm the renewal; "
                 "the lease keeps its old expiry, try again before it ends",
        "lease_id": lease_id,
        "expires_at": manager._leases[lease_id].expires_at,
    }


async def _confirm_engine_renewal(broker, record: ClaimLease, new_hold_s: int) -> bool:
    """Renew the engine hold with the SAME holder; True when the engine agreed.

    Bounded; a failure is logged and returned as False (the caller refuses the
    renewal). Never raises.
    """
    if broker is None:
        return False
    adapter = _adapter_for(broker, record.adapter_name)
    if adapter is None:
        return False
    try:
        await asyncio.wait_for(
            adapter.renew(holder=record.holder, max_hold_s=new_hold_s),
            _unload_timeout(broker),
        )
        return True
    except Exception:  # noqa: BLE001 - the caller refuses the renewal
        logger.exception("claim hold renew failed for %s; renewal refused", record.engine)
        return False


# --------------------------------------------------------------------------
# Point 2: the give-back keeps the card blocked until the engine is really back.
# --------------------------------------------------------------------------
async def settle_give_back(manager, record: ClaimLease) -> None:
    """Load the engine back and keep the card blocked until it is genuinely back.

    Runs as the give-back's background task. The "returning" marker is set by
    ``give_back_claim`` and cleared here in the finally, so it ALWAYS ends: a
    worker or adapter that is gone clears it. Never raises.
    """
    try:
        broker = await _resolve_broker(manager._broker_provider)
        if broker is None:
            return
        async with broker.lock_for(record.card_uuid):
            adapter = _adapter_for(broker, record.adapter_name)
            if adapter is None:
                logger.debug("claim give-back: %s is gone; its hold ends on its own", record.engine)
                return
            loaded = await _load_with_retry(broker, adapter, record)
        # The card lock is released for the wait: the marker (not the lock) is
        # what blocks a claim, and holding the lock through a long wait would
        # stall the queue's own card use.
        if loaded:
            await _wait_ready_then_newer_report(manager, broker, record)
        else:
            await _wait_hold_end_then_newer_report(manager, broker, record)
    except Exception:  # noqa: BLE001 - the engine's own end of hold is the fallback
        logger.exception("claim give-back: %s was not given back; its hold ends on its own",
                         record.engine)
    finally:
        manager._returning_engines.pop(record.holder, None)


async def _load_with_retry(broker, adapter, record: ClaimLease) -> bool:
    """``adapter.load(holder=...)`` once, retried once on failure (point 2)."""
    for attempt in (1, 2):
        try:
            await asyncio.wait_for(adapter.load(holder=record.holder), _unload_timeout(broker))
            return True
        except Exception:  # noqa: BLE001 - retry once, then give up
            if attempt == 1:
                logger.debug("claim give-back: %s load failed; retrying once", record.engine)
    logger.warning("claim give-back: %s could not be loaded again; its hold ends on its own",
                   record.engine)
    return False


async def _worker_gone(manager, record: ClaimLease) -> bool:
    worker = manager._workers.get(record.resource_id.partition(":")[0])
    return worker is None or getattr(worker, "status", None) == "offline"


async def _newer_report(manager, record: ClaimLease, since: float) -> bool:
    """A device report sampled strictly after *since* has arrived for this card."""
    if await _worker_gone(manager, record):
        return True  # a gone worker clears the wait; the marker ends in the finally
    worker = manager._workers.get(record.resource_id.partition(":")[0])
    sampled = getattr(worker, "gpu_devices_sampled_at", None) if worker else None
    return sampled is not None and sampled > since


async def _wait_ready_then_newer_report(manager, broker, record: ClaimLease) -> None:
    """Wait until the engine reports READY, then a newer report (point 2)."""
    adapter = _adapter_for(broker, record.adapter_name) if broker else None
    if adapter is None or await _worker_gone(manager, record):
        return
    deadline = time.monotonic() + _ready_timeout(broker)
    ready_at = None
    while time.monotonic() < deadline:
        try:
            status = await asyncio.wait_for(adapter.status(), _unload_timeout(broker))
        except Exception:  # noqa: BLE001 - an unreadable engine keeps waiting
            status = None
        if isinstance(status, dict) and status.get("state") == "ready":
            ready_at = time.time()
            break
        await asyncio.sleep(SETTLE_POLL_S)
    if ready_at is None:
        logger.info("claim give-back: %s did not report ready in time; its hold ends on its own",
                    record.engine)
        # The figure on the card is from before the unload and no newer report
        # arrived: it must not be used as free (lead msg 17745).
        mark_figure_stale(manager, record.resource_id)
        return
    await _wait_for_newer_report(manager, broker, record, ready_at)


async def _wait_hold_end_then_newer_report(manager, broker, record: ClaimLease) -> None:
    """Load failed: stay blocked until the engine's end of hold + a newer report."""
    hold_until = getattr(record, "hold_until", 0.0) or (time.time() + record.hold_s)
    while time.time() < hold_until:  # wall clock: hold_until is a wall-clock instant
        if await _worker_gone(manager, record):
            return
        await asyncio.sleep(SETTLE_POLL_S)
    await _wait_for_newer_report(manager, broker, record, time.time())


async def _wait_for_newer_report(manager, broker, record: ClaimLease, since: float) -> bool:
    """Wait for a report newer than *since*; True when one arrived.

    When the bound runs out with no newer report, the marker ends but the card's
    memory figure is marked stale (lead msg 17745): it predates the give-back and
    must not be used as free until a newer report arrives.
    """
    deadline = time.monotonic() + _ready_timeout(broker)
    while time.monotonic() < deadline:
        if await _newer_report(manager, record, since):
            return True
        await asyncio.sleep(SETTLE_POLL_S)
    logger.debug("claim give-back: no newer report for %s before the bound; the marker ends, "
                 "the figure is stale until a newer report", record.engine)
    mark_figure_stale(manager, record.resource_id)
    return False


def _ready_timeout(broker) -> float:
    t = getattr(broker, "t", None)
    value = getattr(t, "ready_timeout_s", None)
    return float(value) if isinstance(value, (int, float)) and value > 0 else 30.0
