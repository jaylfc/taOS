"""tsk-phzxwl: routines run what they promise, say how the last run went,
refuse what cannot work. Red-first tests through the routes and run_due_once.

Contract under test (card BUILD points 1-6):
1. GET /api/tasks/actions lists the actions a routine can do (id, name, what
   it does); a stored command is never run in a shell.
2. A command nobody can run is refused at create and change with a plain
   reason; existing rows stay, are shown "cannot run", never marked as run.
3. Each run keeps a result (when, how long, ok or failed, reason):
   GET /api/tasks/{id}/runs, last_result on the task, POST /api/tasks/{id}/run
   runs it now once, also when it is off.
4. Schedule checked at create and change; time zone per routine, next run
   right across both changes of the clock.
5. PUT changes agent_name, answers 404 for an unknown id.
6. A preset applied twice for one agent changes nothing the second time and
   says so; the presets offer only what can run.
"""
from __future__ import annotations

import json
import sqlite3
import time
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos.scheduler import TaskScheduler
from tinyagentos.scheduler.task_runner import run_due_once

pytestmark = pytest.mark.asyncio


# 1. The action list (GET /api/tasks/actions)


async def test_actions_are_listed_with_a_plain_name(client):
    resp = await client.get("/api/tasks/actions")
    assert resp.status_code == 200
    actions = resp.json()
    assert isinstance(actions, list) and actions
    ids = {a["id"] for a in actions}
    assert "create_backup" in ids
    assert "memory_index" in ids
    for a in actions:
        assert a["name"] and a["description"]


# 2. Unknown commands: refused at create and change, kept, shown, never run


async def test_create_refuses_a_command_nobody_can_run_with_a_plain_reason(client):
    resp = await client.post("/api/tasks", json={
        "name": "Evil", "schedule": "0 * * * *", "command": "curl http://evil",
    })
    assert resp.status_code == 400
    body = resp.json()
    assert body.get("error")
    assert "cannot run" in body["error"].lower()
    # Control (lead lesson 1): the same call with a command that CAN run works.
    ok = await client.post("/api/tasks", json={
        "name": "Good", "schedule": "0 * * * *", "command": "create_backup",
    })
    assert ok.status_code == 200
    assert ok.json()["status"] == "created"


async def test_update_refuses_a_command_nobody_can_run_with_a_plain_reason(client):
    created = await client.post("/api/tasks", json={
        "name": "Swap", "schedule": "0 * * * *", "command": "create_backup",
    })
    task_id = created.json()["id"]
    resp = await client.put(f"/api/tasks/{task_id}", json={"command": "rm -rf /"})
    assert resp.status_code == 400
    assert "cannot run" in resp.json()["error"].lower()
    # Control: the same PUT with a runnable command works.
    ok = await client.put(f"/api/tasks/{task_id}", json={"command": "memory_index"})
    assert ok.status_code == 200


async def test_existing_unknown_command_row_stays_shown_and_is_never_run(client):
    # Simulate a row that exists in today's database with a command nobody
    # can run (the old presets created exactly these).
    scheduler = client._transport.app.state.scheduler  # type: ignore[attr-defined]
    task_id = await scheduler.add_task("Legacy", "0 * * * *", "qmd embed")
    listed = (await client.get("/api/tasks")).json()
    row = next(t for t in listed if t["id"] == task_id)
    assert row.get("cannot_run") is True
    assert row.get("last_run") is None
    # The runner must not mark it as run either.
    app = client._transport.app  # type: ignore[attr-defined]
    state = SimpleNamespace(scheduler=scheduler, data_dir=app.state.data_dir)
    now = time.time() + 10 * 365 * 24 * 3600
    dispatched = await run_due_once(state, now)
    assert dispatched == 0
    task = await scheduler.get_task(task_id)
    assert task["last_run"] is None
    assert task.get("cannot_run") is True


# 3. Run results: history, last_result, run now


async def test_run_now_runs_once_even_when_off_and_records_the_result(client):
    created = await client.post("/api/tasks", json={
        "name": "Manual", "schedule": "0 0 1 1 *", "command": "create_backup",
        "agent_name": None,
    })
    task_id = created.json()["id"]
    await client.put(f"/api/tasks/{task_id}", json={"enabled": False})
    resp = await client.post(f"/api/tasks/{task_id}/run")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["ok"] is True
    assert body["duration_ms"] >= 0
    runs = (await client.get(f"/api/tasks/{task_id}/runs")).json()
    assert len(runs) == 1
    assert runs[0]["ok"] is True
    assert runs[0]["started_at"] > 0
    task = (await client.get(f"/api/tasks/{task_id}")).json()
    assert task["last_result"]["ok"] is True
    # A failed action records a failed run, not a silent success.
    fail_resp = await client.post("/api/tasks/99999/run")
    assert fail_resp.status_code == 404


