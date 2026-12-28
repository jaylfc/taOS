"""Collector credentials and live session rows.

Shares ``coding_sessions.db`` with ``CodingSessionStore`` in its own tables.
``online`` is never stored: it is worked out at read time from the
controller's clock. Only the hash of a collector credential is kept.
"""
from __future__ import annotations

import asyncio
import hashlib
import secrets
import time
import uuid
from datetime import UTC, datetime

from tinyagentos.base_store import BaseStore
from tinyagentos.coding_live.agent_links import KEEP_FIRST_PROJECT, LINKS_SCHEMA, AgentLinks
from tinyagentos.coding_live.ai_limits import SCHEMA as LIMITS_SCHEMA, AiLimits
from tinyagentos.coding_live.container_lines import LIFE_S, ContainerLines
from tinyagentos.coding_live.requests import SCHEMA as REQUESTS_SCHEMA, CollectorRequests
from tinyagentos.coding_live.wire import MAX_SESSIONS, Message, Row

CREDENTIAL_PREFIX = "taoscol_"
ONLINE_S = 60
FORGET_S = 24 * 3600
MAX_COLLECTORS_PER_USER = 20
MAX_SESSIONS_PER_USER = 500

_clock = time.time  # the controller's clock; replaced in tests

_SCHEMA = """
CREATE TABLE IF NOT EXISTS coding_live_collectors (
    collector_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    machine TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    approved_at REAL,
    revoked_at REAL,
    last_sync_at REAL,
    refused INTEGER NOT NULL DEFAULT 0,
    syncs INTEGER NOT NULL DEFAULT 0,
    container_id TEXT NOT NULL DEFAULT '',
    worker TEXT NOT NULL DEFAULT '',
    key_fp TEXT NOT NULL DEFAULT '',
    container TEXT NOT NULL DEFAULT '',
    file_sha TEXT NOT NULL DEFAULT '',
    pin TEXT NOT NULL DEFAULT '',
    issued_at REAL NOT NULL DEFAULT 0,
    prev_token_hash TEXT NOT NULL DEFAULT '',
    prev_issued_at REAL NOT NULL DEFAULT 0,
    prev_file_sha TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS coding_live_nonces (
    worker TEXT NOT NULL,
    nonce TEXT NOT NULL,
    seen_at REAL NOT NULL,
    PRIMARY KEY (worker, nonce)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_clc_machine
    ON coding_live_collectors(user_id, machine) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS coding_live_sessions (
    id TEXT PRIMARY KEY,
    collector_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    machine TEXT NOT NULL,
    instance TEXT NOT NULL,
    run TEXT NOT NULL,
    tuiui_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    project TEXT,
    first_project TEXT,
    state TEXT NOT NULL,
    state_since REAL,
    tool_pid INTEGER,
    tool_started REAL,
    reported_since REAL,
    activity TEXT,
    activity_since REAL,
    activity_reported REAL,
    UNIQUE (user_id, machine, instance, run, tuiui_id)
);
CREATE INDEX IF NOT EXISTS idx_cls_collector ON coding_live_sessions(collector_id);
"""

_COLLECTOR_COLS = (
    "collector_id", "user_id", "machine", "created_at", "approved_at",
    "revoked_at", "last_sync_at", "refused", "syncs", "container_id", "worker", "key_fp", "container",
    "file_sha", "pin", "issued_at", "prev_token_hash", "prev_issued_at", "prev_file_sha",
)


class SyncRefused(Exception):
    def __init__(self, status: int, error: str, **extra):
        self.status = status
        self.body = {"error": error, **extra}
        super().__init__(error)


def _hash(credential: str) -> str:
    return hashlib.sha256(credential.encode()).hexdigest()


def _iso(stamp: float | None) -> str | None:
    if stamp is None:
        return None
    return datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _online(last_sync_at: float | None, refused: int, now: float) -> bool:
    # A clock that has gone back gives a negative age: not online.
    return not refused and last_sync_at is not None and 0 <= now - last_sync_at <= ONLINE_S


