"""Review points of routine runs: no run stays open when the caller is
cancelled around the lock or the final write; backup age is creation order."""
from __future__ import annotations

import asyncio
import itertools
import time
import uuid
from datetime import datetime
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos import data_snapshot
from tinyagentos.scheduler import TaskScheduler, routine_actions
from tinyagentos.scheduler.task_runner import run_due_once, run_task_now

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def scheduler(tmp_path):
    s = TaskScheduler(tmp_path / "scheduler.db")
    await s.init()
    yield s
    await s.close()


@pytest.fixture
def state(scheduler, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "a.txt").write_text("a")
    return SimpleNamespace(scheduler=scheduler, data_dir=data)


async def _start(scheduler, state, how, task_id):
    if how == "now":
        return run_task_now(state, task_id)
    return run_due_once(state, time.time() + 120)


@pytest.mark.parametrize("how", ["now", "tick"])
async def test_cancel_while_the_lock_commits_leaves_no_open_run(scheduler, state, how):
    task_id = await scheduler.add_task("R", "* * * * *", "create_backup")
    real_commit = scheduler._db.commit
    inside, release = asyncio.Event(), asyncio.Event()

    async def held_commit():
        await real_commit()
        if not inside.is_set():
            inside.set()
            await release.wait()

    scheduler._db.commit = held_commit
    run = asyncio.create_task(await _start(scheduler, state, how, task_id))
    await asyncio.wait_for(inside.wait(), 5)
    run.cancel()
    await asyncio.sleep(0.05)
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(run, 5)
    runs = await scheduler.list_runs(task_id)
    assert [r["ok"] for r in runs] == [False], f"run left open: {runs}"


@pytest.mark.parametrize("how", ["now", "tick"])
@pytest.mark.parametrize("fails", [False, True])
async def test_cancel_during_the_final_write_keeps_the_outcome(
    scheduler, state, monkeypatch, how, fails
):
    task_id = await scheduler.add_task("R", "* * * * *", "create_backup")
    done = asyncio.Event()

    async def handler(app_state):
        await scheduler._tx_lock.acquire()  # the final write now has to wait
        done.set()
        if fails:
            raise RuntimeError("boom")
        return "did it"

    monkeypatch.setitem(
        routine_actions.ACTIONS, "create_backup",
        routine_actions.RoutineAction("create_backup", "n", "d", handler))
    run = asyncio.create_task(await _start(scheduler, state, how, task_id))
    await asyncio.wait_for(done.wait(), 5)
    await asyncio.sleep(0.05)
    run.cancel()
    await asyncio.sleep(0.05)
    scheduler._tx_lock.release()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(run, 5)
    runs = await scheduler.list_runs(task_id)
    expected = (False, "RuntimeError: boom") if fails else (True, "did it")
    assert [(r["ok"], r["reason"]) for r in runs] == [expected], f"run left open: {runs}"


async def test_prune_goes_by_creation_order_within_one_second(state, monkeypatch):
    counter = itertools.count(0xF0000000, -1)
    monkeypatch.setattr(data_snapshot.uuid, "uuid4",
                        lambda: uuid.UUID(int=next(counter) << 96))
    micro = itertools.count(1)

    class OneSecond(datetime):  # increasing instants inside one second
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 29, 12, 0, 0, next(micro), tzinfo=tz)

    monkeypatch.setattr(data_snapshot, "datetime", OneSecond)
    made = [(await routine_actions._run_backup(state)).split("backed up to ")[1]
            for _ in range(8)]
    kept = {str(p) for p in (state.data_dir / "data-backups").glob("auto-*")}
    assert kept == set(made[1:]), "the oldest must go, the newest must stay"


async def test_prune_never_deletes_the_backup_just_made(state):
    backups = state.data_dir / "data-backups"
    for i in range(7):
        (backups / f"auto-2999010{i + 1}T000000").mkdir(parents=True)
    said = await routine_actions._run_backup(state)
    made = said.split("backed up to ")[1]
    assert __import__("os").path.isdir(made), "the backup just made was pruned"
    assert len(list(backups.glob("auto-*"))) == 7