async def test_run_now_on_a_cannot_run_command_is_refused(client):
    scheduler = client._transport.app.state.scheduler  # type: ignore[attr-defined]
    task_id = await scheduler.add_task("Legacy", "0 * * * *", "qmd embed")
    resp = await client.post(f"/api/tasks/{task_id}/run")
    assert resp.status_code == 400
    assert "cannot run" in resp.json()["error"].lower()
    task = await scheduler.get_task(task_id)
    assert task["last_run"] is None


# 4. Schedule checked; time zone per routine; both clock changes


async def test_create_checks_the_schedule_with_a_plain_reason(client):
    resp = await client.post("/api/tasks", json={
        "name": "Bad cron", "schedule": "not a cron", "command": "create_backup",
    })
    assert resp.status_code == 400
    assert "schedule" in resp.json()["error"].lower()
    # Control: a valid schedule is accepted.
    ok = await client.post("/api/tasks", json={
        "name": "Good cron", "schedule": "0 * * * *", "command": "create_backup",
    })
    assert ok.status_code == 200


async def test_update_checks_the_schedule_with_a_plain_reason(client):
    created = await client.post("/api/tasks", json={
        "name": "Resched", "schedule": "0 * * * *", "command": "create_backup",
    })
    task_id = created.json()["id"]
    resp = await client.put(f"/api/tasks/{task_id}", json={"schedule": "every day"})
    assert resp.status_code == 400
    assert "schedule" in resp.json()["error"].lower()
    ok = await client.put(f"/api/tasks/{task_id}", json={"schedule": "30 2 * * *"})
    assert ok.status_code == 200


async def test_unknown_tzid_is_refused(client):
    resp = await client.post("/api/tasks", json={
        "name": "Nowhere", "schedule": "0 2 * * *", "command": "create_backup",
        "timezone": "Mars/Olympus",
    })
    assert resp.status_code == 400
    assert "timezone" in resp.json()["error"].lower() or "tzid" in resp.json()["error"].lower()
    # Control (lead lesson 1): the same call with a known zone works.
    ok = await client.post("/api/tasks", json={
        "name": "Berlin", "schedule": "0 2 * * *", "command": "create_backup",
        "timezone": "Europe/Berlin",
    })
    assert ok.status_code == 200


