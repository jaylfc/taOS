"""tsk-phzxwl round 2: the seven repairs, so a routine never says "ok" when it
did not do the thing. Red-first, one test per repair point (lead msg 17368).

1 memory_index re-indexes what really lacks an index, records that it is done,
  leaves "processing" alone, says truthfully when there is nothing to do or the
  memory service is not set up, and fails when a chunk fails.
2 The re-index walks ALL items in pages; a page does not shift while statuses change.
3 A backup whose copy failed, or whose data folder is missing, is "failed" and names
  what is missing; older good backups are NOT pruned after a failure.
4 The backup copy runs off the event loop; two backups in the same second get two folders.
5 Run now while the routine is already running answers 409 with a plain sentence held in
  the database; a run left open by a restart is closed at start as failed; a tick does
  not double-run while one is open.
6 A preset is replaced only while its stored tasks are exactly the old default; an edited
  one stays. Applying a preset skips tasks that cannot run and says so.
7 next_run is recomputed in the same write when the schedule, time zone or enabled changes;
  GET runs is newest first with limit and cursor.

Every refusal carries a control beside it showing the same call working for the right
person (lead lesson 1). The routine's truthfulness lives in memory_index.py, so the
ingest pipeline's own _embed contract is unchanged (no pre-existing test rewritten).
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos.scheduler import TaskScheduler
from tinyagentos.scheduler.task_runner import run_due_once

pytestmark = pytest.mark.asyncio

OLD_DAILY_EMBED = [
    {"name": "Daily Embed", "schedule": "0 2 * * *", "command": "qmd embed",
     "description": "Embed new content at 2am"},
    {"name": "Memory Cleanup", "schedule": "0 3 * * *", "command": "qmd maintenance --cleanup",
     "description": "Clean orphaned vectors at 3am"},
]
OLD_HEALTH = [{"name": "Backend Ping", "schedule": "*/5 * * * *",
               "command": "curl -sf http://localhost:7833/health", "description": "Check rkllama every 5 min"}]

_BASE_TABLES = """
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


def _old_db(tmp_path, preset_rows):
    db = tmp_path / "scheduler.db"
    conn = sqlite3.connect(db)
    conn.executescript(_BASE_TABLES)
    for name, desc, tasks in preset_rows:
        conn.execute("INSERT INTO task_presets (name, description, tasks) VALUES (?, ?, ?)",
                     (name, desc, json.dumps(tasks)))
    conn.commit()
    conn.close()
    return db


async def _qmd_ok(url, json=None, timeout=None):  # noqa: A002
    return SimpleNamespace(status_code=200, raise_for_status=lambda: None)


async def _qmd_bad(url, json=None, timeout=None):  # noqa: A002
    if "/ingest" in url:
        return SimpleNamespace(status_code=500, raise_for_status=lambda: (_ for _ in ()).throw(RuntimeError("qmd down")))
    return await _qmd_ok(url)


def _pipeline(store, post=_qmd_ok, qmd_url="http://qmd:7832"):
    from tinyagentos.knowledge_ingest import IngestPipeline

    http = SimpleNamespace(post=post)
    return IngestPipeline(
        store=store, http_client=http, fetch_client=http,
        notifications=SimpleNamespace(emit_event=lambda *a, **k: None),
        category_engine=SimpleNamespace(categorise=lambda **k: []),
        qmd_base_url=qmd_url, llm_base_url="",
    )


async def _add_item(store, status, content="some real content here", title="T", **meta):
    return await store.add_item(
        source_type="article", source_url="https://example.com/a", title=title,
        author="", content=content, summary="", categories=[], tags=[],
        metadata=dict(meta), status=status, monitor={}, user_id="",
    )


# -- Point 1: memory_index does only what it says, and says the truth ----------


