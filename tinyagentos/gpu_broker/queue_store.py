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
    created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS gpu_queue_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, ts REAL NOT NULL,
    state TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}', vram TEXT NOT NULL DEFAULT 'null'
);
CREATE INDEX IF NOT EXISTS idx_gpu_queue_events_job ON gpu_queue_events(job_id, id);
"""
_JOB_COLS = ("id", "status", "prompt", "size", "chat_ref", "agent", "user_id", "engine", "app", "error",
             "result_path", "created_at", "updated_at")
_UPDATABLE = {"status", "error", "result_path", "engine"}


class QueueStore(BaseStore):
    SCHEMA = SCHEMA

    async def _post_init(self) -> None:
        async with self._db.execute("PRAGMA table_info(gpu_queue_jobs)") as cur:
            cols = {row[1] for row in await cur.fetchall()}
        if "app" not in cols:
            await self._db.execute("ALTER TABLE gpu_queue_jobs ADD COLUMN app TEXT")
            await self._db.commit()

    async def create_job(self, *, prompt, size, chat_ref, agent, user_id, engine, app: str | None = None) -> str:
        job_id, now = uuid.uuid4().hex[:12], time.time()
        await self._db.execute(
            "INSERT INTO gpu_queue_jobs (id,status,prompt,size,chat_ref,agent,user_id,engine,app,created_at,updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (job_id, "queued", prompt, size, chat_ref, agent, user_id, engine, app, now, now))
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

    async def list_jobs(self, limit: int = 50) -> list[dict]:
        async with self._db.execute(
                f"SELECT {','.join(_JOB_COLS)} FROM gpu_queue_jobs ORDER BY created_at DESC LIMIT ?",
                (limit,)) as cur:
            rows = await cur.fetchall()
        return [dict(zip(_JOB_COLS, r)) for r in rows]

    async def add_event(self, job_id: str, state: str, detail: dict | None = None, vram: list | None = None) -> None:
        await self._db.execute(
            "INSERT INTO gpu_queue_events (job_id, ts, state, detail, vram) VALUES (?,?,?,?,?)",
            (job_id, time.time(), state, json.dumps(detail or {}), json.dumps(vram)))
        await self._db.commit()

    async def events(self, job_id: str | None = None, limit: int = 500) -> list[dict]:
        sql = "SELECT id, job_id, ts, state, detail, vram FROM gpu_queue_events"
        args: tuple = ()
        if job_id:
            sql, args = sql + " WHERE job_id = ?", (job_id,)
        async with self._db.execute(sql + " ORDER BY id LIMIT ?", (*args, limit)) as cur:
            rows = await cur.fetchall()
        return [{"id": i, "job_id": j, "ts": t, "state": s, "detail": json.loads(d), "vram": json.loads(v)}
                for i, j, t, s, d, v in rows]
