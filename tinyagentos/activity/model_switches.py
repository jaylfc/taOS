"""Which of the owner's models its screensavers may show, and which were used.

The switch itself lives in the registry database: a row per (owner, model)
counts as shown when there is none. This module reads and writes it, and notes
every use of a model: the LLM gateway, a coding session and a code review all
say which model answered and under which principal, and only a known owner's
use is recorded.

A write is at most one per minute per (owner, model, agent, route), decided in
memory before anything is read, and it never disturbs the request it belongs to.

Uses live in ``activity_model_use_route``, keyed over (owner, model, agent,
route). The old three-column ``activity_model_use`` is left exactly as it is on
dev and is never dropped, renamed or written by this program: a rollback brings
back the old program, which needs that table, and ``ensure_tables`` copies its
rows into the route table on every start so a use the old program noted during a
rollback comes along afterwards.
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

__all__ = ["ensure_tables", "note", "note_use", "uses", "switches", "read_off", "set_off"]


async def ensure_tables(conn) -> None:
    """The tables, idempotently: shown, used (dev shape, for a rollback) and the
    route table this program reads and writes.

    The old ``activity_model_use`` keeps its dev shape (three-column key, no
    route column) and is never written by this program. Its rows are copied into
    ``activity_model_use_route`` on EVERY start, as route '', with
    ``ON CONFLICT DO UPDATE SET last_at = MAX(...)``: it can run twice, two
    openers do no harm, and a use an old program wrote during a rollback comes
    along at the next start (16787). MAX keeps the newer last_at, so re-copying
    is idempotent and never loses a newer time."""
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
        CREATE TABLE IF NOT EXISTS activity_model_use_route (
            user_id       TEXT    NOT NULL,
            model         TEXT    NOT NULL,
            canonical_id  TEXT    NOT NULL,
            route         TEXT    NOT NULL DEFAULT '',
            last_at       REAL    NOT NULL,
            PRIMARY KEY (user_id, model, canonical_id, route)
        );
        """
    )
    await conn.commit()
    # Copy the old rows in on every start (16787). SQLite needs "WHERE true" in
    # the SELECT before ON CONFLICT (verified on 3.46.1: without it the upsert is
    # a syntax error). MAX keeps the newer last_at, so running every start is
    # idempotent and monotonic: a use an old program wrote during a rollback is
    # picked up at the next start without ever losing a newer time.
    await conn.execute(
        """INSERT INTO activity_model_use_route (user_id, model, canonical_id, route, last_at)
           SELECT user_id, model, canonical_id, '', last_at FROM activity_model_use WHERE true
           ON CONFLICT(user_id, model, canonical_id, route)
           DO UPDATE SET last_at = MAX(last_at, excluded.last_at)"""
    )
    await conn.commit()


def _principal(principal: str) -> bool:
    """A user, node or the host is no agent and is never noted for."""
    if principal in _NON_AGENTS:
        return False
    return not (principal.startswith("user:") or principal.startswith("node:"))


async def _resolve(state: object, store, principal: str) -> tuple[str, str] | None:
    """(owner, canonical_id) for a principal that is an agent, else None.

    The gateway knows a configured agent by its name: its config entry gives the
    canonical id, and the registry's row says whose it is. Any other principal
    is looked up in the registry as it is.
    """
    if not _principal(principal):
        return None
    wanted = key(principal)
    entries = getattr(getattr(state, "config", None), "agents", None) or []
    cid = next((str(e.get("registry_canonical_id") or "") for e in entries
                if isinstance(e, dict) and key(e.get("name")) == wanted), "")
    record = await store.get(cid or principal)
    owner = str((record or {}).get("user_id") or "")
    return (owner, str(record["canonical_id"])) if owner else None


def _cooldown(state: object) -> dict:
    """The in-memory last write per key, as (model, time of the write, time of
    the newest use, newest time of a use that was stored).
    The key is the pair a write is throttled over: (principal, route) before the owner is known, and
    (owner, cid, route) for the write itself. It forgets entries older than a
    minute once it holds more than 1000."""
    cache = getattr(state, "model_use_writes", None)
    if cache is None:
        cache = {}
        setattr(state, "model_use_writes", cache)
    now = time.time()
    if len(cache) > _CAP:
        for old in [k for k, (_m, t, _at, _stored) in cache.items() if now - t > MINUTE]:
            cache.pop(old, None)
    return cache


def _decided(state: object, k: tuple, model: str, at: float | None = None) -> list[tuple[str, float]]:
    """The uses this key may write now, as (model, time); empty when it may not:
    the same model was written in the last minute.

    A CHANGE of model always goes through, even inside a minute: A then B then A
    must store the second A, or B would stay the newest for ever. The same model
    again inside the minute stays throttled, and only its time is remembered. By
    this controller's clock, never by the time of the use: that one can come from
    another machine and may lie in the past. A late use of another model, older
    than the one remembered, is written but not remembered: else the next real
    change would be dropped. The remembered time goes with it when it was
    throttled, or the late use would be the newest one stored."""
    now = time.time()
    # A time in the future would make every later change look late.
    at = now if at is None else min(at, now)
    cache = _cooldown(state)
    held = cache.get(k)
    if held is not None:
        last, written, newest, stored = held
        if last != model and at < newest:
            if newest <= stored:
                return [(model, at)]
            cache[k] = (last, written, newest, newest)
            return [(last, newest), (model, at)]
        if last == model:
            at = max(at, newest)
            if now - written < MINUTE:
                cache[k] = (model, written, at, stored)
                return []
        # A different model: a change goes through (fall through to record it).
    cache[k] = (model, now, at, at)
    return [(model, at)]


