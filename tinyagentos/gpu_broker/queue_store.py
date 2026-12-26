"""Jobs and queue-events tables (SQLite). Every state transition is one event row."""
from __future__ import annotations

import json
import time
import uuid

from tinyagentos.base_store import BaseStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS gpu_queue_jobs (
    id TEXT PRIMARY KEY, status TEXT NOT NULL, prompt TEXT NOT NULL, size TEXT NOT NULL,
    chat_ref TEXT, agent TEXT, user_id TEXT, engine TEXT, app TEXT, error TEXT, result_path TEXT,
    created_at REAL NOT NULL, updated_at REAL NOT NULL,
    band INTEGER, priority INTEGER NOT NULL DEFAULT 0, device TEXT, model TEXT, started_at REAL, finished_at REAL
);
CREATE TABLE IF NOT EXISTS gpu_bookings (
    id TEXT PRIMARY KEY, start REAL NOT NULL, end REAL NOT NULL, title TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 0, owner TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active',
    device TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gpu_queue_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, ts REAL NOT NULL,
    state TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}', vram TEXT NOT NULL DEFAULT 'null'
);
CREATE INDEX IF NOT EXISTS idx_gpu_queue_events_job ON gpu_queue_events(job_id, id);
CREATE TABLE IF NOT EXISTS gpu_queue_config (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
_JOB_COLS = ("id", "status", "prompt", "size", "chat_ref", "agent", "user_id", "engine", "app", "error",
             "result_path", "created_at", "updated_at", "band", "priority", "device", "model", "started_at",
             "finished_at")
_UPDATABLE = {"status", "error", "result_path", "engine", "device", "model", "started_at", "finished_at"}
TERMINAL = ("done", "failed", "cancelled")


class QueueStore(BaseStore):
    SCHEMA = SCHEMA

    async def _post_init(self) -> None:
        async with self._db.execute("PRAGMA table_info(gpu_queue_jobs)") as cur:
            cols = {row[1] for row in await cur.fetchall()}
        # one guarded ALTER per column added after the table first shipped
        for col, ddl in (
            ("app", "ALTER TABLE gpu_queue_jobs ADD COLUMN app TEXT"),
            ("band", "ALTER TABLE gpu_queue_jobs ADD COLUMN band INTEGER"),
            ("priority", "ALTER TABLE gpu_queue_jobs ADD COLUMN priority INTEGER NOT NULL DEFAULT 0"),
            ("device", "ALTER TABLE gpu_queue_jobs ADD COLUMN device TEXT"),
            ("model", "ALTER TABLE gpu_queue_jobs ADD COLUMN model TEXT"),
            ("started_at", "ALTER TABLE gpu_queue_jobs ADD COLUMN started_at REAL"),
            ("finished_at", "ALTER TABLE gpu_queue_jobs ADD COLUMN finished_at REAL"),
        ):
            if col not in cols:
                await self._db.execute(ddl)
        await self._db.commit()

    async def create_job(self, *, prompt, size, chat_ref, agent, user_id, engine, app: str | None = None,
                         band: int | None = None) -> str:
        job_id, now = uuid.uuid4().hex[:12], time.time()
        await self._db.execute(
            "INSERT INTO gpu_queue_jobs (id,status,prompt,size,chat_ref,agent,user_id,engine,app,created_at,"
            "updated_at,band) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (job_id, "queued", prompt, size, chat_ref, agent, user_id, engine, app, now, now, band))
        await self._db.commit()
        return job_id

    async def update_job(self, job_id: str, **fields) -> None:
        bad = set(fields) - _UPDATABLE
        if bad:
            raise ValueError(f"cannot update {bad}")
        sets = ", ".join(f"{k} = ?" for k in fields)
        await self._db.execute(f"UPDATE gpu_queue_jobs SET {sets}, updated_at = ? WHERE id = ?",
                               (*fields.values(), time.time(), job_id))
        await self._db.commit()

    async def set_order(self, job_id: str, *, band: int | None = None, priority: int | None = None) -> bool:
        """Change a waiting job's band and/or priority. False when it already started (or finished)."""
        sets = {k: v for k, v in (("band", band), ("priority", priority)) if v is not None}
        cols = ", ".join(f"{k} = ?" for k in sets)
        cur = await self._db.execute(
            f"UPDATE gpu_queue_jobs SET {cols}, updated_at = ? WHERE id = ? AND status IN ('queued','blocked')",
            (*sets.values(), time.time(), job_id))
        await self._db.commit()
        return cur.rowcount > 0

    async def cancel_job(self, job_id: str) -> bool:
        """Mark a queued or blocked job cancelled. One statement, so it cannot race the start."""
        return await self._transition(job_id, "cancelled")

    async def claim_job(self, job_id: str) -> bool:
        """A worker takes a queued or blocked job; False if it was cancelled meanwhile."""
        return await self._transition(job_id, "starting")

    async def _transition(self, job_id: str, to: str) -> bool:
        cur = await self._db.execute(
            "UPDATE gpu_queue_jobs SET status = ?, updated_at = ? WHERE id = ? AND status IN ('queued','blocked')",
            (to, time.time(), job_id))
        await self._db.commit()
        return cur.rowcount > 0

    async def get_job(self, job_id: str) -> dict | None:
        async with self._db.execute(f"SELECT {','.join(_JOB_COLS)} FROM gpu_queue_jobs WHERE id = ?",
                                    (job_id,)) as cur:
            row = await cur.fetchone()
        return dict(zip(_JOB_COLS, row)) if row else None

    async def list_jobs(self, limit: int = 50, *, user_id: str | None = None,
                        states: list[str] | None = None) -> list[dict]:
        """Newest first, but every unfinished job before any finished one, so a limit never hides live work.
        ``user_id`` limits to one person's jobs; ``states`` to those statuses."""
        where, args = [], []
        if user_id is not None:
            where.append("user_id = ?")
            args.append(user_id)
        if states:
            where.append(f"status IN ({','.join('?' * len(states))})")
            args.extend(states)
        clause = f" WHERE {' AND '.join(where)}" if where else ""
        terminal = ",".join(f"'{s}'" for s in TERMINAL)
        async with self._db.execute(
                f"SELECT {','.join(_JOB_COLS)} FROM gpu_queue_jobs{clause}"
                f" ORDER BY (status IN ({terminal})), created_at DESC LIMIT ?", (*args, limit)) as cur:
            rows = await cur.fetchall()
        return [dict(zip(_JOB_COLS, r)) for r in rows]

    async def waiting_jobs(self) -> list[dict]:
        async with self._db.execute(
                f"SELECT {','.join(_JOB_COLS)} FROM gpu_queue_jobs WHERE status IN ('queued','blocked')") as cur:
            rows = await cur.fetchall()
        return [dict(zip(_JOB_COLS, r)) for r in rows]

    async def models_seen(self) -> list[str]:
        """Every model a job ran with, so a model nobody placed still shows in the settings."""
        async with self._db.execute(
                "SELECT DISTINCT model FROM gpu_queue_jobs WHERE model IS NOT NULL AND model != '' "
                "ORDER BY model") as cur:
            return [r[0] for r in await cur.fetchall()]

    async def add_event(self, job_id: str, state: str, detail: dict | None = None, vram: list | None = None) -> dict:
        """Append one event row and return it as the API shows it (with its id)."""
        ts = time.time()
        cur = await self._db.execute(
            "INSERT INTO gpu_queue_events (job_id, ts, state, detail, vram) VALUES (?,?,?,?,?)",
            (job_id, ts, state, json.dumps(detail or {}), json.dumps(vram)))
        await self._db.commit()
        return {"id": cur.lastrowid, "job_id": job_id, "ts": ts, "state": state, "detail": detail or {}, "vram": vram}

    async def get_config(self) -> dict:
        async with self._db.execute("SELECT key, value FROM gpu_queue_config") as cur:
            return {k: json.loads(v) for k, v in await cur.fetchall()}

    async def set_config(self, values: dict) -> None:
        await self._db.executemany(
            "INSERT INTO gpu_queue_config (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [(k, json.dumps(v)) for k, v in values.items()])
        await self._db.commit()

    async def first_event_times(self, job_id: str) -> list[dict]:
        """The first event of each state, over ALL of a job's events (``events`` stops at its limit)."""
        async with self._db.execute(
                "SELECT state, MIN(ts) FROM gpu_queue_events WHERE job_id = ? GROUP BY state", (job_id,)) as cur:
            return [{"state": state, "ts": ts} for state, ts in await cur.fetchall()]

    async def events(self, job_id: str | None = None, limit: int = 500) -> list[dict]:
        sql = "SELECT id, job_id, ts, state, detail, vram FROM gpu_queue_events"
        args: tuple = ()
        if job_id:
            sql, args = sql + " WHERE job_id = ?", (job_id,)
        async with self._db.execute(sql + " ORDER BY id LIMIT ?", (*args, limit)) as cur:
            rows = await cur.fetchall()
        return [{"id": i, "job_id": j, "ts": t, "state": s, "detail": json.loads(d), "vram": json.loads(v)}
                for i, j, t, s, d, v in rows]

    # -- booking CRUD -------------------------------------------------------

    async def create_booking(self, *, start: float, end: float, title: str, priority: int,
                             owner: str, device: str) -> str:
        """Create a new booking. Returns the booking id."""
        booking_id = uuid.uuid4().hex[:12]
        now = time.time()
        await self._db.execute(
            "INSERT INTO gpu_bookings (id,start,end,title,priority,owner,status,device) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (booking_id, start, end, title, priority, owner, "active", device))
        await self._db.commit()
        return booking_id

    async def list_bookings(self, *, user_id: str | None = None,
                            status: str | None = None, device: str | None = None) -> list[dict]:
        """List bookings, optionally filtered by user_id, status or device."""
        where, args = [], []
        if user_id is not None:
            where.append("owner = ?")
            args.append(user_id)
        if status is not None:
            where.append("status = ?")
            args.append(status)
        if device is not None:
            where.append("device = ?")
            args.append(device)
        clause = f" WHERE {' AND '.join(where)}" if where else ""
        async with self._db.execute(
                f"SELECT id, start, end, title, priority, owner, status, device FROM gpu_bookings{clause}",
                args) as cur:
            rows = await cur.fetchall()
        return [{"id": r[0], "start": r[1], "end": r[2], "title": r[3],
                 "priority": r[4], "owner": r[5], "status": r[6], "device": r[7]} for r in rows]

    async def get_booking(self, booking_id: str) -> dict | None:
        """Return one booking by id, or None."""
        async with self._db.execute(
                "SELECT id, start, end, title, priority, owner, status, device FROM gpu_bookings WHERE id = ?",
                (booking_id,)) as cur:
            row = await cur.fetchone()
        return {"id": row[0], "start": row[1], "end": row[2], "title": row[3],
                "priority": row[4], "owner": row[5], "status": row[6], "device": row[7]} if row else None

    async def cancel_booking(self, booking_id: str) -> bool:
        """Cancel a booking (set status to 'cancelled'). Returns True if one was cancelled."""
        cur = await self._db.execute(
            "UPDATE gpu_bookings SET status = 'cancelled' WHERE id = ?",
            (booking_id,))
        await self._db.commit()
        return cur.rowcount > 0