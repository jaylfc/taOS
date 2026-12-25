"""Which of the owner's models its screensavers may show, and which were used.

The switch itself lives in the registry database: a row per (owner, model)
counts as shown when there is none. This module reads and writes it, and notes
every use of a model: the LLM gateway, a coding session and a code review all
say which model answered and under which principal, and only a known owner's
use is recorded.

A write is at most one per minute per (owner, model, agent), decided in memory
before anything is read, and it never disturbs the request it belongs to.
"""
from __future__ import annotations

import asyncio
import logging
import time

from tinyagentos.activity.models import PREFIX
from tinyagentos.activity.feed import key
from tinyagentos.task_utils import _create_supervised_task

logger = logging.getLogger(__name__)

MINUTE = 60.0
_CAP = 1000
_NON_AGENTS = frozenset({"local"})

__all__ = ["ensure_tables", "note", "note_use", "uses", "read_off", "set_off"]


async def ensure_tables(conn) -> None:
    """The two tables, idempotently: shown and used."""
    await conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS activity_model_shown (
            user_id    TEXT    NOT NULL,
            model      TEXT    NOT NULL,
            shown      INTEGER NOT NULL,
            PRIMARY KEY (user_id, model)
        );
        CREATE TABLE IF NOT EXISTS activity_model_use (
            user_id       TEXT    NOT NULL,
            model         TEXT    NOT NULL,
            canonical_id  TEXT    NOT NULL,
            last_at       REAL    NOT NULL,
            PRIMARY KEY (user_id, model, canonical_id)
        );
        """
    )
    await conn.commit()


def _principal(principal: str) -> bool:
    """A user or node or the host is no agent and is never noted for."""
    return not (principal.startswith("user:") or principal.startswith("node:")
                or principal == "local")


def _owner(state: object, principal: str) -> tuple[str, str] | None:
    """(owner, canonical_id) for a principal that is an agent, else None.

    A configured agent's name first (its registry row and its owner), then the
    registry itself. Neither is a known agent: nothing is noted.
    """
    config = getattr(state, "config", None)
    entries = getattr(config, "agents", None) or []
    wanted = key(principal)
    for entry in entries:
        if isinstance(entry, dict) and key(entry.get("name")) == wanted:
            cid = str(entry.get("registry_canonical_id") or "")
            owner = str(entry.get("user_id") or "")
            if cid and owner:
                return owner, cid
    return None


async def _agent(store, principal: str) -> tuple[str, str] | None:
    """(owner, canonical_id) the registry knows for *principal*, else None."""
    try:
        record = await store.get(principal)
    except Exception:  # noqa: BLE001 - an unreadable registry is no known agent
        return None
    if record is None:
        return None
    owner = str(record.get("user_id") or "")
    cid = str(record.get("canonical_id") or principal)
    return (owner, cid) if owner and cid else None


async def _resolve(state: object, store, principal: str) -> tuple[str, str] | None:
    """(owner, canonical_id) for *principal*, looking it up by name first."""
    owner = _owner(state, principal)
    if owner is not None:
        return owner
    if not _principal(principal):
        return None
    return await _agent(store, principal)


def _cooldown(state: object) -> dict:
    """The in-memory last-write time per (owner, model, agent), and the
    per-(principal, model) key before the owner is known. It forgets entries
    older than a minute once it holds more than 1000."""
    cache = getattr(state, "model_use_writes", None)
    if cache is None:
        cache = {}
        setattr(state, "model_use_writes", cache)
    now = time.time()
    if len(cache) > _CAP:
        for key in [k for k, t in cache.items() if now - t > MINUTE]:
            cache.pop(key, None)
    return cache


def _decided(state: object, key: tuple, now: float) -> bool:
    """True when this key may write: nothing recent for it. Records the time."""
    cache = _cooldown(state)
    if key in cache and now - cache[key] < MINUTE:
        return False
    cache[key] = now
    return True


def _note_key(principal: str, model: str) -> tuple[str, str]:
    """The key before the owner is known: (principal, model)."""
    return (principal, model)


def _loop() -> asyncio.AbstractEventLoop | None:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


def note(state: object, kind: str, principal: object, service: str,
         detail: str = "", at: float | None = None) -> None:
    """Record that a principal used *service*, under a background task.

    Nothing is noted for a non-agent principal or an unknown agent. Whatever
    fails here is logged by type only and never reaches the request, the list of
    session answers or the review. The write is at most one per minute per
    (owner, model, agent), decided before any read.
    """
    if not service.startswith(PREFIX):
        return
    principal = str(principal or "")
    if not principal or not _principal(principal):
        return
    store = getattr(state, "agent_registry", None)
    if store is None or getattr(store, "_db", None) is None:
        return
    task_set = getattr(state, "_background_tasks", None)
    loop = _loop()
    if task_set is None or loop is None:
        return  # no task set or no running loop: note nothing, never warn
    model = service[len(PREFIX):]
    now = at if at is not None else time.time()
    key = _note_key(principal, model)
    if not _decided(state, key, now):
        return  # this principal and model had a note in the last minute
    coro = _write(state, store, principal, model, now)
    try:
        _create_supervised_task(coro, task_set)
    except RuntimeError:  # no running loop: the coroutine was never awaited
        coro.close()
        logger.warning("activity: model use not scheduled (no loop)")


async def note_use(state: object, owner: str, cid: str, model: str, at: float | None = None) -> None:
    """Note a use for an owner you already know, with that canonical id (which
    may be empty for a session whose agent is not linked). Runs as a task."""
    store = getattr(state, "agent_registry", None)
    if store is None or getattr(store, "_db", None) is None:
        return
    task_set = getattr(state, "_background_tasks", None)
    if task_set is None or _loop() is None:
        return
    coro = _use_coro(state, store, owner, cid, model, at if at is not None else time.time())
    try:
        _create_supervised_task(coro, task_set)
    except RuntimeError:
        coro.close()


async def _use_coro(state: object, store, owner: str, cid: str, model: str, now: float):
    await _use(state, store, owner, cid, model, now)


async def _write(state: object, store, principal: str, model: str, now: float) -> None:
    """Resolve the owner and write the use once, unless this minute already
    wrote it. A failing write is logged by type only."""
    try:
        resolved = await _resolve(state, store, principal)
    except Exception as exc:  # noqa: BLE001
        logger.warning("activity: model use not resolved (%s)", type(exc).__name__)
        return
    if resolved is None:
        return
    # The coarse key above already holds the principal; the write is one per
    # (owner, model, agent) so a second agent of the same owner is its own.
    await _use(state, store, resolved[0], resolved[1], model, now)


async def _use(state: object, store, owner: str, cid: str, model: str, now: float) -> None:
    """One write per minute per (owner, model, agent), decided before the read."""
    if not _decided(state, (owner, model, cid), now):
        return
    try:
        async with store._write_lock:
            await store._db.execute(
                "INSERT INTO activity_model_use (user_id, model, canonical_id, last_at) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, model, canonical_id) DO UPDATE SET last_at = excluded.last_at",
                (owner, model, cid, now))
            await store._db.commit()
    except Exception as exc:  # noqa: BLE001 - the use log never disturbs the request
        logger.warning("activity: model use write failed (%s)", type(exc).__name__)


async def uses(store, owner: str, model: str | None = None, within: float | None = None):
    """(model, canonical_id, last_at) the owner used, optionally one model."""
    if store._db is None:
        return []
    sql = "SELECT model, canonical_id, last_at FROM activity_model_use WHERE user_id = ?"
    params: list = [owner]
    if model is not None:
        sql += " AND model = ?"
        params.append(model)
    if within is not None:
        sql += " AND last_at >= ?"
        params.append(time.time() - within)
    sql += " ORDER BY last_at"
    cur = await store._db.execute(sql, params)
    return [(r[0], r[1], r[2]) for r in await cur.fetchall()]


async def read_off(store, owner: str) -> set[str]:
    """The models this owner switched off; no row counts as shown."""
    if store._db is None:
        return set()
    cur = await store._db.execute(
        "SELECT model FROM activity_model_shown WHERE user_id = ? AND shown = 0", (owner,))
    return {r[0] for r in await cur.fetchall()}


async def set_off(store, owner: str, model: str, shown: bool) -> None:
    """Store the owner's switch for *model* (0 hidden, 1 shown)."""
    if store._db is None:
        raise RuntimeError("AgentRegistryStore not initialised")
    async with store._write_lock:
        await store._db.execute(
            "INSERT INTO activity_model_shown (user_id, model, shown) VALUES (?, ?, ?) "
            "ON CONFLICT(user_id, model) DO UPDATE SET shown = excluded.shown",
            (owner, model, 1 if shown else 0))
        await store._db.commit()