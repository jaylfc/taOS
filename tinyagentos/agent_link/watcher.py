"""Keeps the tied sockets on whatever address and card number the bridge has now.

Every tick reads the kernel only (no Incus call): a bridge that appears late,
gets a new address, or is made again under a new interface number gets new
sockets, and the old ones are closed.
"""
from __future__ import annotations

import asyncio
import logging

from tinyagentos.agent_link.bridge import card_address
from tinyagentos.agent_link.sockets import CardSockets, TieError

logger = logging.getLogger(__name__)

INTERVAL_SECS = 5.0


class LinkListeners:
    def __init__(self, apps, *, read_address=card_address, interval: float = INTERVAL_SECS):
        """``apps(card)`` gives ``{port: asgi_app}`` for that card."""
        self._apps = apps
        self._read = read_address
        self._interval = interval
        self._cards: list[str] = []
        self._bound: dict[str, CardSockets] = {}
        self._lock = asyncio.Lock()
        self.failures: dict[str, str] = {}

    @property
    def cards(self) -> list[str]:
        return list(self._cards)

    def set_cards(self, cards: list[str]) -> None:
        self._cards = list(cards)

    def address(self, card: str) -> str | None:
        bound = self._bound.get(card)
        return bound.address if bound else None

    def sockets(self, card: str) -> list:
        bound = self._bound.get(card)
        return list(bound.sockets) if bound else []

    def _fail(self, card: str, reason: str) -> None:
        if self.failures.get(card) != reason:
            logger.warning("agent link: %s", reason)
        self.failures[card] = reason

    async def _close(self, card: str) -> None:
        bound = self._bound.pop(card, None)
        if bound:
            await bound.close()

    async def tick(self) -> set[str]:
        """Bring the sockets up to date; the cards that got new ones."""
        async with self._lock:
            changed: set[str] = set()
            for card in [c for c in self._bound if c not in self._cards]:
                await self._close(card)
            for card in self._cards:
                current = self._read(card)
                if current is None:
                    await self._close(card)
                    self._fail(card, f"the card {card} does not exist or has no IPv4 address")
                    continue
                old = self._bound.get(card)
                if old is not None and old.key == current:
                    continue
                try:
                    try:
                        new = CardSockets(card, *current, self._apps(card))
                    except TieError:
                        if old is None:
                            raise
                        await self._close(card)  # the old sockets may hold the port
                        new = CardSockets(card, *current, self._apps(card))
                except TieError as exc:
                    await self._close(card)
                    self._fail(card, str(exc))
                    continue
                await self._close(card)
                self._bound[card] = new
                self.failures.pop(card, None)
                changed.add(card)
                logger.info("agent link: listening for agents on %s (%s)", card, new.address)
            return changed

    async def run(self, on_bound) -> None:
        """Tick for ever; ``on_bound(cards)`` is awaited apart from the loop."""
        pending: set[asyncio.Task] = set()
        try:
            while True:
                try:
                    changed = await self.tick()
                    if changed:
                        task = asyncio.create_task(on_bound(changed))
                        pending.add(task)
                        task.add_done_callback(pending.discard)
                except Exception:  # noqa: BLE001 - the watcher must not die
                    logger.exception("agent link: watcher tick failed")
                await asyncio.sleep(self._interval)
        finally:
            for task in pending:
                task.cancel()

    async def close(self) -> None:
        async with self._lock:
            for card in list(self._bound):
                await self._close(card)