class CodingLiveStore(CollectorRequests, ContainerLines, AgentLinks, AiLimits, BaseStore):
    SCHEMA = _SCHEMA + REQUESTS_SCHEMA + LINKS_SCHEMA + LIMITS_SCHEMA
    AUTOCOMMIT = True  # every write goes through _immediate_write

    _prefix = CREDENTIAL_PREFIX
    _digest = staticmethod(_hash)

    @staticmethod
    def _now() -> float:
        return _clock()

    async def _post_init(self) -> None:
        cur = await self._db.execute("PRAGMA table_info(coding_live_sessions)")
        have = {row[1] for row in await cur.fetchall()}
        for column, statement in (
            ("reported_since", "ALTER TABLE coding_live_sessions ADD COLUMN reported_since REAL"),
            ("activity", "ALTER TABLE coding_live_sessions ADD COLUMN activity TEXT"),
            ("activity_since", "ALTER TABLE coding_live_sessions ADD COLUMN activity_since REAL"),
            ("activity_reported", "ALTER TABLE coding_live_sessions ADD COLUMN activity_reported REAL"),
        ):
            if column not in have:
                await self._db.execute(statement)
        await self._links_post_init(have)
        cur = await self._db.execute("PRAGMA table_info(coding_live_collectors)")
        have = {row[1] for row in await cur.fetchall()}
        for column, kind in (("syncs", "INTEGER NOT NULL DEFAULT 0"),
                             ("container_id", "TEXT NOT NULL DEFAULT ''"),
                             ("worker", "TEXT NOT NULL DEFAULT ''"),
                             ("key_fp", "TEXT NOT NULL DEFAULT ''"),
                             ("container", "TEXT NOT NULL DEFAULT ''"),
                             ("file_sha", "TEXT NOT NULL DEFAULT ''"),
                             ("pin", "TEXT NOT NULL DEFAULT ''"),
                             ("issued_at", "REAL NOT NULL DEFAULT 0"),
                             ("prev_token_hash", "TEXT NOT NULL DEFAULT ''"),
                             ("prev_issued_at", "REAL NOT NULL DEFAULT 0"),
                             ("prev_file_sha", "TEXT NOT NULL DEFAULT ''")):
            if column not in have:
                await self._db.execute(
                    f"ALTER TABLE coding_live_collectors ADD COLUMN {column} {kind}")

    async def _write(self, work, *, what: str):
        """A write that runs to its end. A caller cancelled while SQLite makes
        BEGIN wait would otherwise leave the transaction open for good."""
        task = asyncio.ensure_future(self._immediate_write(work, what=what))
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        return await asyncio.shield(task)

    async def _all(self, sql: str, params: tuple = ()) -> list:
        async with await self._db.execute(sql, params) as cur:
            return list(await cur.fetchall())

    async def _read(self, sql: str, params: tuple = ()) -> list:
        # One connection: wait out a write so half a sync is never read.
        async with self._tx_lock:
            return await self._all(sql, params)

    async def _collector(self, where: str, params: tuple) -> dict | None:
        rows = await self._all(
            f"SELECT {', '.join(_COLLECTOR_COLS)} FROM coding_live_collectors WHERE {where}",
            params,
        )
        return dict(zip(_COLLECTOR_COLS, rows[0])) if rows else None

    # -- credentials ------------------------------------------------------

    async def create_collector(self, user_id: str, machine: str) -> dict | None:
        """A new, not yet approved credential. None when the person already has
        a live one for this machine, or too many of them."""
        async def work():
            return await self._new_collector(user_id, machine)

        return await self._write(work, what="create collector")

    async def _new_collector(
        self, user_id: str, machine: str, *, approved_at: float | None = None
    ) -> dict | None:
        """``create_collector`` inside a write that is already open."""
        live = await self._all(
            "SELECT machine FROM coding_live_collectors "
            "WHERE user_id = ? AND revoked_at IS NULL AND container_id = ''", (user_id,))
        if len(live) >= MAX_COLLECTORS_PER_USER or (machine,) in [tuple(r) for r in live]:
            return None
        credential = CREDENTIAL_PREFIX + secrets.token_urlsafe(32)
        collector_id = uuid.uuid4().hex
        await self._db.execute(
            "INSERT INTO coding_live_collectors "
            "(collector_id, user_id, machine, token_hash, created_at, approved_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (collector_id, user_id, machine, _hash(credential), _clock(), approved_at),
        )
        return {"collector_id": collector_id, "machine": machine,
                "status": "waiting_approval", "credential": credential}

    async def collect_request(self, request_id: str) -> dict | None:
        """The credential of an allowed request, once. It takes the place of the
        machine's old one, all in one write: a step that fails leaves the request
        allowed, and a Remove lands wholly before or after. None: nothing to
        collect. ``{}``: the person has too many machines."""
        async def work():
            found = await self._all(
                "SELECT owner_id, machine FROM coding_live_requests "
                "WHERE request_id = ? AND status = 'accepted' AND expires_at > ?",
                (request_id, _clock()))
            if not found:
                return None
            owner, machine = found[0]
            held = await self._all(
                "SELECT collector_id, machine FROM coding_live_collectors "
                "WHERE user_id = ? AND revoked_at IS NULL AND container_id = ''", (owner,))
            old = [cid for cid, name in held if name == machine]
            if len(held) - len(old) >= MAX_COLLECTORS_PER_USER:
                return {}
            for collector_id in old:
                await self._revoke_in_write(owner, collector_id)
            made = await self._new_collector(owner, machine, approved_at=_clock())
            await self._db.execute(
                "UPDATE coding_live_requests SET status = 'collected' WHERE request_id = ?",
                (request_id,))
            return made

        return await self._write(work, what="collect collector request")

    async def list_collectors(self, user_id: str, *, with_allowed: bool = False) -> list[dict]:
        async with self._tx_lock:  # the time and the rows belong together
            now = _clock()
            rows = await self._all(
                "SELECT collector_id, machine, created_at, approved_at, last_sync_at, refused, "
                "container_id, worker, container FROM coding_live_collectors WHERE user_id = ? AND revoked_at IS NULL "
                "ORDER BY machine, created_at", (user_id,))
            # Under the same lock: a collect cannot show a machine twice.
            allowed = await self.allowed_requests(user_id, now) if with_allowed else []
        return [
            {
                "collector_id": cid,
                "machine": f"{name} on {worker}" if container_id else machine,
                "status": "waiting_approval" if approved is None
                else "online" if _online(last, refused, now) else "offline",
                "created_at": _iso(created), "last_seen_at": _iso(last),
                "container_id": container_id, "worker": worker,
            }
            for cid, machine, created, approved, last, refused, container_id, worker, name in rows
        ] + allowed

    async def approve(self, user_id: str, collector_id: str) -> bool:
        async def work():
            cur = await self._db.execute(
                "UPDATE coding_live_collectors SET approved_at = COALESCE(approved_at, ?) "
                "WHERE collector_id = ? AND user_id = ? AND revoked_at IS NULL",
                (_clock(), collector_id, user_id))
            return cur.rowcount > 0

        return await self._write(work, what="approve collector")

    async def revoke(self, user_id: str, collector_id: str) -> bool:
        async def work():
            return await self._revoke_in_write(user_id, collector_id)

        return await self._write(work, what="revoke collector")

    async def _revoke_in_write(self, user_id: str, collector_id: str) -> bool:
        cur = await self._db.execute(
            "UPDATE coding_live_collectors SET revoked_at = ? "
            "WHERE collector_id = ? AND user_id = ? AND revoked_at IS NULL",
            (_clock(), collector_id, user_id))
        if cur.rowcount == 0:
            return False
        await self._db.execute(
            "DELETE FROM coding_live_sessions WHERE collector_id = ?", (collector_id,))
        await self._forget_limits("collector_id", collector_id)
        return True


    async def by_credential(self, credential: str) -> dict | None:
        digest, now = _hash(credential), _clock()
        async with self._tx_lock:
            who = await self._collector(
                "(token_hash = ? OR prev_token_hash = ?) AND revoked_at IS NULL", (digest, digest))
        if who is None or not who["container_id"]:
            return who  # a credential a person added by hand does not expire
        previous = who["prev_token_hash"] == digest
        if now - who["prev_issued_at" if previous else "issued_at"] > LIFE_S:
            return None
        if not previous and who["prev_token_hash"]:  # the new one arrived
            async def work():
                await self._db.execute(
                    "UPDATE coding_live_collectors SET prev_token_hash = '', prev_file_sha = '' "
                    "WHERE collector_id = ? AND token_hash = ?", (who["collector_id"], digest))

            await self._write(work, what="confirm collector credential")
        return who

    async def remove_user(self, user_id: str) -> list[str]:
        """A person who is removed keeps no rows and no working credential.
        Returns the Decision ids of their open requests, whose cards to end."""
        async def work():
            await self._db.execute("DELETE FROM coding_live_sessions WHERE user_id = ?", (user_id,))
            await self._db.execute("DELETE FROM coding_live_agent_links WHERE user_id = ?", (user_id,))
            await self._forget_limits_of_user(user_id)
            await self._db.execute(
                "UPDATE coding_live_collectors SET revoked_at = ? "
                "WHERE user_id = ? AND revoked_at IS NULL", (_clock(), user_id))
            # an allowed request must hand out no credential any more
            await self._db.execute(
                "UPDATE coding_live_requests SET status = 'denied' "
                "WHERE owner_id = ? AND status = 'accepted'", (user_id,))
            # An open one still has its card: as replaced, so that the sweep
            # ends it and tries again when that fails.
            rows = await self._all(
                "SELECT decision_id FROM coding_live_requests "
                "WHERE owner_id = ? AND status = 'pending'", (user_id,))
            await self._db.execute(
                "UPDATE coding_live_requests SET status = 'replaced' "
                "WHERE owner_id = ? AND status = 'pending'", (user_id,))
            return [r[0] for r in rows if r[0]]

        return await self._write(work, what="remove user")

    # -- sync -------------------------------------------------------------

    async def mark_refused(self, collector_id: str, syncs: int) -> None:
        """A rejected message: the rows stay, shown offline, until a full list.
        Not when a list was accepted since *syncs* was read: a count, because a
        clock can be set back."""
        async def work():
            await self._db.execute(
                "UPDATE coding_live_collectors SET refused = 1 WHERE collector_id = ? "
                "AND syncs = ?", (collector_id, syncs))

        await self._write(work, what="mark collector refused")

    async def _forget_expired(self, now: float) -> None:
        await self._db.execute(
            "DELETE FROM coding_live_sessions WHERE collector_id IN "
            "(SELECT collector_id FROM coding_live_collectors WHERE last_sync_at < ?)",
            (now - FORGET_S,))

    async def apply(self, collector_id: str, message: Message) -> int:
        """Apply one accepted message and return how many rows are held."""
        async def work():
            now = _clock()
            who = await self._collector("collector_id = ? AND revoked_at IS NULL", (collector_id,))
            if who is None:
                raise SyncRefused(401, "invalid_collector_credential")
            if who["approved_at"] is None:
                raise SyncRefused(403, "waiting_for_approval")
            if not message.full and not _online(who["last_sync_at"], who["refused"], now):
                raise SyncRefused(409, "full_list_required")
            await self._forget_expired(now)
            held = {
                (r[0], r[1], r[2]): r[3:]
                for r in await self._all(
                    "SELECT instance, run, tuiui_id, tool, tool_pid, tool_started, state, "
                    "state_since, reported_since, activity, activity_since, activity_reported "
                    "FROM coding_live_sessions WHERE collector_id = ?",
                    (collector_id,))
            }
            keys = set() if message.full else set(held) - {g.key for g in message.gone}
            for row in message.sessions:
                # A new app server run: nothing of the old run can still exist.
                keys = {k for k in keys if k[0] != row.instance or k[1] == row.run}
                keys.add(row.key)
            if len(keys) > MAX_SESSIONS:
                raise SyncRefused(413, "too_many_sessions", limit=MAX_SESSIONS)
            others = await self._all(
                "SELECT COUNT(*) FROM coding_live_sessions "
                "WHERE user_id = ? AND collector_id != ?", (who["user_id"], collector_id))
            if others[0][0] + len(keys) > MAX_SESSIONS_PER_USER:
                raise SyncRefused(413, "too_many_sessions", limit=MAX_SESSIONS_PER_USER)
            for key in set(held) - keys:
                await self._db.execute(
                    "DELETE FROM coding_live_sessions WHERE collector_id = ? "
                    "AND instance = ? AND run = ? AND tuiui_id = ?", (collector_id, *key))
            for row in message.sessions:
                await self._upsert(who, row, held.get(row.key), now)
            await self._take_limits(who, message.limits, now)
            await self._db.execute(
                "UPDATE coding_live_collectors SET last_sync_at = ?, refused = 0, syncs = syncs + 1 "
                "WHERE collector_id = ?", (now, collector_id))
            return len(keys)

        return await self._write(work, what="collector sync")

    async def _upsert(self, who: dict, row: Row, before: tuple | None, now: float) -> None:
        reported = since = row.state_since
        activity = row.activity if row.state == "working" else None
        step = row.activity_since if activity else None
        began = min(step, now) if step is not None else None
        if step is not None and before is not None and (before[6], before[8]) == (activity, step):
            began = before[7]  # the same step: its first time stays, as below
        # The same transition keeps the time first stored for it: a skewed
        # machine must not move the clock, on a later sync or once the
        # controller's clock has passed what it reported.
        if before is not None and before[:4] == (
                row.tool, row.tool_pid, row.tool_started, row.state) and before[5] == reported:
            since = before[4]
        elif since is not None and since > now and before is not None and before[5] is None \
                and before[4] is not None and before[:4] == (
                    row.tool, row.tool_pid, row.tool_started, row.state):
            since = before[4]  # stored before the reported time was kept
        elif since is not None and since > now:
            since = now
        await self._db.execute(
            "INSERT INTO coding_live_sessions (id, collector_id, user_id, machine, instance, "
            "run, tuiui_id, tool, project, first_project, state, state_since, tool_pid, tool_started, reported_since, "
            "activity, activity_since, activity_reported) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (user_id, machine, instance, run, tuiui_id) DO UPDATE SET "
            "tool = excluded.tool, project = excluded.project, " + KEEP_FIRST_PROJECT + "state = excluded.state, "
            "state_since = excluded.state_since, tool_pid = excluded.tool_pid, "
            "tool_started = excluded.tool_started, reported_since = excluded.reported_since, "
            "activity = excluded.activity, activity_since = excluded.activity_since, "
            "activity_reported = excluded.activity_reported",
            (uuid.uuid4().hex, who["collector_id"], who["user_id"], who["machine"],
             *row.key, row.tool, row.project, row.project, row.state, since,
             row.tool_pid, row.tool_started, reported, activity, began, step),
        )

    # -- reading ----------------------------------------------------------

    async def list_sessions(self, user_id: str) -> list[dict]:
        """This person's rows, as a device sees them."""
        async with self._tx_lock:  # the time and the rows belong together
            return await self._sessions_now(user_id)

    async def _sessions_now(self, user_id: str) -> list[dict]:
        now = _clock()
        rows = await self._all(
            # Rows are kept per line; a container's is shown by its names.
            "SELECT s.id, CASE WHEN c.container_id != '' THEN c.container || ' on ' || "
            "c.worker ELSE s.machine END AS shown, s.tool, s.project, s.state, s.state_since, "
            "c.last_sync_at, c.refused, s.activity, s.activity_since FROM coding_live_sessions s "
            "JOIN coding_live_collectors c USING (collector_id) "
            "WHERE s.user_id = ? AND c.user_id = ? AND c.revoked_at IS NULL "
            "AND c.last_sync_at >= ? "  # expired rows are deleted by a sync, not here
            "ORDER BY shown, s.rowid", (user_id, user_id, now - FORGET_S))
        return [
            {
                "id": sid, "machine": machine, "tool": tool, "project": project,
                "state": state, "state_since": _iso(since),
                "online": (online := _online(last, refused, now)),
                "activity": activity if online else None,
                "activity_since": _iso(began) if online else None,
            }
            for sid, machine, tool, project, state, since, last, refused, activity, began in rows
        ]

    async def session_ids(self, collector_id: str) -> dict[tuple[str, str, str], str]:
        """The app's key on its machine -> the id that devices see."""
        async with self._tx_lock:
            return {(r[0], r[1], r[2]): r[3] for r in await self._all(
                "SELECT instance, run, tuiui_id, id FROM coding_live_sessions WHERE collector_id = ?",
                (collector_id,))}

    async def where_is(self, user_id: str, session_id: str) -> tuple[dict, bool, dict] | None:
        """This person's session: its collector, whether that one is online,
        and the app's key there. None: not theirs, or not there."""
        async with self._tx_lock:
            rows = await self._all(
                "SELECT collector_id, instance, run, tuiui_id FROM coding_live_sessions "
                "WHERE id = ? AND user_id = ?", (session_id, user_id))
            who = await self._collector(
                "collector_id = ? AND user_id = ? AND revoked_at IS NULL "
                "AND approved_at IS NOT NULL", (rows[0][0], user_id)) if rows else None
            if who is None:
                return None
            return (who, _online(who["last_sync_at"], who["refused"], _clock()),
                    dict(zip(("instance", "run", "id"), rows[0][1:])))
