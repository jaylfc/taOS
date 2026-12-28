"""Card tsk-jgyopv: ConversationLocks refcount unit tests.

Moved verbatim (same test names) out of tests/test_kilo_bridge_turn_concurrency.py
so the per-conversation lock unit is pinned in its own file. These two tests
exercise the ``ConversationLocks`` registry directly (not through the bridge),
guarding the refcount under cancellation: the queue claimed a cancelled waiter
leaks the entry, but live probing on the card head showed the ``finally`` block
decrements the refcount on every exit path (including ``CancelledError``), so
the entry is always dropped. They pin that behaviour so a future refactor cannot
reintroduce a leak.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BRIDGE_PKG_PARENT = REPO_ROOT / "tinyagentos" / "scripts"
if str(BRIDGE_PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(BRIDGE_PKG_PARENT))

from kilo_bridge.convlock import ConversationLocks  # noqa: E402


@pytest.mark.asyncio
async def test_cancelled_waiter_keeps_lock_refcount_balanced():
    """Cancelling a queued (or holding) turn never leaks the registry entry.

    Guard for the convlock refcount under cancellation. The queue claimed a
    cancelled waiter leaks the entry permanently; live probing on the card
    head showed the ``finally`` block decrements the refcount on every exit
    path (including ``CancelledError``), so the entry is always dropped. This
    test pins that behaviour so a future refactor cannot reintroduce a leak:
    after every waiter and the holder are cancelled, the registry must be
    empty again.
    """
    locks = ConversationLocks()
    cid = "conv-cancel"

    holder = locks.held(cid)
    await holder.__aenter__()
    assert locks._locks[cid][1] == 1

    # Two waiters queue behind the holder, then both are cancelled.
    w1 = asyncio.create_task(locks.held(cid).__aenter__())
    w2 = asyncio.create_task(locks.held(cid).__aenter__())
    await asyncio.sleep(0)
    assert locks._locks[cid][1] == 3

    for w in (w1, w2):
        w.cancel()
        try:
            await w
        except asyncio.CancelledError:
            pass
    await asyncio.sleep(0)
    assert locks._locks[cid][1] == 1, (
        f"cancelling queued waiters leaked refs: {locks._locks}")

    # Holder releases; registry must be empty again.
    await holder.__aexit__(None, None, None)
    assert locks.locks == {}, (
        f"lock registry not empty after cancel+release: {locks.locks}")

    # A fresh hold on the same conversation still works and self-cleans.
    async with locks.held(cid):
        assert locks._locks[cid][1] == 1
    assert locks.locks == {}, "registry not empty after a fresh hold"


@pytest.mark.asyncio
async def test_cancelled_holder_during_turn_drops_entry():
    """Cancelling the turn that HOLDS the lock still drops the entry.

    The holder is cancelled mid-turn (while awaiting its body); the
    ``finally`` block must release the lock and decrement the refcount so
    the conversation's entry is removed and a later turn can proceed.
    """
    locks = ConversationLocks()
    cid = "conv-holder-cancel"
    entered = asyncio.Event()

    async def _hold() -> None:
        async with locks.held(cid):
            entered.set()
            await asyncio.sleep(10)

    task = asyncio.create_task(_hold())
    await entered.wait()
    assert locks._locks[cid][1] == 1

    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    await asyncio.sleep(0)
    assert locks.locks == {}, (
        f"cancelled holder leaked the lock entry: {locks.locks}")

    # The lock is free again: a fresh hold acquires immediately.
    async with locks.held(cid):
        assert locks._locks[cid][1] == 1
    assert locks.locks == {}
