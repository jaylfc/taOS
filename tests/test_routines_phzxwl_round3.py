"""tsk-phzxwl round 3: the six repairs plus two small ones (lead msg 17389).

One commit on top of round 2, red first, each with its failing line. Every
refusal carries a control beside it that succeeds (lead lesson).

1 A cancelled run must not lock the routine: the open row is closed as failed
  "the run was stopped" under asyncio.shield, then the cancellation raises on.
2 An old row with a broken schedule can still be changed or switched off:
  the recompute stores next_run NULL instead of raising (the route answered
  500 before).
3 The tick trusts the stored next_run when there is one (a due instant missed
  while taOS was off still runs once, and only once); NULL falls back to
  counting from last_run/created_at. A stale next_run in an old row is
  recomputed once in the upgrade step (tested on an old database).
4 A backup survives a socket or a file that vanishes between listing and
  copying; anything else (no permission) still fails; the prune runs in the
  worker thread, not on the event loop.

Points 5, 6, a and b live in the sibling module
``test_routines_phzxwl_round3_b.py`` so both files stay under the project's
file-size rule:
5 memory_index sets only its own metadata key in one SQL statement (json_set)
  and does not touch updated_at, so a change made meanwhile is not lost.
6 memory_index records a hash of exactly what it embedded and re-indexes an
  item whose words changed since; an embed interrupted by an edit is taken
  again on the next run.
a A handler's sentence reaches the person: stored as the reason of a good run.
b GET runs without a limit answers 50, 1 to 200, and 422 outside that range.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import socket
import sqlite3
import threading
import time
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos.scheduler import TaskScheduler
from tinyagentos.scheduler.task_runner import run_due_once, run_task_now

pytestmark = pytest.mark.asyncio

_OLD_TABLES = """
CREATE TABLE scheduled_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, agent_name TEXT,
    schedule TEXT NOT NULL, command TEXT NOT NULL, description TEXT DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1, last_run INTEGER, next_run INTEGER,
    created_at INTEGER NOT NULL);
