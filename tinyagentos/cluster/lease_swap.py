"""The claim makes the room: unload an idle resident engine so the lease is granted.

tsk-nu7htk round 6 (lead review 17699 on round-5 head be818cc8). A cluster claim
on a card whose memory is held by an IDLE resident engine used to be granted
"with swap" while nothing was actually unloaded. Round 5 made the claim really
unload the engine; round 6 makes the hold and the lease live and die together:

1. the hold strata-ctl gives the engine is sized to the lease (``max_hold_s =
   lease ttl + margin``), and every lease renewal renews the hold under the SAME
   claim-scoped holder, so the engine cannot reload into a card a lease still
   holds. The lease keeps the holder and the adapter name INTERNALLY (a
   ``ClaimLease`` on the manager), never in a response;
2. the claim that took the engine gives it back: after a release, an expiry
   (sweep) or a forced release (worker offline), and on every refusal that comes
   AFTER the unload was sent (time-out, not enough memory, card not measurable,
   lease lost at the final check, a cancelled request). The give-back is
   ``adapter.load(holder=<the claim's holder>)``, outside the lease lock; a
   failure is logged and the engine's own end of hold is the fallback;
3. the lease is stored while the card's per-card lock is still held;
4. the worker is looked at again at the final step, on the plain path too;
5. an engine reported ``held`` with no holder is held by somebody unknown and is
   never touched (the claim is refused), as ``engine_restart.py`` refuses it;
6. the client's time limit is longer than the unload's ``wait_s``, so an unload
   that ends exactly in time is not counted failed.

A claim runs on the CONTROLLER'S OWN card (the "local" worker) only: a card of
another machine keeps the plain refusal, because the controller cannot unload a
remote engine or measure a remote card between heartbeats.

The card's reported (heartbeat) rows are the trigger; the measurement after the
unload reads the broker's card source - this host's live probe for a local engine -
never the heartbeat rows, which are stale by up to the heartbeat interval.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
import uuid as uuidlib
from dataclasses import dataclass
from typing import Any

from tinyagentos.cluster.worker_protocol import GpuLease
from tinyagentos.gpu_broker.card_source import read_card
from tinyagentos.cluster.claim_card import claim_take_card

logger = logging.getLogger(__name__)

# How long the claim waits for the unload to finish (ruling limit 4). A broker
# timing (t.unload_timeout_s) wins when it is set; this is the floor.
UNLOAD_TIMEOUT_S = 30.0
# The claim's own bound is the unload timeout PLUS this grace, so the client's
# time limit is longer than the ``wait_s`` it tells strata-ctl to wait (review
# point 6): an unload that ends exactly in time is not counted failed.
UNLOAD_GRACE_S = 2.0
# The hold strata-ctl gives the engine is the lease ttl PLUS this margin
# (review point 1), so the engine reloads only after a lease that died without
# renewal has itself run out. A broker timing (t.hold_margin_s) wins when set.
HOLD_MARGIN_S = 300.0
# The controller's own worker name (card_source.LOCAL).
LOCAL = "local"


@dataclass
class ClaimLease:
    """The engine hold a claim took, kept on the manager and OUT of every response.

    Review point 1: the lease keeps the holder and the adapter name internally so
    a renewal can renew the hold with the same holder and a release can give the
    engine back to that holder. Nothing here is serialised into a claim response.
    """

    lease_id: str = ""
    resource_id: str = ""
    card_uuid: str = ""
    adapter_name: str = ""   # the adapter holding the engine for this claim
    holder: str = ""         # the claim-scoped holder name
    engine: str = ""         # the adapter's display label (== GpuLease.swap_engine)
    hold_s: int = 0          # the max_hold_s the unload used


def claim_holder() -> str:
    """The claim-scoped holder name this claim unloads under (ruling limit 1)."""
    return f"claim-{uuidlib.uuid4().hex[:12]}"


def hold_seconds(ttl_seconds: float, broker) -> int:
    """``max_hold_s`` for a lease of *ttl_seconds* (review point 1)."""
    margin = HOLD_MARGIN_S
    value = getattr(getattr(broker, "t", None), "hold_margin_s", None)
    if isinstance(value, (int, float)) and value > 0:
        margin = float(value)
    return int(ttl_seconds) + int(margin)


def _unload_timeout(broker) -> float:
    t = getattr(broker, "t", None)
    value = getattr(t, "unload_timeout_s", None)
    return float(value) if isinstance(value, (int, float)) and value > 0 else UNLOAD_TIMEOUT_S


def _loaded(status) -> bool:
    return isinstance(status, dict) and status.get("state") == "ready"


def _idle(status) -> bool:
    """An engine nobody holds: strata-ctl reports ``held`` False.

    An engine reported ``held`` is held by SOMEONE and is never touched - even
    when the holder name is missing it is held by somebody unknown, so the claim
    is refused rather than the engine overridden (review point 5, as
    ``engine_restart.py`` refuses a holder it does not name).
    """
    if not isinstance(status, dict):
        return False
    return not status.get("held")


def _on_card(spec, device: dict | None) -> bool:
    """The engine's ``gpu`` field names this card by index or uuid."""
    if not device:
        return False
    gpu = str(spec.gpu or "")
    if not gpu:
        return False
    return gpu == str(device.get("index", "")) or gpu.casefold() == (device.get("uuid") or "").casefold()


