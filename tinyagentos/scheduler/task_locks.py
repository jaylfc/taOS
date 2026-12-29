"""Run lock and restart cleanup for scheduled routines (tsk-phzxwl repair 5).

A routine may have at most ONE run open at a time, and the claim that stops a
double run stays in the database, never in memory: an open run row (ok IS NULL)
IS the lock. Two ticks, a tick and a button press, or a second press all see
the same open row, so only the first wins.

A run left open by a restart (the process died mid-handler, so ok is still
NULL) is closed at start as failed with a plain reason, so the person sees the
truth instead of a routine that looks like it is still working forever.

Every helper takes the store and runs inside the store's own BEGIN IMMEDIATE
transaction (BaseStore._immediate_write), so the check-and-insert is atomic
against any other writer on the same connection.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

RESTART_REASON = "taOS restarted during this run"
STOPPED_REASON = "the run was stopped"


async def open_run_id(store, task_id: int) -> int | None:
    """The id of the task's open run row (ok IS NULL), or None when there is none."""
    cursor = await store._db.execute(
        "SELECT id FROM task_runs WHERE task_id = ? AND ok IS NULL ORDER BY id LIMIT 1",
        (task_id,),
    )
    row = await cursor.fetchone()
    return row[0] if row else None


async def lock_open_run(store, task_id: int, started_at: int) -> int | None:
    """Open a run row for *task_id* only when no run is open already.

    The whole check-and-insert is ONE transaction, so two callers racing on the
    same task cannot both open a run: the loser sees the winner's open row and
    gets None. Returns the new run id, or None when the routine is already
    running. This is the database-held lock: no in-memory state, so a restart
    or a second process sees the same open row.
    """
    async def work():
        cursor = await store._db.execute(
            "SELECT id FROM task_runs WHERE task_id = ? AND ok IS NULL ORDER BY id LIMIT 1",
            (task_id,),
        )
        if await cursor.fetchone():
            return None
        row = await store._db.execute(
            "INSERT INTO task_runs (task_id, started_at, ok, reason) VALUES (?, ?, NULL, '')",
            (task_id, started_at),
        )
        return row.lastrowid

    return await store._immediate_write(work, what="task lock")


async def close_orphaned_runs(store) -> int:
    """Close every run left open (ok IS NULL) as failed: the process restarted.

    Called at the start of the tick loop, so a run whose handler died with the
    old process is recorded "failed" with a plain reason instead of blocking
    the routine for ever. Returns how many runs were closed.
    """
    async def work():
        cursor = await store._db.execute(
            "UPDATE task_runs SET ok = 0, reason = ? WHERE ok IS NULL",
            (RESTART_REASON,),
        )
        return cursor.rowcount

    return await store._immediate_write(work, what="task orphan close")
