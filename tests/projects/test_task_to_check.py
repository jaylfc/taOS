"""A claimed card can wait to be checked: storage, upgrade, clearing, leases."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos.projects.task_store import ProjectTaskStore

_FIXTURES = Path(__file__).parent / "fixtures"


@pytest_asyncio.fixture
async def store(tmp_path):
    s = ProjectTaskStore(tmp_path / "tasks.db")
    await s.init()
    yield s
    await s.close()


async def _claimed(store, holder="agent-1") -> str:
    task = await store.create_task("p1", "Order form", created_by="u1")
    assert await store.claim_task(task["id"], holder)
    return task["id"]


async def _waiting(store, holder="agent-1") -> str:
    tid = await _claimed(store, holder)
    assert await store.mark_to_check(tid, holder) is None
    return tid


@pytest.mark.asyncio
@pytest.mark.parametrize("made_by", ["tasks_before_status_line.sql", "tasks_before_to_check.sql"])
async def test_an_old_database_opens_and_keeps_its_cards(tmp_path, made_by):
    db = tmp_path / "tasks.db"
    con = sqlite3.connect(db)
    con.executescript((_FIXTURES / made_by).read_text())
    con.commit()
    query = "SELECT id, title, status, claimed_by FROM project_tasks ORDER BY id"
    before = con.execute(query).fetchall()
    con.close()

    for start in range(2):
        s = ProjectTaskStore(db)
        await s.init()
        rows = sorted(await s.list_tasks("prj-old"), key=lambda t: t["id"])
        assert [(t["id"], t["title"], t["status"], t["claimed_by"]) for t in rows] == before
        held = next(t for t in rows if t["status"] == "claimed")
        assert len(await s.list_comments(held["id"])) == 1
        if made_by.endswith("to_check.sql"):
            assert held["status_note"] == "Half done"
        if start == 0:
            assert [t["to_check_at"] for t in rows] == [None, None, None]
            assert await s.mark_to_check(held["id"], "agent-1") is None
        else:
            assert held["to_check_at"] > 0
            # The older database came with a trigger that knew no wait.
            assert await s.release_task(held["id"], "agent-1", strike=False)
            assert (await s.get_task(held["id"]))["to_check_at"] is None
        await s.close()


@pytest.mark.asyncio
async def test_a_waiting_card_is_still_claimed(store):
    tid = await _waiting(store)
    task = await store.get_task(tid)
    assert (task["status"], task["claimed_by"]) == ("claimed", "agent-1")
    assert task["to_check_at"] > 0
    assert await store.held_task("agent-1") == tid
    assert await store.list_ready_tasks("p1") == []
    assert [t["id"] for t in await store.list_tasks("p1", status="claimed")] == [tid]


@pytest.mark.asyncio
async def test_marking_twice_keeps_the_first_time(store):
    tid = await _waiting(store)
    first = (await store.get_task(tid))["to_check_at"]
    assert await store.mark_to_check(tid, "agent-1") is None
    assert (await store.get_task(tid))["to_check_at"] == first


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["release", "close", "park", "open_by_edit", "quarantine", "reclaim"])
async def test_close_release_park_and_claim_clear_it(store, end):
    tid = await _waiting(store)
    if end == "release":
        assert await store.release_task(tid, "agent-1", strike=False)
    elif end == "close":
        assert await store.close_task(tid, closed_by="agent-1")
    elif end == "park":
        assert await store.park_task(tid, "u1")
    elif end == "open_by_edit":
        await store.update_task(tid, status="open")
    elif end == "quarantine":
        assert await store.quarantine_task(tid, "system")
    else:
        await store.release_task(tid, "agent-1", strike=False)
        assert await store.claim_task(tid, "agent-2")
    assert (await store.get_task(tid))["to_check_at"] is None


@pytest.mark.asyncio
async def test_sending_back_keeps_the_comment(store):
    tid = await _waiting(store)
    assert await store.send_back(tid, "u1", "  The price is wrong.  ", holder_only=False) is None
    task = await store.get_task(tid)
    assert (task["status"], task["claimed_by"], task["to_check_at"]) == ("claimed", "agent-1", None)
    assert [(c["author_id"], c["body"]) for c in await store.list_comments(tid)] == [
        ("u1", "The price is wrong.")
    ]


@pytest.mark.asyncio
async def test_a_refused_send_back_saves_no_comment(store):
    tid = await _claimed(store)
    code, _ = await store.send_back(tid, "agent-1", "not waiting")
    assert code == 409
    await store.mark_to_check(tid, "agent-1")
    code, _ = await store.send_back(tid, "agent-2", "not mine")
    assert code == 403
    assert await store.list_comments(tid) == []


@pytest.mark.asyncio
async def test_only_a_claimed_card_can_wait(store):
    task = await store.create_task("p1", "Open card", created_by="u1")
    code, message = await store.mark_to_check(task["id"], "u1", holder_only=False)
    assert (code, "claimed" in message) == (409, True)


@pytest.mark.asyncio
async def test_the_last_word_told_is_what_is_stored(store, monkeypatch):
    """Sent back after the mark was saved but before the mark is told."""
    tid = await _claimed(store)
    told = []

    async def publish(_project, kind, payload):
        if kind == "task.updated" and "to_check_at" in payload.get("patch", {}):
            told.append(payload["patch"]["to_check_at"])

    monkeypatch.setattr(store, "_publish", publish)
    read = store.get_task

    async def sent_back_first(task_id):
        monkeypatch.setattr(store, "get_task", read)
        assert await store.send_back(task_id, "u1", holder_only=False) is None
        return await read(task_id)

    monkeypatch.setattr(store, "get_task", sent_back_first)
    await store.mark_to_check(tid, "agent-1")
    assert (await store.get_task(tid))["to_check_at"] is None
    assert told == [None, None]
