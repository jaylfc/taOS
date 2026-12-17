"""Bounded dedup guard for processed taOS message ids.

The bridge must never run one taOS user message twice (a redelivery after a
reconnect, for example). The guard remembers processed ids and evicts the
oldest half when it reaches MAX_SEEN, so memory stays bounded.
"""
from __future__ import annotations

#: Maximum bounded set of processed message ids (dedup guard).
MAX_SEEN = 1000


class SeenGuard:
    """Remembers processed message ids; bounded, oldest-half evicted."""

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._order: list[str] = []

    def __contains__(self, msg_id: str) -> bool:
        return msg_id in self._seen

    def mark(self, msg_id: str) -> None:
        """Record *msg_id* as processed, evicting the oldest half when full."""
        if msg_id in self._seen:
            return
        if len(self._seen) >= MAX_SEEN:
            for old in self._order[: MAX_SEEN // 2]:
                self._seen.discard(old)
            self._order = self._order[MAX_SEEN // 2:]
        self._seen.add(msg_id)
        self._order.append(msg_id)