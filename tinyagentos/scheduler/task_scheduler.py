"""Store for scheduled routines: rows, run results, presets, idempotent apply.
Schema and presets live in task_schema.py. A guarded _post_init (ALTER ... ADD
COLUMN) brings existing databases up, so today's scheduler.db with the old
preset rows opens unchanged: they keep their commands and show "cannot run"."""
from __future__ import annotations

import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from croniter import croniter

from tinyagentos.base_store import BaseStore
from tinyagentos.scheduler.routine_actions import is_dispatchable
from tinyagentos.scheduler.task_presets import apply_preset as _apply_preset
from tinyagentos.scheduler.task_presets import seed_presets as _seed_presets
from tinyagentos.scheduler.task_schema import DEFAULT_PRESETS, SCHEDULER_SCHEMA
from tinyagentos.scheduler.task_upgrade import next_run_or_none, upgrade_schema

_TASK_FIELDS = (
    "id, name, agent_name, schedule, command, description, enabled, "
    "last_run, next_run, created_at, timezone, last_started_at"
)


def _row_to_task(r) -> dict:
    return {
        "id": r[0], "name": r[1], "agent_name": r[2], "schedule": r[3],
        "command": r[4], "description": r[5], "enabled": bool(r[6]),
        "last_run": r[7], "next_run": r[8], "created_at": r[9],
        "timezone": r[10] or "", "last_started_at": r[11],
        "cannot_run": not is_dispatchable(r[4]),
    }