def _loop() -> asyncio.AbstractEventLoop | None:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


def note(state: object, kind: str, principal: object, service: str,
         detail: str = "", at: float | None = None, route: str = "") -> None:
    """Record that a principal used *service*, under a background task.

    Nothing is noted for a non-agent principal or an unknown agent. Whatever
    fails here is logged by type only and never reaches the request, the list of
    session answers or the review. The write is at most one per minute per
    (owner, model, agent, route), decided before any read, and a change of model
    always goes through.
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
    k = (principal, route)
    due = _decided(state, k, model, now)
    if not due:
        return  # this principal and route had the same model in the last minute
    coro = _write(state, store, principal, due, route)
    try:
        _create_supervised_task(coro, task_set)
    except RuntimeError:  # no running loop: the coroutine was never awaited
        coro.close()
        logger.warning("activity: model use not scheduled (no loop)")


async def note_use(state: object, owner: str, cid: str, model: str, at: float | None = None,
                   route: str = "") -> None:
    """Note a use for an owner you already know, with that canonical id (which
    may be empty for a session whose agent is not linked). Runs as a task."""
    store = getattr(state, "agent_registry", None)
    if store is None or getattr(store, "_db", None) is None:
        return
    task_set = getattr(state, "_background_tasks", None)
    if task_set is None or _loop() is None:
        return
    coro = _use_coro(state, store, owner, cid, model, at if at is not None else time.time(), route)
    try:
        _create_supervised_task(coro, task_set)
    except RuntimeError:
        coro.close()


async def _use_coro(state: object, store, owner: str, cid: str, model: str, now: float,
                    route: str = "") -> None:
    await _use(state, store, owner, cid, model, now, route)


async def _write(state: object, store, principal: str, due: list[tuple[str, float]],
                 route: str = "") -> None:
    """Resolve the owner and write each use once, unless this minute already
    wrote the same model. A failure is logged by type only and frees the minute
    and the remembered model, so the next use is tried again."""
    try:
        resolved = await _resolve(state, store, principal)
    except Exception as exc:  # noqa: BLE001
        logger.warning("activity: model use not resolved (%s)", type(exc).__name__)
        _cooldown(state).pop((principal, route), None)
        return
    if resolved is None:
        return
    # The coarse key above already holds the principal; the write is one per
    # (owner, model, agent, route) so a second agent of the same owner is its own.
    for model, at in due:
        if not await _use(state, store, resolved[0], resolved[1], model, at, route):
            _cooldown(state).pop((principal, route), None)


async def _use(state: object, store, owner: str, cid: str, model: str, now: float,
               route: str = "") -> bool:
    """One write per minute per (owner, model, agent, route), decided before the
    read, and a change of model always goes through. False only when the write
    failed: then its minute and remembered model are free again."""
    due = _decided(state, (owner, cid, route), model, now)
    if not due:
        return True
    try:
        async with store._write_lock:
            for used, at in due:
                await store._db.execute(
                    "INSERT INTO activity_model_use_route (user_id, model, canonical_id, route, last_at) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(user_id, model, canonical_id, route) DO UPDATE SET last_at = MAX(last_at, excluded.last_at)",
                    (owner, used, cid, route, at))
            await store._db.commit()
    except Exception as exc:  # noqa: BLE001 - the use log never disturbs the request
        logger.warning("activity: model use write failed (%s)", type(exc).__name__)
        _cooldown(state).pop((owner, cid, route), None)
        return False
    return True


async def uses(store, owner: str, model: str | None = None, within: float | None = None):
    """(model, canonical_id, route, last_at) the owner used, optionally one model."""
    if store._db is None:
        return []
    sql = "SELECT model, canonical_id, route, last_at FROM activity_model_use_route WHERE user_id = ?"
    params: list = [owner]
    if model is not None:
        sql += " AND model = ?"
        params.append(model)
    if within is not None:
        sql += " AND last_at >= ?"
        params.append(time.time() - within)
    sql += " ORDER BY last_at"
    cur = await store._db.execute(sql, params)
    return [(r[0], r[1], r[2], r[3]) for r in await cur.fetchall()]


async def switches(store, owner: str) -> dict[str, bool]:
    """Every switch this owner has used: model -> shown. No row counts as shown."""
    if store._db is None:
        return {}
    cur = await store._db.execute(
        "SELECT model, shown FROM activity_model_shown WHERE user_id = ?", (owner,))
    return {r[0]: bool(r[1]) for r in await cur.fetchall()}


async def read_off(store, owner: str) -> set[str]:
    """The models this owner switched off."""
    return {model for model, on in (await switches(store, owner)).items() if not on}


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