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
from collections import OrderedDict

import httpx

from tinyagentos.activity.feed import A2A, MESSAGE, ActivityFeed, key
from tinyagentos.chat.mentions import parse_mentions
from tinyagentos.routes.a2a_bus import _bus_url
from tinyagentos.text_repair import clean_json

logger = logging.getLogger(__name__)

EVERY = 1.5
_AFTER_FAILURE = 15.0
_NOBODY_LOOKED = 60.0  # after that the next read begins anew: old messages are no news
_START_WINDOW = 86400.0
_START_LIMIT = 500
_LIMIT = 200
_SENDERS = 5000
_LATELY = 30 * 86400.0  # who did not write for so long is no reader any more
_WRITERS_KEPT = 3600.0
_WRITERS_LIMIT = 10000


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
        self._writers: dict[str, tuple[float, set[str] | None]] = {}  # thread -> until when, who wrote there lately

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
            # The thread stays as it came: a repaired name could be the name of another thread.
            fresh.append({**clean_json(m), "thread": m.get("thread")})
        if begin or len(data.get("messages") or []) >= _LIMIT:
            self._writers.clear()  # somebody can have written unseen
        for m in fresh:
            if isinstance(m.get("thread"), str) and (held := self._writers.get(m["thread"])) and held[1] is not None:
                held[1].add(key(m.get("from")))
        rooms: dict = {}
        last: dict = {}
        if fresh and not begin:
            for c in (await _get("/a2a/channels")).get("channels") or []:
                if isinstance(c, dict):
                    room = [c.get("channel"), c.get("members"), c.get("member_last_ts")]
                    if clean_json(room) == room:  # with a damaged name nobody can say who is in it: closed
                        rooms[room[0]], last[room[0]] = room[1:]
        silent = {t: await self._silent(t, rooms[t], last[t], handles)
                  for t in {m["thread"] for m in fresh if isinstance(m.get("thread"), str)}
                  if isinstance(rooms.get(t), list)}
        self._cursor = cursor
        self._senders.update(senders)  # with the cursor: no message is recorded twice
        while len(self._senders) > _SENDERS:
            self._senders.popitem(last=False)
        if not begin:
            for m in fresh:
                members = rooms.get(m.get("thread"))
                if isinstance(members, list) and members:  # a thread nobody can describe stays closed
                    self.feed.record(MESSAGE, m.get("from"), A2A, at=float(m["ts"]),
                                     to=self._readers(m, handles), members=members, about=str(m["thread"]),
                                     silent=silent[m["thread"]])

    async def _silent(self, thread: str, members: list, last: object, handles: list[str]) -> set[str]:
        """The members nobody knows that did not write there lately. When that
        cannot be found out there are none, and the thread stays closed."""
        unknown = {key(m) for m in members} - set(handles)
        if not unknown:
            return set()
        since = time.time() - _LATELY
        if isinstance(last, dict):
            return unknown & ({key(n) for n, ts in last.items() if isinstance(ts, (int, float)) and ts <= since}
                              - {key(n) for n, ts in last.items() if not isinstance(ts, (int, float)) or ts > since})
        held = self._writers.get(thread)
        if held is None or time.monotonic() >= held[0]:
            writers, keep = None, _AFTER_FAILURE
            try:
                rows = (await _get("/a2a/messages", {"thread": thread, "since": since, "limit": _WRITERS_LIMIT,
                                                     "fields": "from,ts"})).get("messages")
                if isinstance(rows, list):
                    keep = _WRITERS_KEPT
                    if len(rows) < _WRITERS_LIMIT:
                        writers = {key(r["from"]) for r in rows}
            except (httpx.HTTPError, ValueError, TypeError, AttributeError, KeyError):
                pass  # not known: closed
            held = self._writers[thread] = (time.monotonic() + keep, writers)
        return set() if held[1] is None else unknown - held[1]

    def _readers(self, message: dict, handles: list[str]) -> list[str]:
        sender = key(message.get("from"))
        first = self._senders.get(message.get("reply_to") or -1)
        line = str(message.get("body") or "").lstrip().split("\n", 1)[0]
        named = [first, *parse_mentions(line, handles).explicit]
        return [h for h in named if h and h != sender]  # all: each one is checked