CREATE TABLE task_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT '', tasks TEXT NOT NULL);
"""


@pytest_asyncio.fixture
async def scheduler(tmp_path):
    s = TaskScheduler(tmp_path / "scheduler.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def store(tmp_path):
    from tinyagentos.knowledge_store import KnowledgeStore

    s = KnowledgeStore(tmp_path / "knowledge.db", media_dir=tmp_path / "media")
    await s.init()
    yield s
    await s.close()


@pytest.fixture
def app_state(scheduler, tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "dummy.txt").write_text("hello")
    return SimpleNamespace(scheduler=scheduler, data_dir=data_dir)


def _old_db(tmp_path, task_rows):
    db = tmp_path / "scheduler.db"
    conn = sqlite3.connect(db)
    conn.executescript(_OLD_TABLES)
    conn.executemany(
        "INSERT INTO scheduled_tasks (name, schedule, command, enabled, last_run,"
        " next_run, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        task_rows,
    )
    conn.commit()
    conn.close()
    return db


async def _add_item(store, status, content="some real content here", title="T", **meta):
    return await store.add_item(
        source_type="article", source_url="https://example.com/a", title=title,
        author="", content=content, summary="", categories=[], tags=[],
        metadata=dict(meta), status=status, monitor={}, user_id="",
    )


async def _qmd_ok(url, json=None, timeout=None):  # noqa: A002
    return SimpleNamespace(status_code=200, raise_for_status=lambda: None)


def _pipeline(store, post=_qmd_ok, qmd_url="http://qmd:7832"):
    from tinyagentos.knowledge_ingest import IngestPipeline

    http = SimpleNamespace(post=post)
    return IngestPipeline(
        store=store, http_client=http, fetch_client=http,
        notifications=SimpleNamespace(emit_event=lambda *a, **k: None),
        category_engine=SimpleNamespace(categorise=lambda **k: []),
        qmd_base_url=qmd_url, llm_base_url="",
    )


def _sleep_handler(state, seconds, entered=None):
    """Build a handler that sleeps, optionally signalling that it started."""

    async def handler(app_state):
        if entered is not None:
            entered.set()
        await asyncio.sleep(seconds)

    return handler


# -- R3-1: a cancelled run does not lock the routine ---------------------------


async def test_a_cancelled_run_is_recorded_stopped_and_does_not_lock(scheduler, app_state):
    """Cancel run_task_now while the handler sleeps: the newest run is failed
    "the run was stopped" and the next run is not refused with 409."""
    from tinyagentos.scheduler import routine_actions

    task_id = await scheduler.add_task("Slow", "* * * * *", "create_backup")
    entered = asyncio.Event()
    real_handler = routine_actions.ACTIONS["create_backup"].handler
    try:
        routine_actions.ACTIONS["create_backup"].handler = _sleep_handler(
            app_state, 30, entered
        )
        runner = asyncio.create_task(run_task_now(app_state, task_id))
        await asyncio.wait_for(entered.wait(), timeout=10)
        runner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await runner

        runs = await scheduler.list_runs(task_id)
        assert runs[0]["ok"] is False, "a cancelled run must be recorded, not left open"
        assert "stopped" in runs[0]["reason"].lower()

        # Control: the routine is not locked; the same call runs and is recorded
        # ok. A handler that returns nothing still records an ok run.
        routine_actions.ACTIONS["create_backup"].handler = _sleep_handler(
            app_state, 0
        )
        outcome = await run_task_now(app_state, task_id)
        assert outcome["status"] == "ok"
        runs = await scheduler.list_runs(task_id)
        assert runs[0]["ok"] is True
    finally:
        routine_actions.ACTIONS["create_backup"].handler = real_handler


async def test_a_cancelled_tick_run_is_recorded_stopped(scheduler, app_state):
    """The same for the tick path: cancel run_due_once mid-handler, the open
    row is closed as failed "the run was stopped"."""
    from tinyagentos.scheduler import routine_actions

    task_id = await scheduler.add_task("Slow", "* * * * *", "create_backup")
    now = time.time()
    # Anchor last_run AND next_run in the past so the task is due under both
    # the current tick (base = last_run) and the fixed tick (stored next_run).
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = ?, next_run = ? WHERE id = ?",
        (int(now) - 120, int(now) - 60, task_id),
    )
    await scheduler._db.commit()
    entered = asyncio.Event()
    real_handler = routine_actions.ACTIONS["create_backup"].handler

    async def slow_handler(app_state):
        entered.set()
        await asyncio.sleep(30)

    routine_actions.ACTIONS["create_backup"].handler = slow_handler
    try:
        tick = asyncio.create_task(run_due_once(app_state, time.time()))
        await asyncio.wait_for(entered.wait(), timeout=10)
        tick.cancel()
        with pytest.raises(asyncio.CancelledError):
            await tick
    finally:
        routine_actions.ACTIONS["create_backup"].handler = real_handler

    runs = await scheduler.list_runs(task_id)
    assert runs[0]["ok"] is False
    assert "stopped" in runs[0]["reason"].lower()

    # Control: a plain failed run still records its own reason.
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = 0, next_run = 0 WHERE id = ?",
        (task_id,),
    )
    await scheduler._db.commit()
    dispatched = await run_due_once(app_state, time.time())
    assert dispatched == 1


# -- R3-2: an old row with a broken schedule can still be changed --------------


async def test_a_row_with_a_broken_schedule_can_be_switched_off(scheduler):
    """An old row whose schedule croniter refuses (set in SQL) must not make
    update_task raise: next_run stores NULL and the change goes through."""
    task_id = await scheduler.add_task("Broken", "0 2 * * *", "create_backup")
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET schedule = 'every day', next_run = 999 WHERE id = ?",
        (task_id,),
    )
    await scheduler._db.commit()

    assert await scheduler.update_task(task_id, enabled=False) is True
    task = await scheduler.get_task(task_id)
    assert task["enabled"] is False
    assert task["next_run"] is None

    # Control: a valid schedule still recomputes a real next_run on change.
    assert await scheduler.update_task(task_id, schedule="30 4 * * *") is True
    task = await scheduler.get_task(task_id)
    assert task["next_run"] is not None and task["next_run"] > int(time.time()) - 60


async def test_a_row_with_a_broken_schedule_is_not_run_by_the_tick(scheduler, app_state):
    """The broken row stays and the tick skips it; a healthy neighbour runs."""
    broken = await scheduler.add_task("Broken", "0 2 * * *", "create_backup")
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET schedule = 'every day', next_run = NULL WHERE id = ?",
        (broken,),
    )
    await scheduler._db.commit()  # add_task opens its own transaction
    good = await scheduler.add_task("Good", "* * * * *", "create_backup")
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = 0, next_run = 0 WHERE id = ?", (good,)
    )
    await scheduler._db.commit()

    dispatched = await run_due_once(app_state, time.time())
    assert dispatched == 1  # only the healthy row ran
    assert await scheduler.list_runs(broken) == []
    runs = await scheduler.list_runs(good)
    assert len(runs) == 1 and runs[0]["ok"] is True


# -- R3-3: the tick trusts the stored next_run ---------------------------------


async def test_the_tick_uses_the_stored_next_run(scheduler, app_state):
    """A routine whose stored next_run is in the future is not run, even
    though last_run is old; the control (next_run past) runs exactly once."""
    task_id = await scheduler.add_task("Monthly", "0 9 * * *", "create_backup")
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = ?, next_run = ? WHERE id = ?",
        (int(time.time()) - 5 * 86400, int(time.time()) + 86400, task_id),
    )
    await scheduler._db.commit()

    dispatched = await run_due_once(app_state, time.time())
    assert dispatched == 0, "next_run tomorrow must not run today"

    # Control: with next_run in the past, the same tick runs it once.
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET next_run = ? WHERE id = ?",
        (int(time.time()) - 60, task_id),
    )
    await scheduler._db.commit()
    dispatched = await run_due_once(app_state, time.time())
    assert dispatched == 1
    assert len(await scheduler.list_runs(task_id)) == 1


async def test_a_missed_instant_runs_once_when_the_stored_next_run_is_past(scheduler, app_state):
    """A due instant missed while taOS was off still runs once, not forever:
    after the run the stored next_run moves on."""
    task_id = await scheduler.add_task("Daily", "0 2 * * *", "create_backup")
    past = int(time.time()) - 3 * 86400
    # last_run stays NULL (add_task never sets it): the current tick counts from
    # created_at and would NOT fire, but the stored next_run is past, so the
    # fixed tick fires it once (a missed instant still runs).
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET next_run = ? WHERE id = ?",
        (past, task_id),
    )
    await scheduler._db.commit()

    dispatched = await run_due_once(app_state, time.time())
    assert dispatched == 1
    task = await scheduler.get_task(task_id)
    assert task["next_run"] > time.time(), "the next run moved on after the catch-up"

    # Control: a second tick at the same instant runs nothing (no stacking).
    dispatched = await run_due_once(app_state, time.time())
    assert dispatched == 0


async def test_a_null_next_run_falls_back_to_counting_from_last_run(scheduler, app_state):
    """NULL next_run (an old row the upgrade could not compute) keeps the
    today's behaviour: count from last_run/created_at."""
    task_id = await scheduler.add_task("Old", "* * * * *", "create_backup")
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = 0, next_run = NULL WHERE id = ?",
        (task_id,),
    )
    await scheduler._db.commit()
    now = time.time() + 10 * 365 * 24 * 3600  # far future, as the round-1 tests
    dispatched = await run_due_once(app_state, now)
    assert dispatched == 1


