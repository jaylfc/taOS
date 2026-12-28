"""In-process fan-out of queue changes to open ``/api/gpu/stream`` connections.

Each subscriber gets a bounded queue; when a slow reader falls behind, the
oldest item is dropped and counted (the reader re-syncs from the REST snapshot
the app fetches on reconnect). Items are ``(kind, payload)``: ``event`` (a
queue-event row), ``reordered`` (positions changed), ``config``.
"""
from __future__ import annotations

import asyncio

MAXSIZE = 500


class EventHub:
    def __init__(self) -> None:
        self._subs: set[asyncio.Queue] = set()
        self.dropped = 0

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=MAXSIZE)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    def publish(self, kind: str, payload=None) -> None:
        for q in list(self._subs):
            while True:
                try:
                    q.put_nowait((kind, payload))
                    break
                except asyncio.QueueFull:
                    try:
                        q.get_nowait()
                        self.dropped += 1
                    except asyncio.QueueEmpty:  # pragma: no cover - cannot be both full and empty
                        break
