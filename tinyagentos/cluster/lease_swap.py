"""The claim makes the room: unload an idle resident engine so the lease is granted.

tsk-nu7htk round 5 (lead ruling 17680, option a). A cluster claim on a card whose
memory is held by an IDLE resident engine used to be granted "with swap" while
nothing was actually unloaded - the lease holder got a card that was still full.

A claim on the CONTROLLER'S OWN card (the "local" worker) now unloads the engine
through the adapter's own ``unload`` with a claim-scoped holder, re-measures the
card through the broker's card source, and only then grants:

1. an engine held by a job or by anybody else is never touched - the claim is
   refused with the reason;
2. one claim at a time per card: choose, unload, measure and grant under the same
   per-card lock, looking at the worker again after every await;
3. the lease is granted only after the card's free memory was MEASURED again and
   is enough; a used memory that cannot be read is refused;
4. the unload has a time limit; when it runs out the claim is refused, no lease is
   left behind, and the engine is asked to load again only by its next user (the
   claim never calls ``load``);
5. a card of another machine keeps the plain refusal: the controller cannot unload
   a remote engine or measure a remote card between heartbeats.

The card's reported (heartbeat) rows are the trigger; the measurement after the
unload reads the broker's card source - this host's live probe for a local engine -
never the heartbeat rows, which are stale by up to the heartbeat interval.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid as uuidlib

from tinyagentos.gpu_broker.card_source import read_card

logger = logging.getLogger(__name__)

# How long the claim waits for the unload to finish (ruling limit 4). A broker
# timing (t.unload_timeout_s) wins when it is set; this is the floor.
UNLOAD_TIMEOUT_S = 30.0
# The hold strata-ctl gives the engine after the unload (seconds).
UNLOAD_HOLD_S = 300
# The controller's own worker name (card_source.LOCAL).
LOCAL = "local"


def claim_holder() -> str:
    """The claim-scoped holder name this claim unloads under (ruling limit 1)."""
    return f"claim-{uuidlib.uuid4().hex[:12]}"


def _unload_timeout(broker) -> float:
    t = getattr(broker, "t", None)
    value = getattr(t, "unload_timeout_s", None)
    return float(value) if isinstance(value, (int, float)) and value > 0 else UNLOAD_TIMEOUT_S


def _loaded(status) -> bool:
    return isinstance(status, dict) and status.get("state") == "ready"


def _idle(status) -> bool:
    """An engine nobody holds: strata-ctl reports held False / holder None.

    An engine a job (or anybody else) holds is never touched (ruling limit 1).
    """
    if not isinstance(status, dict):
        return False
    if status.get("held"):
        return not status.get("holder")
    return True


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


async def _unload_for_claim(broker, adapter, holder: str, timeout_s: float) -> bool:
    """Unload *adapter* under *holder*, within *timeout_s*. True when it stopped."""
    await adapter.unload(holder=holder, reason="gpu lease claim", max_hold_s=UNLOAD_HOLD_S,
                         wait_s=int(timeout_s))
    return True


async def make_room_for_lease(manager, worker, resource: str, required_mb: int, leases) -> str | None:
    """Unload an idle engine so *resource* has *required_mb* free, or refuse.

    Returns the unloaded engine's display label on a grant, None on a refusal.
    Runs on the controller's own card only (ruling limit 5). Takes the card's
    per-card lock for the whole choose-unload-measure sequence (limit 2) and
    never calls ``load`` (limit 4).
    """
    broker_provider = getattr(manager, "_broker_provider", None)
    if broker_provider is None:
        logger.debug("claim swap: no broker provider; refusing %s", resource)
        return None
    try:
        broker = await broker_provider()
    except Exception:  # noqa: BLE001 - a broker that cannot be built frees nothing
        logger.exception("claim swap: building the broker failed for %s", resource)
        return None
    if broker is None:
        logger.debug("claim swap: no broker to unload through; refusing %s", resource)
        return None

    # The card's uuid names the per-card lock and the measurement.
    device = _card_view(manager, worker, resource)
    card_uuid = (device or {}).get("uuid") or resource.partition(":")[2]
    lock = broker.lock_for(card_uuid)
    async with lock:
        return await _make_room_under_lock(manager, broker, worker, resource, required_mb, leases, card_uuid)


async def _make_room_under_lock(manager, broker, worker, resource: str, required_mb: int,
                                leases, card_uuid: str) -> str | None:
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
            who = status.get("holder") or "a job"
            logger.info("claim swap: %s is held by %s; refusing %s", label, who, resource)
            return None
        # Look at the worker again after the await (limit 2).
        if manager.find_existing_lease(resource) is not None:
            logger.debug("claim swap: %s was leased during the status read", resource)
            return None

        unload_started = time.time()
        try:
            await asyncio.wait_for(
                adapter.unload(holder=holder, reason="gpu lease claim",
                               max_hold_s=UNLOAD_HOLD_S, wait_s=int(timeout_s)),
                timeout_s,
            )
        except asyncio.TimeoutError:
            logger.info("claim swap: %s did not unload within %.0fs; refusing %s", label, timeout_s, resource)
            return None
        except Exception:  # noqa: BLE001 - an unload that fails frees nothing
            logger.info("claim swap: %s did not unload; refusing %s", label, resource)
            return None
        logger.info("claim swap: %s unloaded for a claim (holder %s)", label, holder)

        # Measure the card again through the broker's card source (limit 3). The
        # sample must postdate the unload; a used memory that cannot be read is refused.
        try:
            measured = await read_card(broker, card_uuid, since=unload_started)
        except Exception:  # noqa: BLE001 - an unreadable measurement frees nothing
            measured = None
        if measured is None:
            logger.info("claim swap: card %s memory could not be measured after the unload; refusing %s",
                        card_uuid, resource)
            return None
        free = measured.free_mb
        if free is None or free < required_mb:
            logger.info("claim swap: card %s has %s free after the unload, needs %d MiB; refusing %s",
                        card_uuid, free, required_mb, resource)
            return None
        return label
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