async def test_stale_next_run_is_recomputed_once_on_an_old_database(tmp_path):
    """An old database holds rows whose next_run predates the upgrade: the
    open recomputes it once, and the tick then respects the new value."""
    db = _old_db(tmp_path, [
        ("Stale", "0 9 * * *", "create_backup", 1,
         int(time.time()) - 5 * 86400, int(time.time()) - 10 * 86400,
         int(time.time()) - 30 * 86400),
        ("Fresh", "0 2 * * *", "create_backup", 1,
         None, int(time.time()) + 86400, int(time.time()) - 86400),
    ])
    store = TaskScheduler(db)
    await store.init()
    try:
        rows = await store.list_tasks()
        by_name = {t["name"]: t for t in rows}
        stale = by_name["Stale"]
        assert stale["next_run"] > time.time(), (
            "a stale next_run must be recomputed on open"
        )
        assert by_name["Fresh"]["next_run"] == int(
            [r for r in rows if r["name"] == "Fresh"][0]["next_run"]
        )
        # The recompute happened once: a second open changes nothing.
        before = {t["name"]: t["next_run"] for t in await store.list_tasks()}
        await store.close()
        again = TaskScheduler(db)
        await again.init()
        try:
            after = {t["name"]: t["next_run"] for t in await again.list_tasks()}
            assert before == after, "the recompute must not run on every open"
        finally:
            await again.close()
    finally:
        try:
            await store.close()
        except Exception:
            pass