class TaskScheduler(BaseStore):
    SCHEMA = SCHEDULER_SCHEMA

    async def _post_init(self) -> None:
        # Bring the table up (guarded ALTERs) and, on a pre-upgrade database,
        # recompute every stale next_run once (task_upgrade.py, round 3).
        await upgrade_schema(self._db, self.next_after)
        # Seed the default presets, replacing an old-default preset row (the
        # commands nobody can run) while an edited one stays (task_presets.py).
        await _seed_presets(self._db, DEFAULT_PRESETS)
        await self._db.commit()

    # -- rows ---------------------------------------------------------------

    async def add_task(
        self, name: str, schedule: str, command: str, agent_name: str | None = None,
        description: str = "", timezone: str = "",
    ) -> int:
        now = int(time.time())
        next_run = self.next_after({"schedule": schedule, "timezone": timezone or ""}, now)
        cursor = await self._db.execute(
            "INSERT INTO scheduled_tasks (name, agent_name, schedule, command,"
            " description, created_at, timezone, next_run) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (name, agent_name, schedule, command, description, now, timezone or "", next_run),
        )
        await self._db.commit()
        return cursor.lastrowid

    async def list_tasks(self, agent_name: str | None = None) -> list[dict]:
        sql = f"SELECT {_TASK_FIELDS} FROM scheduled_tasks"
        params: list = []
        if agent_name:
            sql += " WHERE agent_name = ?"
            params.append(agent_name)
        sql += " ORDER BY name"
        async with self._db.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
        tasks = [_row_to_task(r) for r in rows]
        latest = await self._latest_results([t["id"] for t in tasks])
        for task in tasks:
            task["last_result"] = latest.get(task["id"])
        return tasks

    async def get_task(self, task_id: int) -> dict | None:
        async with self._db.execute(
            f"SELECT {_TASK_FIELDS} FROM scheduled_tasks WHERE id = ?", (task_id,)
        ) as cursor:
            r = await cursor.fetchone()
        if r is None:
            return None
        task = _row_to_task(r)
        latest = await self._latest_results([task_id])
        task["last_result"] = latest.get(task_id)
        return task

    async def update_task(self, task_id: int, **kwargs) -> bool:
        sets: list[str] = []
        params: list = []
        for field in ("name", "schedule", "command", "description", "agent_name", "timezone"):
            if field in kwargs:
                sets.append(f"{field} = ?")
                params.append(kwargs[field])
        if "enabled" in kwargs:
            sets.append("enabled = ?")
            params.append(int(kwargs["enabled"]))
        if not sets:
            return False
        # schedule/timezone/enabled changes make any stored next_run stale:
        # recompute it in the SAME write (tsk-phzxwl repair 7).
        recompute = bool({"schedule", "timezone", "enabled"} & kwargs.keys())

        async def work():
            cursor = await self._db.execute(
                f"UPDATE scheduled_tasks SET {', '.join(sets)} WHERE id = ?",
                (*params, task_id),
            )
            if cursor.rowcount == 0:
                return False
            if recompute:
                task = await self.get_task(task_id)
                # A broken schedule (an old row) stores NULL, never raises:
                # the change or the switch-off goes through (round 3, point 2).
                await self._db.execute(
                    "UPDATE scheduled_tasks SET next_run = ? WHERE id = ?",
                    (next_run_or_none(self.next_after, task, time.time()), task_id),
                )
            return True

        return bool(await self._immediate_write(work, what="task update"))

    async def delete_task(self, task_id: int) -> bool:
        async def work():
            await self._db.execute("DELETE FROM task_runs WHERE task_id = ?", (task_id,))
            cursor = await self._db.execute(
                "DELETE FROM scheduled_tasks WHERE id = ?", (task_id,)
            )
            return cursor.rowcount > 0

        return bool(await self._immediate_write(work, what="task delete"))

    async def list_enabled(self) -> list[dict]:
        sql = (
            "SELECT id, name, schedule, command, last_run, created_at, timezone,"
            " next_run FROM scheduled_tasks WHERE enabled = 1"
        )
        async with self._db.execute(sql) as cursor:
            return [
                {"id": r[0], "name": r[1], "schedule": r[2], "command": r[3],
                 "last_run": r[4], "created_at": r[5], "timezone": r[6] or "",
                 "next_run": r[7]}
                for r in await cursor.fetchall()
            ]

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

    async def claim_run(self, task_id: int, prev_last_run, run_ts: int, next_run: int) -> int | None:
        """Atomically claim a due instant AND open its run row in ONE
        transaction (lead lesson: history sits in the same transaction as the
        change). Guarded on the previous last_run still matching, so two
        concurrent ticks cannot both fire a due instant; also refuses while a
        run is already open (ok IS NULL), so a tick never stacks a second run.
        Returns the new run id, or None when the claim was lost or one is open."""
        async def work():
            open_row = await self._db.execute(
                "SELECT 1 FROM task_runs WHERE task_id = ? AND ok IS NULL LIMIT 1",
                (task_id,),
            )
            if await open_row.fetchone():
                return None  # a run is already open: the database holds the lock
            cursor = await self._db.execute(
                "UPDATE scheduled_tasks SET last_run = ?, next_run = ?, "
                "last_started_at = ? "
                "WHERE id = ? AND enabled = 1 "
                "AND ((last_run IS NULL AND ? IS NULL) OR last_run = ?)",
                (run_ts, next_run, run_ts, task_id, prev_last_run, prev_last_run),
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

    # -- schedule ------------------------------------------------------------

    def next_after(self, task: dict, base: float) -> int:
        """First cron match strictly after *base*, in the task's own time
        zone, so a wall-clock schedule stays right across both changes of
        the clock (a nonexistent 02:00 lands on the 03:00 jump; an ambiguous
        02:30 lands on the first of the two)."""
        zone = ZoneInfo(task.get("timezone") or "UTC")
        it = croniter(task["schedule"], datetime.fromtimestamp(base, zone))
        return int(it.get_next(float))

    async def next_run_for(self, task_id: int, now: float) -> int | None:
        """The next due epoch for a task after *now* (None when unknown)."""
        task = await self.get_task(task_id)
        if task is None:
            return None
        return self.next_after(task, now)

    async def is_due(self, task_id: int, now: float) -> bool:
        task = await self.get_task(task_id)
        if task is None or not task["enabled"] or task["cannot_run"]:
            return False
        if not croniter.is_valid(task["schedule"]):
            return False
        base = task["last_run"] or task["created_at"]
        return self.next_after(task, base) <= now

    # -- presets ------------------------------------------------------------

    async def get_presets(self) -> list[dict]:
        async with self._db.execute(
            "SELECT id, name, description, tasks FROM task_presets ORDER BY name"
        ) as cursor:
            rows = await cursor.fetchall()
        out = []
        for r in rows:
            tasks = json.loads(r[3])
            out.append({
                "id": r[0], "name": r[1], "description": r[2], "tasks": tasks,
                "can_run_all": all(is_dispatchable(t.get("command", "")) for t in tasks),
            })
        return out

    async def apply_preset(self, preset_id: int, agent_name: str) -> dict:
        """Apply a preset to one agent, skipping tasks that cannot run. The
        body lives in task_presets.py (the skip and old-default rules)."""
        return await _apply_preset(self, preset_id, agent_name)
