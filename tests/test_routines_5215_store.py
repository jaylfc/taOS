"""Review points of the routines store: locked create, claims from an outdated
row, and an upgrade that an interruption cannot leave half done."""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos.scheduler import TaskScheduler
from tinyagentos.scheduler.task_runner import run_due_once

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def scheduler(tmp_path):
    s = TaskScheduler(tmp_path / "scheduler.db")
    await s.init()
    yield s
    await s.close()


async def test_create_is_not_lost_in_another_writes_rollback(scheduler):
    other = await scheduler.add_task("Other", "0 2 * * *", "create_backup")
    inside, release = asyncio.Event(), asyncio.Event()
    real_get = scheduler.get_task

    async def failing_get(task_id):
        inside.set()
        await release.wait()
        raise RuntimeError("the update fails before its commit")

    scheduler.get_task = failing_get
    update = asyncio.create_task(scheduler.update_task(other, schedule="0 3 * * *"))
    await asyncio.wait_for(inside.wait(), 5)
    real_commit = scheduler._db.commit
    commit_now = asyncio.Event()

    async def late_commit():  # the create's own commit comes after the rollback
        await commit_now.wait()
        await real_commit()

    scheduler._db.commit = late_commit
    create = asyncio.create_task(scheduler.add_task("New", "0 2 * * *", "create_backup"))
    await asyncio.wait({create}, timeout=0.3)
    release.set()
    with pytest.raises(RuntimeError):
        await asyncio.wait_for(update, 5)
    commit_now.set()
    new_id = await asyncio.wait_for(create, 5)
    scheduler.get_task = real_get
    assert await scheduler.get_task(new_id) is not None, "the created routine is gone"


@pytest.mark.parametrize("changes", [
    {"schedule": "0 0 1 1 *"},
    {"schedule": "*/1 * * * *"},  # same next instant, another schedule
    {"command": "memory_index"},
])
async def test_tick_does_not_claim_from_an_outdated_row(scheduler, tmp_path, changes):
    task_id = await scheduler.add_task("Edited", "* * * * *", "create_backup")
    real_list = scheduler.list_enabled
    later = time.time() + 120
    stored = {}

    async def list_then_edit():
        rows = await real_list()
        await scheduler.update_task(task_id, **changes)
        if changes.get("schedule") == "*/1 * * * *":
            await scheduler._db.execute(
                "UPDATE scheduled_tasks SET next_run = ?", (rows[0]["next_run"],))
            await scheduler._db.commit()
        stored["next_run"] = (await scheduler.get_task(task_id))["next_run"]
        return rows

    scheduler.list_enabled = list_then_edit
    state = SimpleNamespace(scheduler=scheduler, data_dir=tmp_path / "data")
    dispatched = await run_due_once(state, later)
    task = await scheduler.get_task(task_id)
    assert (dispatched, task["next_run"]) == (0, stored["next_run"]), "a stale claim won"


async def test_an_interrupted_upgrade_is_finished_at_the_next_start(tmp_path):
    path = tmp_path / "scheduler.db"
    s = TaskScheduler(path)
    await s.init()
    task_id = await s.add_task("Old", "0 2 * * *", "create_backup")
    await s._db.execute("ALTER TABLE scheduled_tasks DROP COLUMN timezone")
    await s._db.execute("UPDATE scheduled_tasks SET next_run = 7")
    await s._db.commit()
    await s.close()

    class Interrupted(TaskScheduler):
        def next_after(self, task, base):
            raise KeyboardInterruptLike("stopped during the upgrade")

    class KeyboardInterruptLike(Exception):
        pass

    broken = Interrupted(path)
    with pytest.raises(KeyboardInterruptLike):
        await broken.init()
    await broken.close()

    again = TaskScheduler(path)
    await again.init()
    try:
        assert (await again.get_task(task_id))["next_run"] > time.time(), "stale next_run kept"
    finally:
        await again.close()