async def test_due_instant_follows_the_routines_time_zone(scheduler):
    """A routine with a time zone fires at its wall-clock time, not UTC.

    02:00 Europe/Berlin on 2026-03-28 is 01:00 UTC. With the routine's zone
    stored, the due instant is the 01:00 UTC epoch, whatever the host zone.
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo

    berlin = ZoneInfo("Europe/Berlin")
    wall = datetime(2026, 3, 28, 2, 0, tzinfo=berlin)
    due_epoch = int(wall.timestamp())
    task_id = await scheduler.add_task(
        "Berlin 2am", "0 2 * * *", "create_backup", timezone="Europe/Berlin",
    )
    # Anchor the task one day before the due instant so the next due is it.
    await scheduler._db.execute(
        "UPDATE scheduled_tasks SET last_run = ? WHERE id = ?",
        (due_epoch - 86400, task_id),
    )
    await scheduler._db.commit()
    # One hour before the due instant: not due yet.
    assert await scheduler.is_due(task_id, due_epoch - 3600) is False
    # At the due instant: due.
    assert await scheduler.is_due(task_id, due_epoch) is True



async def test_next_run_is_right_across_spring_forward(scheduler):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    berlin = ZoneInfo("Europe/Berlin")
    # 2026-03-29 02:00 local does not exist (clocks jump 02:00 -> 03:00).
    before = datetime(2026, 3, 28, 12, 0, tzinfo=berlin)
    task_id = await scheduler.add_task(
        "DST spring", "0 2 * * *", "create_backup", timezone="Europe/Berlin",
    )
    nxt = await scheduler.next_run_for(task_id, int(before.timestamp()))
    # The first real 02:00 after the gap is 03:00 CEST on 03-29.
    assert datetime.fromtimestamp(nxt, berlin).isoformat() == "2026-03-29T03:00:00+02:00"


async def test_next_run_is_right_across_fall_back(scheduler):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    berlin = ZoneInfo("Europe/Berlin")
    # 2026-10-25 02:30 local happens twice (CEST then CET). The FIRST one wins.
    before = datetime(2026, 10, 24, 12, 0, tzinfo=berlin)
    task_id = await scheduler.add_task(
        "DST fall", "30 2 * * *", "create_backup", timezone="Europe/Berlin",
    )
    nxt = await scheduler.next_run_for(task_id, int(before.timestamp()))
    first = datetime.fromtimestamp(nxt, berlin)
    assert first.isoformat() == "2026-10-25T02:30:00+02:00"
    assert int(first.utcoffset().total_seconds()) == 7200


# 5. PUT changes agent_name; 404 for an unknown id


async def test_put_changes_agent_name(client):
    created = await client.post("/api/tasks", json={
        "name": "Reassign", "schedule": "0 * * * *", "command": "create_backup",
        "agent_name": "alpha",
    })
    task_id = created.json()["id"]
    resp = await client.put(f"/api/tasks/{task_id}", json={"agent_name": "beta"})
    assert resp.status_code == 200
    task = (await client.get(f"/api/tasks/{task_id}")).json()
    assert task["agent_name"] == "beta"


async def test_put_unknown_id_answers_404(client):
    resp = await client.put("/api/tasks/99999", json={"name": "Ghost"})
    assert resp.status_code == 404
    # Control: a known id answers 200.
    created = await client.post("/api/tasks", json={
        "name": "Known", "schedule": "0 * * * *", "command": "create_backup",
    })
    ok = await client.put(f"/api/tasks/{created.json()['id']}", json={"name": "Known2"})
    assert ok.status_code == 200


# 6. Presets: idempotent per agent, only what can run


async def test_presets_offer_only_what_can_run(client):
    resp = await client.get("/api/tasks/presets")
    assert resp.status_code == 200
    presets = resp.json()
    assert presets
    from tinyagentos.scheduler.routine_actions import is_dispatchable
    for preset in presets:
        for t in preset["tasks"]:
            assert is_dispatchable(t["command"]), t


async def test_apply_preset_twice_changes_nothing_the_second_time(client):
    presets = (await client.get("/api/tasks/presets")).json()
    preset_id = presets[0]["id"]
    first = await client.post(
        f"/api/tasks/presets/{preset_id}/apply", json={"agent_name": "twice-agent"},
    )
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["tasks_created"] > 0
    second = await client.post(
        f"/api/tasks/presets/{preset_id}/apply", json={"agent_name": "twice-agent"},
    )
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["tasks_created"] == 0
    assert second_body.get("already_applied") is True
    listed = (await client.get("/api/tasks?agent=twice-agent")).json()
    assert len(listed) == first_body["tasks_created"]


# Run engine: two ticks at once run a routine once; results recorded


@pytest_asyncio.fixture
async def scheduler(tmp_path):
    s = TaskScheduler(tmp_path / "scheduler.db")
    await s.init()
    yield s
    await s.close()


@pytest.fixture
def app_state(scheduler, tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "dummy.txt").write_text("hello")
    return SimpleNamespace(scheduler=scheduler, data_dir=data_dir)


async def test_two_ticks_at_once_run_a_routine_once(scheduler, app_state):
    import asyncio

    task_id = await scheduler.add_task("Racy", "* * * * *", "create_backup")
    await scheduler._db.execute("UPDATE scheduled_tasks SET last_run = 0 WHERE id = ?", (task_id,))
    await scheduler._db.commit()
    now = time.time() + 10 * 365 * 24 * 3600
    results = await asyncio.gather(run_due_once(app_state, now), run_due_once(app_state, now))
    assert sorted(results) == [0, 1]
    backups = list((app_state.data_dir / "data-backups").glob("auto-*"))
    assert len(backups) == 1
    runs = await scheduler.list_runs(task_id)
    assert len(runs) == 1


async def test_a_failed_run_is_recorded_as_failed_with_a_reason(scheduler, app_state):
    task_id = await scheduler.add_task("Broken", "* * * * *", "create_backup")
    await scheduler._db.execute("UPDATE scheduled_tasks SET last_run = 0 WHERE id = ?", (task_id,))
    await scheduler._db.commit()

    async def boom(_state):
        raise RuntimeError("disk on fire")

    from tinyagentos.scheduler import task_runner

    original = task_runner.ACTIONS["create_backup"].handler
    task_runner.ACTIONS["create_backup"].handler = boom
    try:
        now = time.time() + 10 * 365 * 24 * 3600
        dispatched = await run_due_once(app_state, now)
    finally:
        task_runner.ACTIONS["create_backup"].handler = original
    assert dispatched == 1  # it ran; it failed
    runs = await scheduler.list_runs(task_id)
    assert len(runs) == 1
    assert runs[0]["ok"] is False
    assert "disk on fire" in runs[0]["reason"]
    task = await scheduler.get_task(task_id)
    assert task["last_result"]["ok"] is False


async def test_claim_and_history_share_one_transaction(scheduler):
    """The claim that stops a double run and the run row it opens land
    together: claim_run opens the history row in the SAME transaction as
    the claim, so a run is never claimed without its history and never
    recorded without the claim."""
    task_id = await scheduler.add_task("Atomic", "* * * * *", "create_backup")
    run_id = await scheduler.claim_run(task_id, None, 1000, 2000)
    assert run_id is not None
    runs = await scheduler.list_runs(task_id)
    assert len(runs) == 1
    # The row opens pending (ok is None) until the handler answers.
    assert runs[0]["ok"] is None
    await scheduler.finish_run(run_id, ok=True, reason="", duration_ms=5)
    runs = await scheduler.list_runs(task_id)
    assert runs[0]["ok"] is True
    # The claim guard still holds: a second claim on the same last_run loses.
    again = await scheduler.claim_run(task_id, None, 1000, 2000)
    assert again is None


# Upgrade: today's database with the old presets starts and shows "cannot run"

OLD_SCHEMA = """
CREATE TABLE scheduled_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    agent_name TEXT,
    schedule TEXT NOT NULL,
    command TEXT NOT NULL,
    description TEXT DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    last_run INTEGER,
    next_run INTEGER,
    created_at INTEGER NOT NULL
);
CREATE TABLE task_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT '',
    tasks TEXT NOT NULL
);
"""

OLD_PRESETS = [
    ("Daily Memory Maintenance", "Embed new transcripts and clean up old memories daily",
     [{"name": "Daily Embed", "schedule": "0 2 * * *", "command": "qmd embed", "description": "Embed new content at 2am"},
      {"name": "Memory Cleanup", "schedule": "0 3 * * *", "command": "qmd maintenance --cleanup", "description": "Clean orphaned vectors at 3am"}]),
    ("Health Checks", "Regular health monitoring tasks",
     [{"name": "Backend Ping", "schedule": "*/5 * * * *", "command": "curl -sf http://localhost:7833/health", "description": "Check rkllama every 5 min"}]),
]


async def test_old_database_with_old_presets_starts_and_shows_cannot_run(tmp_path):
    db_path = tmp_path / "scheduler.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(OLD_SCHEMA)
    now = int(time.time())
    conn.execute(
        "INSERT INTO scheduled_tasks (name, agent_name, schedule, command, description, enabled, last_run, next_run, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("Daily Embed", "old-agent", "0 2 * * *", "qmd embed", "Embed new content at 2am", 1, None, None, now),
    )
    conn.execute(
        "INSERT INTO scheduled_tasks (name, agent_name, schedule, command, description, enabled, last_run, next_run, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("Backend Ping", None, "*/5 * * * *", "curl -sf http://localhost:7833/health", "Check rkllama every 5 min", 1, 12345, None, now),
    )
    for name, desc, tasks in OLD_PRESETS:
        conn.execute(
            "INSERT INTO task_presets (name, description, tasks) VALUES (?, ?, ?)",
            (name, desc, json.dumps(tasks)),
        )
    conn.commit()
    conn.close()

    store = TaskScheduler(db_path)
    await store.init()
    try:
        tasks = await store.list_tasks()
        assert len(tasks) == 2
        legacy = {t["name"]: t for t in tasks}
        assert legacy["Daily Embed"]["cannot_run"] is True
        assert legacy["Backend Ping"]["cannot_run"] is True
        # New columns exist at their defaults; the runs table exists.
        runs = await store.list_runs(legacy["Daily Embed"]["id"])
        assert runs == []
        # The store starts a second time without complaint.
        second = TaskScheduler(db_path)
        await second.init()
        await second.close()
        # Presets still readable. tsk-phzxwl repair 6: the OLD preset rows (exactly
        # the old default, commands nobody can run) are REPLACED on open, so no
        # preset offers a command that cannot run any more. The legacy task ROWS
        # above still stay, shown "cannot run" (card point 2, unchanged). The new
        # runnable defaults are offered.
        presets = await store.get_presets()
        by_name = {p["name"]: p for p in presets}
        assert "Daily Memory Maintenance" in by_name
        assert by_name["Daily Memory Maintenance"]["can_run_all"] is True
        assert "Health Checks" not in by_name  # the old curl preset has no runnable replacement
        for p in presets:
            assert p["can_run_all"] is True
    finally:
        await store.close()


# Controls that must pass in both states (named in the PR body)


async def test_control_backup_action_still_runs_through_the_runner(scheduler, app_state):
    """Guard test: the one command that already worked keeps working.

    Every assertion here holds on the base code too; it fails only if the
    refactor breaks the existing backup path. Named in the PR body as the
    both-states guard.
    """
    task_id = await scheduler.add_task("auto-backup", "* * * * *", "create_backup")
    await scheduler._db.execute("UPDATE scheduled_tasks SET last_run = 0 WHERE id = ?", (task_id,))
    await scheduler._db.commit()
    now = time.time() + 10 * 365 * 24 * 3600
    dispatched = await run_due_once(app_state, now)
    assert dispatched == 1
    assert len(list((app_state.data_dir / "data-backups").glob("auto-*"))) == 1
    task = await scheduler.get_task(task_id)
    assert task["last_run"] == int(now)