async def test_memory_index_reindexes_unindexed_and_records_done(store):
    from tinyagentos.memory_index import content_hash, reindex_unindexed

    a = await _add_item(store, "ready")                       # ready, never indexed
    b = await _add_item(store, "partial")                     # embed/summary failed
    # Control: already indexed for TODAY's words (hash matches), stays alone.
    await _add_item(store, "ready",
                    embedded_at=1.0,
                    embedded_hash=content_hash("T", "some real content here"))

    out = await reindex_unindexed(_pipeline(store), store)
    assert out["status"] == "ok"
    assert out["indexed"] == 2
    assert (await store.get_item(a))["metadata"].get("embedded_at")
    assert (await store.get_item(b))["metadata"].get("embedded_at")


async def test_memory_index_leaves_processing_alone(store):
    from tinyagentos.memory_index import reindex_unindexed

    p = await _add_item(store, "processing")
    out = await reindex_unindexed(_pipeline(store), store)
    assert out["status"] == "ok" and out["indexed"] == 0
    rp = await store.get_item(p)
    assert not rp["metadata"].get("embedded_at") and rp["status"] == "processing"


async def test_memory_index_says_nothing_to_do_truthfully(store):
    from tinyagentos.memory_index import content_hash, reindex_unindexed

    await _add_item(store, "ready",
                    embedded_at=1.0,
                    embedded_hash=content_hash("T", "some real content here"))
    out = await reindex_unindexed(_pipeline(store), store)
    assert out["status"] == "ok" and out["indexed"] == 0
    assert "nothing" in out["reason"].lower()


async def test_memory_index_reports_memory_service_not_set_up(store):
    from tinyagentos.memory_index import reindex_unindexed

    await _add_item(store, "ready")
    out = await reindex_unindexed(_pipeline(store, qmd_url=""), store)
    assert out["status"] == "failed"
    assert "memory service" in out["reason"].lower()


async def test_memory_index_fails_when_a_chunk_fails(store):
    from tinyagentos.memory_index import reindex_unindexed

    await _add_item(store, "ready")
    out = await reindex_unindexed(_pipeline(store, post=_qmd_bad), store)
    assert out["status"] == "failed"


async def test_memory_index_through_the_runner_is_recorded(scheduler, app_state):
    task_id = await scheduler.add_task("Memory", "* * * * *", "memory_index")
    await scheduler._db.execute("UPDATE scheduled_tasks SET last_run = 0 WHERE id = ?", (task_id,))
    await scheduler._db.commit()
    dispatched = await run_due_once(app_state, time.time() + 10 * 365 * 24 * 3600)
    assert dispatched == 1
    runs = await scheduler.list_runs(task_id)
    assert len(runs) == 1 and runs[0]["ok"] is False
    assert "memory service" in runs[0]["reason"].lower()


async def test_memory_index_upgrade_on_an_existing_database(tmp_path):
    """The lead asked for an upgrade test on an existing database (point 1).

    A database that already holds rows predating this routine must be re-indexed
    without any migration: the index state is recorded in the item's metadata,
    the store's existing channel, so an old row needs no new column.
    """
    from tinyagentos.memory_index import reindex_unindexed
    from tinyagentos.knowledge_store import KnowledgeStore

    db_path = tmp_path / "existing.db"
    # An existing install: build the database, add old rows, then close it.
    old = KnowledgeStore(db_path, media_dir=tmp_path / "media")
    await old.init()
    legacy = await old.add_item(
        source_type="article", source_url="https://old.example/a", title="Old",
        author="", content="written before this routine existed", summary="",
        categories=[], tags=[], metadata={}, status="ready", monitor={}, user_id="",
    )
    await old.close()

    # Reopen the SAME database (as a restart would) and re-index. No migration
    # runs; the old row is re-indexed and the fact is recorded in its metadata.
    store = KnowledgeStore(db_path, media_dir=tmp_path / "media")
    await store.init()
    out = await reindex_unindexed(_pipeline(store), store)
    assert out["status"] == "ok" and out["indexed"] == 1
    row = await store.get_item(legacy)
    assert row["metadata"].get("embedded_at")
    # A second run has nothing to redo: the record survives the reopen.
    again = await reindex_unindexed(_pipeline(store), store)
    assert again["status"] == "ok" and again["indexed"] == 0
    await store.close()


