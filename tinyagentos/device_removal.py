"""Removing a paired device removes the whole association, in one place.

Every way out goes through here: the owner's Revoke, the device's own
``DELETE /api/device/v1/self``, Block and Unblock. Open pages of the owner are
told on the event stream.

A block keeps one thing: a row with the owner, platform, name and push token,
which is what refuses the same phone at the next register. Its key and rights
are gone.

History that a person reads (an answered Decision, a notification) holds its
own text and is left as it was.
"""
from __future__ import annotations

import asyncio
import logging

from tinyagentos.auth import AuthStoreCorruptError
from tinyagentos.device_pairing_qr import exact_address, limit_key
from tinyagentos.events.bus import SystemEvent

logger = logging.getLogger(__name__)

ADDED = "device.added"
REMOVED = "device.removed"
CHANGED = "device.changed"


async def announce(app_state, owner: str, kind: str, device_id: str) -> None:
    """Tell every open page of *owner*. The event names the device only."""
    bus = getattr(app_state, "event_bus", None)
    if bus is None or not owner:
        return
    try:
        await bus.publish_to(f"user:{owner}", SystemEvent(
            kind=kind, source="devices", targets=["user"],
            payload={"device_id": device_id},
        ))
    except Exception:
        logger.warning("could not publish %s", kind, exc_info=True)


async def _forget(app_state, device_id: str) -> None:
    """What is kept about a device outside its own row."""
    pairs = getattr(app_state, "device_pair_requests", None)
    if pairs is not None:
        await pairs.forget_device(device_id)
    orders = getattr(app_state, "session_order_store", None)
    if orders is not None:
        await orders.forget_device(device_id)
        await _settle(app_state)
    casts = getattr(app_state, "cast_tokens", None)
    if casts is not None:
        casts.revoke_for_device(device_id)


async def _settle(app_state, **which) -> None:
    from tinyagentos.session_orders.places import settle_all  # imports this module

    await settle_all(app_state, **which)


def user_delete_lock(app_state) -> asyncio.Lock:
    """One deletion at a time, also when an unfinished one is finished later.
    (No await between looking for the lock and setting it.)"""
    lock = getattr(app_state, "user_delete_lock", None)
    if lock is None:
        lock = app_state.user_delete_lock = asyncio.Lock()
    return lock


async def remove_device(app_state, device: dict) -> None:
    """Unpair. The row goes first: from then on the key opens nothing."""
    await app_state.device_store.revoke(device["device_id"])
    await _forget(app_state, device["device_id"])
    await announce(app_state, device["user_id"], REMOVED, device["device_id"])


async def block_device(app_state, device: dict) -> bool:
    changed = await app_state.device_store.block(device["device_id"])
    if changed:
        await _forget(app_state, device["device_id"])
        await announce(app_state, device["user_id"], CHANGED, device["device_id"])
    return changed


async def unblock_device(app_state, device: dict) -> bool:
    changed = await app_state.device_store.unblock(device["device_id"])
    if changed:
        await announce(app_state, device["user_id"], REMOVED, device["device_id"])
    return changed


async def device_paired(app_state, owner: str, device_id: str, address: str) -> None:
    """An approved pairing: the starts from that exact address no longer count
    against it, so that a person can unpair and pair again. Refused, closed and
    expired starts go on counting until the next approval."""
    limiter = getattr(app_state, "device_pair_limiter", None)
    # A global IPv6 caller is counted with its whole /64, which is not forgotten.
    if limiter is not None and address and limit_key(address) == exact_address(address):
        limiter.forget(limit_key(address))
    await announce(app_state, owner, ADDED, device_id)


async def forget_removed_devices(device_store, pair_requests, session_orders) -> None:
    """At start: what an earlier release left behind for unpaired devices."""
    paired = await device_store.paired_ids()
    await pair_requests.forget_devices_except(paired)
    await session_orders.forget_devices_except(paired)


async def finish_removed_people(auth, session_orders) -> None:
    """At start and in the sweep: a removal may have stopped half way.

    Only who was noted as leaving. Being absent from the accounts says nothing:
    a lost, emptied or older restored file looks just the same."""
    try:
        if auth.get_primary_user() is None:
            return  # no accounts to compare with; the note stays
        for user_id in await session_orders.people_leaving():
            if auth.get_user_by_id(user_id) is None:
                await session_orders.remove_user(user_id)
            else:
                await session_orders.stays(user_id)
    except AuthStoreCorruptError:
        logger.warning("the accounts cannot be read, removed people are looked at again later")
