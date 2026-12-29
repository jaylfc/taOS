"""Run rows of scheduled routines: latest result, history, claim, finish.

A mixin of TaskScheduler (task_scheduler.py), so it uses the store's own
connection and its BEGIN IMMEDIATE write path.
"""
from __future__ import annotations

import time


class TaskRunsMixin:
    # -- runs ---------------------------------------------------------------

    async def _latest_results(self, task_ids: list[int]) -> dict[int, dict]:
        if not task_ids:
            return {}
        placeholders = ",".join("?" for _ in task_ids)
        sql = (
            "SELECT task_id, started_at, duration_ms, ok, reason FROM task_runs "
            "WHERE id IN (SELECT MAX(id) FROM task_runs WHERE task_id IN "
            f"({placeholders}) GROUP BY task_id)"
        )
        async with self._db.execute(sql, task_ids) as cursor:
            rows = await cursor.fetchall()
        return {
            r[0]: {"started_at": r[1], "duration_ms": r[2],
                   "ok": (None if r[3] is None else bool(r[3])),
                   "reason": r[4] or ""}
            for r in rows
        }

    async def list_runs(self, task_id: int, limit: int | None = None,
                        cursor: int | None = None) -> list[dict]:
        """The run history, newest first; *limit* caps it, *cursor* pages older."""
        sql = ("SELECT id, task_id, started_at, duration_ms, ok, reason FROM task_runs "
               "WHERE task_id = ?")
        params: list = [task_id]
        if cursor is not None:
            sql += " AND id < ?"
            params.append(cursor)
        sql += " ORDER BY id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        async with self._db.execute(sql, params) as cur:
            return [
                {"id": r[0], "task_id": r[1], "started_at": r[2],
                 "duration_ms": r[3], "ok": (None if r[4] is None else bool(r[4])),
                 "reason": r[5] or ""}
                for r in await cur.fetchall()
            ]

    async def claim_run(self, task_id: int, prev_last_run, run_ts: int, next_run: int,
                        seen: dict | None = None) -> int | None:
        """Atomically claim a due instant AND open its run row in ONE
        transaction (lead lesson: history sits in the same transaction as the
        change). Guarded on the previous last_run still matching, so two
        concurrent ticks cannot both fire a due instant. *seen* is the row the
        caller decided from: when its next_run, schedule, time zone or command
        was changed since, the claim is lost, so an edit is never overwritten
        by the old schedule. Also refuses while a
        run is already open (ok IS NULL), so a tick never stacks a second run.
        Returns the new run id, or None when the claim was lost or one is open."""
        async def work():
            open_row = await self._db.execute(
                "SELECT 1 FROM task_runs WHERE task_id = ? AND ok IS NULL LIMIT 1",
                (task_id,),
            )
            if await open_row.fetchone():
                return None  # a run is already open: the database holds the lock
            unchanged, seen_values = "", ()
            if seen is not None:
                unchanged = (" AND next_run IS ? AND schedule = ?"
                             " AND timezone = ? AND command = ?")
                seen_values = (seen["next_run"], seen["schedule"],
                               seen["timezone"], seen["command"])
            cursor = await self._db.execute(
                "UPDATE scheduled_tasks SET last_run = ?, next_run = ?, "
                "last_started_at = ? "
                "WHERE id = ? AND enabled = 1 "
                "AND ((last_run IS NULL AND ? IS NULL) OR last_run = ?)" + unchanged,
                (run_ts, next_run, run_ts, task_id, prev_last_run, prev_last_run,
                 *seen_values),
            )
            if cursor.rowcount == 0:
                return None
            row = await self._db.execute(
                "INSERT INTO task_runs (task_id, started_at, ok, reason) "
                "VALUES (?, ?, NULL, '')",
                (task_id, run_ts),
            )
            return row.lastrowid

        return await self._immediate_write(work, what="task claim")

    async def finish_run(self, run_id: int, *, ok: bool, reason: str = "",
                         duration_ms: int = 0) -> None:
        """Close an opened run row with the handler's outcome."""
        async def work():
            await self._db.execute(
                "UPDATE task_runs SET ok = ?, reason = ?, duration_ms = ? WHERE id = ?",
                (int(ok), reason, duration_ms, run_id),
            )

        await self._immediate_write(work, what="task run finish")

    async def record_run(self, task_id: int, *, ok: bool, reason: str = "",
                         duration_ms: int = 0, started_at: int | None = None) -> None:
        """Record one finished run WITHOUT claiming (run-now does not move
        the schedule, so there is no claim to pair the row with)."""
        started = int(time.time()) if started_at is None else started_at

        async def work():
            await self._db.execute(
                "INSERT INTO task_runs (task_id, started_at, duration_ms, ok, reason) "
                "VALUES (?, ?, ?, ?, ?)",
                (task_id, started, duration_ms, int(ok), reason),
            )

        await self._immediate_write(work, what="task run record")