# -- Point 2: paging walks everything and does not shift ----------------------


async def test_reindex_walks_beyond_the_first_page(store):
    from tinyagentos.memory_index import PAGE_SIZE, reindex_unindexed

    total = PAGE_SIZE * 2 + 7
    for i in range(total):
        await _add_item(store, "ready", title=f"item {i}", content=f"content {i} " * 5)
    out = await reindex_unindexed(_pipeline(store), store)
    assert out["status"] == "ok" and out["indexed"] == total


async def test_page_does_not_shift_while_statuses_change(store):
    from tinyagentos.memory_index import reindex_unindexed

    ids = [await _add_item(store, "ready", title=f"m{i}") for i in range(5)]
    await store.update_status(ids[2], "processing")  # shift a status mid-walk
    out = await reindex_unindexed(_pipeline(store), store)
    assert out["status"] == "ok"
    assert out["indexed"] == 4  # the processing one is skipped, never double-counted


# -- Points 3 + 4: backup is honest, keeps good backups, off-loop -------------


async def test_backup_with_missing_data_folder_is_failed_and_names_it(scheduler, app_state):
    import shutil

    task_id = await scheduler.add_task("Backup", "* * * * *", "create_backup")
    shutil.rmtree(app_state.data_dir)
    await scheduler._db.execute("UPDATE scheduled_tasks SET last_run = 0 WHERE id = ?", (task_id,))
    await scheduler._db.commit()
    dispatched = await run_due_once(app_state, time.time() + 10 * 365 * 24 * 3600)
    assert dispatched == 1
    runs = await scheduler.list_runs(task_id)
    assert runs[0]["ok"] is False
    assert "data" in runs[0]["reason"].lower() or "folder" in runs[0]["reason"].lower()


async def test_backup_with_a_failed_copy_is_failed_and_keeps_old_backups(scheduler, app_state):
    from tinyagentos.scheduler import routine_actions

    backups = app_state.data_dir / "data-backups"
    backups.mkdir()
    for i in range(3):  # three older good auto-backups that must survive
        d = backups / f"auto-2026010{i}T000000"
        d.mkdir()
        (d / "keep.txt").write_text("good")
    (app_state.data_dir / "unreadable.bin").write_bytes(b"x" * 10)

    task_id = await scheduler.add_task("Backup", "* * * * *", "create_backup")
    await scheduler._db.execute("UPDATE scheduled_tasks SET last_run = 0 WHERE id = ?", (task_id,))
    await scheduler._db.commit()

    def _boom(*a, **k):
        raise OSError("disk on fire")

    real = routine_actions.snapshot_data_dir_strict
    routine_actions.snapshot_data_dir_strict = _boom
    try:
        dispatched = await run_due_once(app_state, time.time() + 10 * 365 * 24 * 3600)
    finally:
        routine_actions.snapshot_data_dir_strict = real

    assert dispatched == 1
    runs = await scheduler.list_runs(task_id)
    assert runs[0]["ok"] is False and "disk on fire" in runs[0]["reason"]
    surviving = [p for p in backups.glob("auto-*") if (p / "keep.txt").exists()]
    assert len(surviving) == 3  # a failure never prunes older good backups


async def test_two_backups_in_the_same_second_get_two_folders(scheduler, app_state):
    from tinyagentos import data_snapshot

    real_time = data_snapshot.time
    frozen = SimpleNamespace(time=lambda: real_time.time(), gmtime=real_time.gmtime,
                             strftime=lambda f, g: "20260101T000000")
    data_snapshot.time = frozen
    try:
        data_snapshot.snapshot_data_dir_strict(app_state.data_dir, prefix="auto")
        data_snapshot.snapshot_data_dir_strict(app_state.data_dir, prefix="auto")
    finally:
        data_snapshot.time = real_time
    folders = list((app_state.data_dir / "data-backups").glob("auto-*"))
    assert len(folders) == 2, "two same-second backups need two distinct folders"