def _candidates(broker, worker_name: str, device: dict):
    """The adapters taOS could unload to free THIS card, idle and restartable.

    An ``exclusive`` or ``default`` gpu_engines entry hosted by the controller
    (worker None or "local"), on this card, with an engine-ctl that can stop it.
    An engine without restart_support is never a candidate (the refusal reason is
    the engine cannot be unloaded, not the worker filter).
    """
    from tinyagentos.gpu_broker.registry import restart_support

    out = []
    adapters = getattr(broker, "adapters", None) or {}
    for adapter in list(adapters.values()) if isinstance(adapters, dict) else list(adapters):
        spec = getattr(adapter, "spec", None)
        if spec is None:
            continue
        spec_worker = spec.worker if spec.worker not in (None, "") else LOCAL
        if spec_worker != worker_name:
            continue
        if not (spec.exclusive or spec.default):
            continue
        if restart_support(spec)[0] is not True:
            continue
        if not _on_card(spec, device):
            continue
        out.append(adapter)
    return out


def _adapter_for(broker, name: str):
    adapters = getattr(broker, "adapters", None) or {}
    return adapters.get(name) if isinstance(adapters, dict) else None


async def _resolve_broker(broker_or_provider: Any) -> Any:
    if callable(broker_or_provider):
        return await broker_or_provider()
    return broker_or_provider


async def give_back_engine(broker_or_provider, record: ClaimLease) -> None:
    """Load the engine back for the claim that unloaded it (review point 2).

    ``adapter.load(holder=<the claim's holder>)`` - strata-ctl refuses a load by
    any holder but the one it holds for. Run OUTSIDE the lease lock; a failure is
    logged and the engine's own end of hold (``max_hold_s``) is the fallback.
    Never raises.
    """
    try:
        broker = await _resolve_broker(broker_or_provider)
        if broker is None:
            logger.debug("claim give-back: no broker for %s; its hold ends on its own", record.engine)
            return
        adapter = _adapter_for(broker, record.adapter_name)
        if adapter is None:
            logger.debug("claim give-back: %s is gone; its hold ends on its own", record.engine)
            return
        await asyncio.wait_for(adapter.load(holder=record.holder), _unload_timeout(broker))
        logger.info("claim give-back: %s loaded again for holder %s", record.engine, record.holder)
    except Exception:  # noqa: BLE001 - the engine's own end of hold is the fallback
        logger.exception("claim give-back: %s could not be loaded again; its hold ends on its own",
                         record.engine)


