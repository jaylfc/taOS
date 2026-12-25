"""The newest pulses: who turned to whom, when, and nothing else.

In memory only, never stored. A pulse names agents by the keys they are known
by (canonical id, handle or name, lower case, without "@"). Who may see it is
decided when it is read, for the owner who asks: ``tinyagentos.activity.view``.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from collections import deque
from collections.abc import Iterable
from typing import NamedTuple

from tinyagentos.activity.models import PREFIX

logger = logging.getLogger(__name__)

MESSAGE = "message"  # agent to agent over the A2A bus
REQUEST = "request"  # agent asks a service
ANSWER = "answer"  # the service answered
EXCHANGE = "exchange"  # asked and answered, known once the answer is there
SAVE = "save"  # agent gives a service something to keep

A2A = "a2a"
MEMORY = "memory"
REVIEWER = "reviewer"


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
    owner: str = ""  # of a coding session, only they see it
    detail: str = ""  # of a model: the provider that taOS asks
    about: str = ""  # of a message: the name of its thread
    silent: frozenset[str] = frozenset()  # members that did not write there lately
    by: str = ""  # the service that asks in the name of the agent; empty = the agent itself


class ActivityFeed:
    def __init__(self, maxlen: int = 4000) -> None:
        self.boot = secrets.token_hex(4)  # the numbers begin again with every start
        self._ring: deque[Pulse] = deque(maxlen=maxlen)
        self._seq = 0

    @property
    def last_seq(self) -> int:
        return self._seq

    def record(self, kind: str, agent: object, service: str, *, at: float | None = None,
               to: Iterable[object] = (), members: Iterable[object] = (),
               owner: str = "", detail: str = "", about: str = "", silent: Iterable[str] = (),
               by: str = "") -> None:
        self._seq += 1
        self._ring.append(Pulse(
            self._seq, time.time() if at is None else at, kind, key(agent), service,
            tuple(key(t) for t in to), frozenset(key(m) for m in members), owner, detail, about, frozenset(silent), key(by)))

    def pulses(self) -> list[Pulse]:
        return list(self._ring)


def note(state: object, kind: str, agent: object, service: str, detail: str = "") -> None:
    """For the routes: a picture must never break the work it shows."""
    feed = getattr(state, "activity_feed", None)
    if feed is None or not agent:
        return
    try:
        feed.record(kind, agent, service, detail=str(detail or ""))
    except Exception as exc:  # noqa: BLE001
        logger.warning("activity: not recorded (%s)", type(exc).__name__)
    _note_model_use(state, kind, agent, service)


def _note_model_use(state: object, kind: str, agent: object, service: str) -> None:
    """Remember that a known owner used a model, at most once per minute.

    Fires the write and forgets it: it must never disturb the model request.
    """
    if not service.startswith(PREFIX):
        return
    agent = str(agent or "")
    if not agent:
        return
    store = getattr(state, "agent_registry", None)
    if store is None or store._db is None:
        return
    try:
        asyncio.create_task(_write_model_use(store, agent, service[len(PREFIX):], time.time()))
    except Exception:  # noqa: BLE001 - no running loop must not break the request
        logger.warning("activity: model use not scheduled", exc_info=True)


async def _write_model_use(store, agent: str, model: str, last_at: float) -> None:
    """Resolve the owner of ``agent`` and note the use.

    ``agent`` is a ``user:<id>`` principal (a signed-in person) or an agent
    canonical_id; only a known owner is recorded.  A failing write never
    raises.
    """
    try:
        canonical_id = agent
        if agent.startswith("user:"):
            owner = agent[len("user:"):]
        else:
            record = await store.get(agent)
            if record is None:
                return
            owner = record.get("user_id") or ""
        if not owner:
            return
        await store.note_model_use(owner, model, canonical_id, last_at)
    except Exception:  # noqa: BLE001 - the use log never disturbs the request
        logger.exception("activity: model use write failed")