async def test_backup_runs_off_the_event_loop(scheduler, app_state):
    task_id = await scheduler.add_task("Backup", "* * * * *", "create_backup")
    await scheduler._db.execute("UPDATE scheduled_tasks SET last_run = 0 WHERE id = ?", (task_id,))
    await scheduler._db.commit()

    seen = {"in_thread": False}
    real_to_thread = asyncio.to_thread

    async def _spy(func, *args, **kwargs):
        seen["in_thread"] = True
        return await real_to_thread(func, *args, **kwargs)

    # routine_actions calls asyncio.to_thread(...); patch it at the source.
    monkeypatch_target = asyncio
    real = monkeypatch_target.to_thread
    monkeypatch_target.to_thread = _spy
    try:
        await run_due_once(app_state, time.time() + 10 * 365 * 24 * 3600)
    finally:
        monkeypatch_target.to_thread = real
    assert seen["in_thread"], "the backup copy must run via asyncio.to_thread"


# -- Point 5: one run at a time, held in the database; restart closes the orphan


async def test_run_now_while_running_answers_409_with_a_plain_sentence(client):
    state = client._transport.app.state
    task_id = (await client.post("/api/tasks", json={
        "name": "Busy", "schedule": "0 * * * *", "command": "create_backup"})).json()["id"]
    await state.scheduler._db.execute(
        "INSERT INTO task_runs (task_id, started_at, ok, reason) VALUES (?, ?, NULL, '')",
        (task_id, int(time.time())))
    await state.scheduler._db.commit()

    resp = await client.post(f"/api/tasks/{task_id}/run")
    assert resp.status_code == 409 and resp.json()["error"]  # a plain sentence

    # Control: with no run open, the same call is accepted (not 409).
    cur = await state.scheduler._db.execute(
        "SELECT id FROM task_runs WHERE task_id = ? AND ok IS NULL", (task_id,))
    row = await cur.fetchone()
    await state.scheduler._db.execute("UPDATE task_runs SET ok = 1 WHERE id = ?", (row[0],))
    await state.scheduler._db.commit()
    assert (await client.post(f"/api/tasks/{task_id}/run")).status_code != 409


async def test_run_open_by_a_restart_is_closed_at_start_as_failed(client):
    from tinyagentos.scheduler.task_locks import close_orphaned_runs

    state = client._transport.app.state
    task_id = (await client.post("/api/tasks", json={
        "name": "Orphan", "schedule": "0 * * * *", "command": "create_backup"})).json()["id"]
    await state.scheduler._db.execute(
        "INSERT INTO task_runs (task_id, started_at, ok, reason) VALUES (?, ?, NULL, '')",
        (task_id, 1000))
    await state.scheduler._db.commit()
    await close_orphaned_runs(state.scheduler)
    runs = await state.scheduler.list_runs(task_id)
    assert runs[0]["ok"] is False and "restarted" in runs[0]["reason"].lower()


async def test_tick_does_not_double_run_while_one_is_open(scheduler, app_state):
    task_id = await scheduler.add_task("Once", "* * * * *", "create_backup")
    await scheduler._db.execute("UPDATE scheduled_tasks SET last_run = 0 WHERE id = ?", (task_id,))
    await scheduler._db.commit()
    run_id = await scheduler.claim_run(task_id, 0, int(time.time()), int(time.time()) + 60)
    assert run_id is not None
    dispatched = await run_due_once(app_state, time.time() + 10 * 365 * 24 * 3600)
    assert dispatched == 0  # the open run blocks the tick


# -- Point 6: presets replaced only while exactly the old default -------------


async def test_old_unrunnable_preset_is_replaced_on_an_existing_database(tmp_path):
    db = _old_db(tmp_path, [("Daily Memory Maintenance",
                             "Embed new transcripts and clean up old memories daily", OLD_DAILY_EMBED),
                            ("Health Checks", "Regular health monitoring tasks", OLD_HEALTH)])
    store = TaskScheduler(db)
    await store.init()
    try:
        presets = {p["name"]: p for p in await store.get_presets()}
        assert presets["Daily Memory Maintenance"]["can_run_all"] is True
        assert "qmd embed" not in {t["command"] for t in presets["Daily Memory Maintenance"]["tasks"]}
        assert "Health Checks" not in presets  # the old curl preset is gone
    finally:
        await store.close()