async def renew_hold(broker_or_provider, record: ClaimLease, ttl_seconds: float) -> None:
    """Renew the engine hold with the SAME holder (review point 1).

    Run OUTSIDE the lease lock and bounded; a failure is logged and the hold's
    end of time is the fallback. Never raises.
    """
    try:
        broker = await _resolve_broker(broker_or_provider)
        if broker is None:
            return
        adapter = _adapter_for(broker, record.adapter_name)
        if adapter is None:
            return
        await asyncio.wait_for(
            adapter.renew(holder=record.holder, max_hold_s=hold_seconds(ttl_seconds, broker)),
            _unload_timeout(broker),
        )
    except Exception:  # noqa: BLE001 - the hold's end of time is the fallback
        logger.exception("claim hold renew failed for %s; its hold ends on its own", record.engine)


def give_back_claim(manager, record: ClaimLease | None) -> None:
    """Spawn a give-back for *record* (review point 2). Fire-and-forget; never raises.

    From this moment until the engine was asked to load, the card counts as busy
    (``engine_returning``): its reported memory still looks free.
    """
    if record is None:
        return
    manager._returning_engines[record.holder] = record.resource_id
    manager._spawn_background_task(_give_back_under_card_lock(manager, record))


def engine_returning(manager, resource: str) -> bool:
    """An engine is on its way back to this card; a claim must wait its turn."""
    return resource in manager._returning_engines.values()


async def _give_back_under_card_lock(manager, record: ClaimLease) -> None:
    # Under the card's lock, so the engine never loads into the card while
    # another claim or a queue job is using or measuring it.
    try:
        broker = await _resolve_broker(manager._broker_provider)
        if broker is None:
            return
        async with broker.lock_for(record.card_uuid):
            await give_back_engine(broker, record)
    except Exception:  # noqa: BLE001 - the engine's own end of hold is the fallback
        logger.exception("claim give-back: %s was not given back; its hold ends on its own", record.engine)
    finally:
        manager._returning_engines.pop(record.holder, None)


def renew_claim_hold(manager, record: ClaimLease | None, ttl_seconds: float) -> None:
    """Spawn a hold renewal for *record* (review point 1). Fire-and-forget; never raises."""
    if record is None:
        return

    async def renew() -> None:
        # released in the meantime: a late renewal must not hold the engine again
        if manager._claim_leases.get(record.lease_id) is record:
            await renew_hold(manager._broker_provider, record, ttl_seconds)

    manager._spawn_background_task(renew())


async def grant_lease(manager, resource: str, record: ClaimLease | None, card_lock: asyncio.Lock | None,
                      ttl_seconds: float, required_mb: int, caller: str, claim_channel: str, device):
    """Store the lease; whatever happens, free the card's lock and, without a lease, give back.

    A request that is cancelled while it waits for the lease lock ends here too.
    On the plain path (no swap) the card's per-card lock is taken here, across the
    store, so a queue job cannot be admitted onto the card while the lease is stored
    and a claim cannot be run over by a job that starts on the same card (tsk-4orsmy
    BUILD 4). A swap grant already holds the card lock from ``make_room_for_lease``.
    """
    lease = None
    if record is None and card_lock is None:  # plain path: take the card's lock (tsk-4orsmy)
        card_lock, refused = await claim_take_card(manager, resource, need_swap=False)
        if refused:
            logger.debug("claim_lease: %s refused, a queue job holds the card", resource)
            return None
    try:
        async with manager._lease_lock:
            if record is not None:
                device = manager.gpu_device(resource)
            lease, _ = store_granted_lease(manager, resource, record, ttl_seconds, required_mb,
                                           caller, claim_channel, device)
            return lease
    finally:
        if card_lock is not None:
            card_lock.release()
        if lease is None:
            give_back_claim(manager, record)


