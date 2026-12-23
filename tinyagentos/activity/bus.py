"""Messages between agents, read from the A2A bus for the activity feed.

Read only while somebody looks: a device that asks for the activity makes one
read for everybody, at most every ``EVERY`` seconds. Of a message only sender,
thread, time and the agents it is for are kept. Its first line is looked at for
"@names" and forgotten at once: never stored, never logged.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import ChainMap, OrderedDict
from collections.abc import Mapping

import httpx

from tinyagentos.activity.feed import A2A, MESSAGE, ActivityFeed, key
from tinyagentos.chat.mentions import parse_mentions
from tinyagentos.routes.a2a_bus import _bus_url

logger = logging.getLogger(__name__)

EVERY = 1.5
_AFTER_FAILURE = 15.0
_NOBODY_LOOKED = 60.0  # after that the next read begins anew: old messages are no news
_START_WINDOW = 86400.0
_START_LIMIT = 500
_LIMIT = 200
_SENDERS = 5000


async def _get(path: str, params: dict | None = None) -> dict:
    async with httpx.AsyncClient(timeout=3.0) as client:
        resp = await client.get(f"{_bus_url()}{path}", params=params)
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else {}


class BusReader:
    def __init__(self, feed: ActivityFeed) -> None:
        self.feed = feed
        self._lock = asyncio.Lock()
        self._next = 0.0
        self._read_at: float | None = None
        self._cursor = 0.0
        self._senders: OrderedDict[int, str] = OrderedDict()  # message id -> who wrote it

    async def read(self, handles: list[str]) -> None:
        """``handles``: every agent that can be written to."""
        async with self._lock:
            now = time.monotonic()
            if now < self._next:
                return
            begin = self._read_at is None or now - self._read_at > _NOBODY_LOOKED
            try:
                await self._read(begin, handles)
            except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError) as exc:
                self._next = time.monotonic() + _AFTER_FAILURE
                # Only the kind of fault: the text of an exception can carry a message.
                logger.warning("activity: the A2A bus cannot be read (%s)", type(exc).__name__)
                return
            self._read_at = time.monotonic()
            self._next = self._read_at + EVERY

    async def _read(self, begin: bool, handles: list[str]) -> None:
        since = time.time() - _START_WINDOW if begin else self._cursor
        data = await _get("/a2a/messages", {"since": since, "limit": _START_LIMIT if begin else _LIMIT})
        # Held aside until the whole read worked, else a failed one loses them.
        cursor, senders, fresh = self._cursor, {}, []
        for m in data.get("messages") or []:
            if not isinstance(m, dict) or not isinstance(m.get("id"), int) or not isinstance(m.get("ts"), (int, float)):
                continue
            if m["id"] in self._senders or m["id"] in senders:
                continue
            cursor = max(cursor, m["ts"])
            senders[m["id"]] = key(m.get("from"))
            fresh.append(m)
        rooms: dict = {}
        if fresh and not begin:
            rooms = {
                c.get("channel"): c.get("members")
                for c in (await _get("/a2a/channels")).get("channels") or [] if isinstance(c, dict)
            }
        self._cursor = cursor
        if not begin:
            known = ChainMap(senders, self._senders)
            for m in fresh:
                members = rooms.get(m.get("thread"))
                if isinstance(members, list) and members:  # a thread nobody can describe stays closed
                    self.feed.record(MESSAGE, m.get("from"), A2A, at=float(m["ts"]),
                                     to=self._readers(m, handles, known), members=members)
        self._senders.update(senders)
        while len(self._senders) > _SENDERS:
            self._senders.popitem(last=False)

    def _readers(self, message: dict, handles: list[str], senders: Mapping[int, str]) -> list[str]:
        sender = key(message.get("from"))
        first = senders.get(message.get("reply_to") or -1)
        if first and first != sender:
            return [first]
        line = str(message.get("body") or "").lstrip().split("\n", 1)[0]
        return [h for h in parse_mentions(line, handles).explicit if h != sender]  # all: each one is checked