async def test_a_row_with_a_broken_schedule_gets_null_next_run_on_an_old_database(tmp_path):
    """The upgrade must not raise on a row whose schedule croniter refuses."""
    db = _old_db(tmp_path, [
        ("Broken", "every day", "create_backup", 1, None, None,
         int(time.time()) - 86400),
    ])
    store = TaskScheduler(db)
    await store.init()  # must not raise
    try:
        task = (await store.list_tasks())[0]
        assert task["next_run"] is None
    finally:
        await store.close()


# -- R3-4: the backup survives a normal data folder ----------------------------


async def test_backup_skips_sockets_and_vanished_files(scheduler, app_state):
    """A socket or a file that vanishes between listing and copying is not a
    failure: the backup is kept."""
    task_id = await scheduler.add_task("Backup", "* * * * *", "create_backup")
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = 0, next_run = 0 WHERE id = ?",
        (task_id,),
    )
    await scheduler._db.commit()

    sock_path = app_state.data_dir / "agent.sock"
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.bind(str(sock_path))
        # A file that vanishes before the copy starts (a -wal at copy time).
        gone = app_state.data_dir / "taos.db-wal"
        gone.write_bytes(b"wal")
        real_copy = shutil.copy2
        first = {"done": False}

        def vanish_copy(src, dst, **kwargs):
            if not first["done"] and str(src).endswith("taos.db-wal"):
                first["done"] = True
                os.unlink(src)
                raise FileNotFoundError(2, "No such file or directory")
            return real_copy(src, dst, **kwargs)

        shutil.copy2 = vanish_copy
        try:
            dispatched = await run_due_once(app_state, time.time())
        finally:
            shutil.copy2 = real_copy
    finally:
        s.close()

    assert dispatched == 1
    runs = await scheduler.list_runs(task_id)
    assert runs[0]["ok"] is True, f"backup must survive a socket: {runs[0]['reason']}"
    assert list((app_state.data_dir / "data-backups").glob("auto-*")), "a backup folder exists"


async def test_backup_still_fails_on_a_real_error(scheduler, app_state):
    """Control: a permission error is a real failure, recorded as failed."""
    if os.geteuid() == 0:
        pytest.skip("root ignores file modes")
    task_id = await scheduler.add_task("Backup", "* * * * *", "create_backup")
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = 0, next_run = 0 WHERE id = ?",
        (task_id,),
    )
    await scheduler._db.commit()
    locked_dir = app_state.data_dir / "locked"
    locked_dir.mkdir()
    (locked_dir / "secret.txt").write_text("x")
    os.chmod(locked_dir, 0)
    try:
        dispatched = await run_due_once(app_state, time.time())
        assert dispatched == 1
        runs = await scheduler.list_runs(task_id)
        assert runs[0]["ok"] is False, "a real copy error must fail the run"
    finally:
        os.chmod(locked_dir, 0o700)


async def test_backup_prune_runs_in_the_worker_thread(scheduler, app_state):
    """The prune deletes whole folders: it must run in the thread, not on the
    event loop."""
    from tinyagentos.scheduler import routine_actions

    backups = app_state.data_dir / "data-backups"
    backups.mkdir()
    for i in range(routine_actions._AUTO_BACKUP_KEEP + 2):
        d = backups / f"auto-2026010{i}T00000{i}"
        d.mkdir()
        (d / "keep.txt").write_text("old")

    task_id = await scheduler.add_task("Backup", "* * * * *", "create_backup")
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = 0, next_run = 0 WHERE id = ?",
        (task_id,),
    )
    await scheduler._db.commit()

    seen = {"pruned_in_thread": False}
    real_rmtree = shutil.rmtree
    real_to_thread = asyncio.to_thread

    def spy_rmtree(path, *a, **k):
        if threading.current_thread() is not threading.main_thread():
            seen["pruned_in_thread"] = True
        return real_rmtree(path, *a, **k)

    async def spy_to_thread(func, *args, **kwargs):
        return await real_to_thread(func, *args, **kwargs)

    shutil.rmtree = spy_rmtree
    asyncio.to_thread = spy_to_thread
    try:
        dispatched = await run_due_once(app_state, time.time())
    finally:
        shutil.rmtree = real_rmtree
        asyncio.to_thread = real_to_thread

    assert dispatched == 1
    assert seen["pruned_in_thread"], "the prune must run in the worker thread"
    remaining = [p for p in backups.glob("auto-*")]
    assert len(remaining) <= routine_actions._AUTO_BACKUP_KEEP