def store_granted_lease(manager, resource: str, record: ClaimLease | None, ttl_seconds: float,
                        required_mb: int, caller: str, claim_channel: str, device) -> tuple:
    """Store the lease for a granted claim and return ``(lease, record)``.

    The final section of every grant (review point 4): re-check the lease table
    AND repeat ``_worker_for_resource`` (a worker that went offline during the
    claim refuses), enforce the per-worker cap, then store the lease. For a swap
    grant the card's per-card lock is held by the caller across this call and the
    internal ``ClaimLease`` record is stored with it (review point 3); for the
    plain path *record* is None (no engine was held). Refusals return ``(None, None)``.
    """
    if manager.find_existing_lease(resource) is not None:
        logger.debug("claim swap: %s was leased before the grant", resource)
        return None, None
    worker = manager._worker_for_resource(resource)
    if worker is None:
        logger.debug("claim_lease: worker went offline before the grant for %s", resource)
        return None, None
    now = time.time()
    count = sum(1 for lease in manager._leases.values()
                if (parsed := manager._parse_resource_id(lease.resource_id))
                and parsed[0] == worker.name and lease.expires_at > now)
    if count >= manager._max_leases_per_worker:
        logger.debug("claim_lease: worker %s has reached max leases (%d), rejecting new claim",
                     worker.name, manager._max_leases_per_worker)
        return None, None
    lease_id = f"l_{secrets.token_hex(16)}"
    manager._lease_seq += 1
    epoch = f"{manager._generation}.{manager._lease_seq}"
    lease = GpuLease(
        lease_id=lease_id, resource_id=resource, caller=caller,
        expires_at=time.time() + ttl_seconds, required_vram_mb=required_mb,
        granted_at=time.time(), claim_channel=claim_channel, epoch=epoch,
        device=device, swap_engine=record.engine if record is not None else None,
    )
    manager._leases[lease_id] = lease
    if record is not None:
        record.lease_id = lease_id
        manager._claim_leases[lease_id] = record
    logger.info("Lease claimed: %s on %s by %r (ttl=%.0fs, vram=%d MiB)",
                lease_id, resource, caller, ttl_seconds, required_mb)
    return lease, record


def take_and_give_back(manager, lid: str) -> ClaimLease | None:
    """Pop the lease *lid* (and its internal record) and give the engine back.

    The lease-table pops run under ``_lease_lock`` (the caller holds it); the
    give-back is a bounded background task that runs outside the lock (review
    point 2). Returns the popped record so the caller can log it. The queue's
    waiting jobs are woken here too (tsk-4orsmy): this is the single point
    every lease removal (release, expiry, forced release) goes through.
    """
    manager._leases.pop(lid, None)
    record = manager._claim_leases.pop(lid, None)
    give_back_claim(manager, record)
    notify = getattr(manager, "notify_queue_freed", None)  # wake the queue's waiting jobs (tsk-4orsmy)
    if notify is not None:
        notify()
    return record


async def make_room_for_lease(manager, worker, resource: str, required_mb: int,
                              ttl_seconds: float) -> tuple[ClaimLease | None, asyncio.Lock | None]:
    """Unload an idle engine so *resource* has *required_mb* free, or refuse.

    Returns ``(record, card_lock)``: on a grant the record names the engine hold
    the claim took and *card_lock* is the per-card lock, STILL HELD, so the caller
    stores the lease under it (review point 3) and releases it after. On a refusal
    both are None and the engine, if one was taken, has been given back.

    Runs on the controller's own card only (ruling limit 5). Takes the card's
    per-card lock for the whole choose-unload-measure sequence (limit 2).
    """
    broker_provider = getattr(manager, "_broker_provider", None)
    if broker_provider is None:
        logger.debug("claim swap: no broker provider; refusing %s", resource)
        return None, None
    try:
        broker = await broker_provider()
    except Exception:  # noqa: BLE001 - a broker that cannot be built frees nothing
        logger.exception("claim swap: building the broker failed for %s", resource)
        return None, None
    if broker is None:
        logger.debug("claim swap: no broker to unload through; refusing %s", resource)
        return None, None

    # The card's uuid names the per-card lock and the measurement.
    device = _card_view(manager, worker, resource)
    card_uuid = (device or {}).get("uuid") or resource.partition(":")[2]
    lock = broker.lock_for(card_uuid)
    await lock.acquire()
    try:
        record = await _make_room_under_lock(manager, broker, worker, resource, required_mb,
                                             ttl_seconds, card_uuid)
    except BaseException:
        lock.release()
        raise
    if record is None:
        lock.release()
        return None, None
    return record, lock