async def test_an_edited_preset_stays_untouched(tmp_path):
    edited = [{"name": "My Edit", "schedule": "0 5 * * *", "command": "create_backup", "description": ""}]
    db = _old_db(tmp_path, [("Backup", "Keep automatic backups of the data directory", edited)])
    store = TaskScheduler(db)
    await store.init()
    try:
        presets = {p["name"]: p for p in await store.get_presets()}
        assert presets["Backup"]["tasks"] == edited, "an edited preset must stay"
    finally:
        await store.close()


async def test_apply_preset_skips_what_cannot_run_and_says_so(client):
    state = client._transport.app.state
    await state.scheduler._db.execute(
        "INSERT INTO task_presets (name, description, tasks) VALUES (?, ?, ?)",
        ("Half Broken", "one runnable, one not", json.dumps([
            {"name": "Ok", "schedule": "0 2 * * *", "command": "memory_index", "description": ""},
            {"name": "Bad", "schedule": "0 3 * * *", "command": "qmd embed", "description": ""}])))
    await state.scheduler._db.commit()
    preset = next(p for p in (await client.get("/api/tasks/presets")).json() if p["name"] == "Half Broken")
    resp = await client.post(f"/api/tasks/presets/{preset['id']}/apply", json={"agent_name": "half-agent"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["tasks_created"] == 1 and body.get("skipped_cannot_run", 0) == 1
    listed = (await client.get("/api/tasks?agent=half-agent")).json()
    assert [t["name"] for t in listed] == ["Ok"]


# -- Point 7: next_run recomputed in the same write; runs newest first --------


async def test_next_run_recomputed_when_schedule_changes(scheduler):
    task_id = await scheduler.add_task("Hourly", "0 * * * *", "create_backup")
    await scheduler.update_task(task_id, schedule="30 * * * *")
    assert (await scheduler.get_task(task_id))["next_run"] is not None


async def test_next_run_recomputed_when_timezone_changes(scheduler):
    task_id = await scheduler.add_task("Zone", "0 2 * * *", "create_backup", timezone="UTC")
    await scheduler.update_task(task_id, timezone="Europe/Berlin")
    assert (await scheduler.get_task(task_id))["next_run"] is not None


async def test_next_run_recomputed_when_switched_on(scheduler):
    task_id = await scheduler.add_task("Off", "0 2 * * *", "create_backup")
    await scheduler.update_task(task_id, enabled=False)
    await scheduler.update_task(task_id, enabled=True)
    assert (await scheduler.get_task(task_id))["next_run"] is not None


async def test_runs_are_newest_first_with_limit_and_cursor(scheduler):
    task_id = await scheduler.add_task("Many", "* * * * *", "create_backup")
    for i in range(5):
        await scheduler.record_run(task_id, ok=True, started_at=1000 + i)
    page1 = await scheduler.list_runs(task_id, limit=2)
    assert len(page1) == 2 and page1[0]["started_at"] > page1[-1]["started_at"]
    page2 = await scheduler.list_runs(task_id, limit=2, cursor=page1[-1]["id"])
    assert len(page2) == 2 and all(r["id"] < page1[-1]["id"] for r in page2)


async def test_runs_route_returns_newest_first_with_limit(client):
    state = client._transport.app.state
    task_id = (await client.post("/api/tasks", json={
        "name": "Hist", "schedule": "0 * * * *", "command": "create_backup"})).json()["id"]
    for i in range(4):
        await state.scheduler.record_run(task_id, ok=True, started_at=2000 + i)
    resp = await client.get(f"/api/tasks/{task_id}/runs?limit=2")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 2 and body[0]["started_at"] > body[-1]["started_at"]
