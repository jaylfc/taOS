"""The newest pulses: who turned to whom, when, and nothing else.

In memory only, never stored. A pulse names agents by the keys they are known
by (canonical id, handle or name, lower case, without "@"). Who may see it is
decided when it is read, for the owner who asks: ``tinyagentos.activity.view``.
"""
from __future__ import annotations

import secrets
import time
from collections import deque
from collections.abc import Iterable
from typing import NamedTuple

MESSAGE = "message"  # agent to agent over the A2A bus
REQUEST = "request"  # agent asks a service
ANSWER = "answer"  # the service answered
SAVE = "save"  # agent gives a service something to keep

A2A = "a2a"
MEMORY = "memory"


def key(text: object) -> str:
    return str(text or "").strip().lstrip("@").lower()


class Pulse(NamedTuple):
    seq: int
    at: float
    kind: str
    agent: str
    service: str
    to: tuple[str, ...] = ()  # the agents a message is for, empty when not known
    members: frozenset[str] = frozenset()  # everybody in the thread of a message


class ActivityFeed:
    def __init__(self, maxlen: int = 1000) -> None:
        self.boot = secrets.token_hex(4)  # the numbers begin again with every start
        self._ring: deque[Pulse] = deque(maxlen=maxlen)
        self._seq = 0

    @property
    def last_seq(self) -> int:
        return self._seq

    def record(self, kind: str, agent: object, service: str, *, at: float | None = None,
               to: Iterable[object] = (), members: Iterable[object] = ()) -> None:
        self._seq += 1
        self._ring.append(Pulse(
            self._seq, time.time() if at is None else at, kind, key(agent), service,
            tuple(key(t) for t in to), frozenset(key(m) for m in members)))

    def pulses(self) -> list[Pulse]:
        return list(self._ring)


def note(state: object, kind: str, agent: object, service: str) -> None:
    """For the routes: a picture must never break the work it shows."""
    feed = getattr(state, "activity_feed", None)
    if feed is not None and agent:
        feed.record(kind, agent, service)