async def _make_room_under_lock(manager, broker, worker, resource: str, required_mb: int,
                                ttl_seconds: float, card_uuid: str) -> ClaimLease | None:
    # Re-check the lease table and the worker under the card lock: another claim
    # may have been granted while this one waited for the lock (limit 2).
    if manager.find_existing_lease(resource) is not None:
        logger.debug("claim swap: %s was leased while waiting for the card", resource)
        return None
    if manager._worker_for_resource(resource) is None:
        logger.debug("claim swap: %s worker went offline while waiting for the card", resource)
        return None

    device = _card_view(manager, worker, resource)
    candidates = _candidates(broker, worker.name, device)
    if not candidates:
        logger.info("claim swap: no idle unloadable engine on %s; refusing %s", card_uuid, resource)
        return None

    holder = claim_holder()
    timeout_s = _unload_timeout(broker)
    hold_s = hold_seconds(ttl_seconds, broker)
    for adapter in candidates:
        label = adapter.spec.display_label
        try:
            status = await asyncio.wait_for(adapter.status(), timeout_s)
        except Exception:  # noqa: BLE001 - an unreadable engine is never touched
            logger.debug("claim swap: %s status unreadable; skipping", label)
            continue
        if not _loaded(status):
            continue  # already unloaded: nothing to reclaim, keep looking
        if not _idle(status):
            who = status.get("holder") or "a holder it does not name"
            logger.info("claim swap: %s is held by %s; refusing %s", label, who, resource)
            return None
        # Look at the worker again after the await (limit 2).
        if manager.find_existing_lease(resource) is not None:
            logger.debug("claim swap: %s was leased during the status read", resource)
            return None

        record = ClaimLease(resource_id=resource, card_uuid=card_uuid, adapter_name=adapter.name,
                            holder=holder, engine=label, hold_s=hold_s)
        unload_started = time.time()
        try:
            # The client's bound is the timeout PLUS the grace, longer than the
            # wait_s sent to strata-ctl (review point 6).
            await asyncio.wait_for(
                adapter.unload(holder=holder, reason="gpu lease claim", max_hold_s=hold_s,
                               wait_s=int(timeout_s)),
                timeout_s + UNLOAD_GRACE_S,
            )
        except asyncio.TimeoutError:
            logger.info("claim swap: %s did not unload within %.0fs; giving it back, refusing %s",
                        label, timeout_s, resource)
            give_back_claim(manager, record)
            return None
        except Exception:  # noqa: BLE001 - an unload that fails frees nothing
            logger.info("claim swap: %s did not unload; giving it back, refusing %s", label, resource)
            give_back_claim(manager, record)
            return None
        except asyncio.CancelledError:
            logger.info("claim swap: %s unload was cancelled; giving it back, refusing %s",
                        label, resource)
            give_back_claim(manager, record)
            raise
        logger.info("claim swap: %s unloaded for a claim (holder %s)", label, holder)

        # Measure the card again through the broker's card source (limit 3). The
        # sample must postdate the unload; a used memory that cannot be read is refused.
        try:
            measured = await read_card(broker, card_uuid, since=unload_started)
        except Exception:  # noqa: BLE001 - an unreadable measurement frees nothing
            measured = None
        except asyncio.CancelledError:
            give_back_claim(manager, record)
            raise
        if measured is None:
            logger.info("claim swap: card %s memory could not be measured after the unload; "
                        "giving it back, refusing %s", card_uuid, resource)
            give_back_claim(manager, record)
            return None
        free = measured.free_mb
        if free is None or free < required_mb:
            logger.info("claim swap: card %s has %s free after the unload, needs %d MiB; "
                        "giving it back, refusing %s", card_uuid, free, required_mb, resource)
            give_back_claim(manager, record)
            return None
        return record
    logger.info("claim swap: no idle resident engine on %s frees %d MiB; refusing %s",
                card_uuid, required_mb, resource)
    return None


def _card_view(manager, worker, resource: str):
    """The card the claim admitted against, as the manager reads it now."""
    getter = getattr(manager, "gpu_device", None)
    if getter is not None:
        try:
            return getter(resource)
        except Exception:  # noqa: BLE001
            return None
    return None
