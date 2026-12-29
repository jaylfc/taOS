"""One-time upgrade steps for databases from before the stored-next-run tick.

tsk-phzxwl round 3, point 3: the tick now trusts the stored next_run, but a
row from an older version may hold a next_run the old code computed (counted
from last_run, never recomputed on change, no time zone). A stale value would
make the routine fire at the wrong time, so every row's next_run is recomputed
ONCE, at the open that adds the timezone column (the marker that identifies a
pre-upgrade database). Later opens never run it again.

Point 2 lives here too: a row whose schedule croniter refuses gets next_run
NULL instead of a crash, so the tick skips it and the row can still be changed.
"""
from __future__ import annotations

import logging
import time

logger = logging.getLogger(__name__)


def next_run_or_none(next_after, task: dict | None, base: float) -> int | None:
    """The next due epoch, or None when the schedule is broken (point 2).

    A broken schedule must never raise through a change or an upgrade: the
    stored next_run becomes NULL, the tick skips the row, and the person can
    still fix or switch the routine off. A task that vanished also yields None.
    """
    if not task or not task.get("schedule"):
        return None
    try:
        return next_after(task, base)
    except ValueError:
        return None


async def recompute_next_runs(db, next_after) -> int:
    """Recompute the stored next_run of every row, once (point 3).

    *next_after* is the store's own timezone-aware computation. Returns how
    many rows were updated. Broken schedules get NULL (point 2). The caller
    owns the transaction and commits.
    """
    now = time.time()
    count = 0
    async with db.execute(
        "SELECT id, schedule, timezone FROM scheduled_tasks"
    ) as cursor:
        rows = await cursor.fetchall()
    for r in rows:
        task = {"schedule": r[1], "timezone": r[2] or ""}
        nxt = next_run_or_none(next_after, task, now)
        await db.execute(
            "UPDATE scheduled_tasks SET next_run = ? WHERE id = ?", (nxt, r[0])
        )
        count += 1
    if count:
        logger.info("scheduler upgrade: recomputed next_run for %d row(s)", count)
    return count


async def upgrade_schema(store, next_after) -> None:
    """Bring the scheduled_tasks table up, guarded by the column marker.

    The timezone column is absent only in a database from before the upgrade,
    so the one-time next_run recompute rides on that marker and never runs
    again. Column and recompute are ONE transaction: an interrupted upgrade
    leaves no marker and is done at the next start. last_started_at follows
    the same guarded pattern.
    """
    async def work():
        db = store._db
        cols = {row[1] for row in await (await db.execute(
            "PRAGMA table_info(scheduled_tasks)")).fetchall()}
        if "timezone" not in cols:
            await db.execute(
                "ALTER TABLE scheduled_tasks ADD COLUMN timezone TEXT NOT NULL DEFAULT ''")
            # One-time upgrade (tsk-phzxwl round 3, point 3): rows from before
            # the stored-next-run tick hold a next_run the old code computed
            # from last_run. Recompute it once, here, so the tick that trusts
            # next_run starts from truth. Later opens never run it again.
            await recompute_next_runs(db, next_after)
        if "last_started_at" not in cols:
            await db.execute(
                "ALTER TABLE scheduled_tasks ADD COLUMN last_started_at INTEGER")

    await store._immediate_write(work, what="scheduler upgrade")
