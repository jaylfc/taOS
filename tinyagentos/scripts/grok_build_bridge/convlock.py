"""Per-conversation turn lock for the taOS-Kilo bridge.

Same-conversation turns run strictly one at a time; different conversations
stay parallel under the inflight semaphore. Each conversation gets one
asyncio.Lock, created lazily on first use and dropped when its last
referencing turn releases it, so the registry does not grow without bound.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager


class ConversationLocks:
    """Lazily created, refcount-dropped per-conversation asyncio locks."""

    def __init__(self) -> None:
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    @property
    def locks(self) -> dict[str, asyncio.Lock]:
        """Snapshot of the live conversation -> lock map (test-visible)."""
        return {cid: lock for cid, (lock, _n) in self._locks.items()}

    @asynccontextmanager
    async def held(self, conversation_id: str):
        """Hold this conversation's lock for the duration of one turn.

        The lock is created on first use. The entry is dropped when the last
        referencing turn leaves it, so idle conversations cost nothing.
        """
        entry = self._locks.get(conversation_id)
        if entry is None:
            entry = (asyncio.Lock(), 0)
            self._locks[conversation_id] = entry
        lock, refs = entry
        self._locks[conversation_id] = (lock, refs + 1)
        acquired = False
        try:
            await lock.acquire()
            acquired = True
            yield
        finally:
            if acquired:
                lock.release()
            current = self._locks.get(conversation_id)
            if current is not None:
                if current[1] <= 1:
                    del self._locks[conversation_id]
                else:
                    self._locks[conversation_id] = (current[0], current[1] - 1)
