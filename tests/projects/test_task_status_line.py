"""The status line of a claimed card: storage, upgrade and clearing."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
import pytest_asyncio

from tinyagentos.projects.events import ProjectEventBroker
from tinyagentos.projects.task_store import ProjectTaskStore

_OLD = Path(__file__).parent / "fixtures" / "tasks_before_status_line.sql"


@pytest_asyncio.fixture
async def store(tmp_path):
    broker = ProjectEventBroker()
    s = ProjectTaskStore(tmp_path / "tasks.db", broker=broker)
    await s.init()
    s.broker_for_test = broker
    yield s
    await s.close()


async def _claimed(store, holder="agent-1") -> str:
    task = await store.create_task("p1", "Order form", created_by="u1")
    assert await store.claim_task(task["id"], holder)
    return task["id"]


async def _with_line(store, holder="agent-1") -> str:
    tid = await _claimed(store, holder)
    assert await store.set_status_note(tid, holder, "Writing the order form") is None
    return tid


@pytest.mark.asyncio
async def test_an_old_database_opens_and_keeps_its_cards(tmp_path):
    db = tmp_path / "tasks.db"
    con = sqlite3.connect(db)
    con.executescript(_OLD.read_text())
    con.commit()
    before = con.execute("SELECT id, title, status, claimed_by FROM project_tasks ORDER BY id").fetchall()
    con.close()

    for _ in range(2):  # the upgrade must also survive the next start
        s = ProjectTaskStore(db)
        await s.init()
        rows = sorted(await s.list_tasks("prj-old"), key=lambda t: t["id"])
        assert [(t["id"], t["title"], t["status"], t["claimed_by"]) for t in rows] == before
        held = next(t for t in rows if t["status"] == "claimed")
        assert len(await s.list_comments(held["id"])) == 1
        if _ == 0:
            assert [t["status_note"] for t in rows] == ["", "", ""]
            assert [t["status_note_at"] for t in rows] == [None, None, None]
            assert await s.set_status_note(held["id"], "agent-1", "Half done") is None
        else:
            assert held["status_note"] == "Half done"
        await s.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("end", ["release", "close", "park", "open_by_edit", "quarantine"])
async def test_every_end_of_a_claim_clears_it(store, end):
    tid = await _with_line(store)
    if end == "release":
        assert await store.release_task(tid, "agent-1", strike=False)
    elif end == "close":
        assert await store.close_task(tid, closed_by="agent-1")
    elif end == "park":
        assert await store.park_task(tid, "u1")
    elif end == "open_by_edit":
        await store.update_task(tid, status="open")
    else:
        assert await store.quarantine_task(tid, "system")
    task = await store.get_task(tid)
    assert (task["status_note"], task["status_note_at"]) == ("", None)


@pytest.mark.asyncio
async def test_a_new_claim_starts_with_no_line_and_may_set_one_at_once(store):
    tid = await _with_line(store)
    await store.release_task(tid, "agent-1", strike=False)
    assert await store.claim_task(tid, "agent-2")
    assert (await store.get_task(tid))["status_note"] == ""
    assert await store.set_status_note(tid, "agent-2", "Reading it") is None


@pytest.mark.asyncio
async def test_the_event_never_brings_back_an_ended_line(store, monkeypatch):
    """The claim changes hands between the write and the event: the event shows the card as it is now."""
    tid = await _claimed(store)
    events = await store.broker_for_test.subscribe("p1")
    read = store.get_task

    async def handed_over_first(task_id):
        monkeypatch.setattr(store, "get_task", read)
        await store.release_task(task_id, "agent-1", strike=False)
        assert await store.claim_task(task_id, "agent-2")
        return await read(task_id)

    monkeypatch.setattr(store, "get_task", handed_over_first)
    assert await store.set_status_note(tid, "agent-1", "Writing") is None
    patches = []
    while not events.empty():
        event = events.get_nowait()
        if event.kind == "task.updated":
            patches.append(event.payload["patch"])
    assert patches == [{"status_note": "", "status_note_at": None}]


@pytest.mark.asyncio
async def test_other_edits_keep_the_line(store):
    tid = await _with_line(store)
    await store.update_task(tid, title="Order form, again", priority=1)
    assert (await store.get_task(tid))["status_note"] == "Writing the order form"


@pytest.mark.asyncio
async def test_only_a_claimed_card_takes_a_line(store):
    task = await store.create_task("p1", "Open card", created_by="u1")
    code, message = await store.set_status_note(task["id"], "u1", "x", holder_only=False)
    assert (code, "claimed" in message) == (409, True)


@pytest.mark.asyncio
async def test_one_change_in_ten_seconds_per_card(store, monkeypatch):
    from tinyagentos.projects import task_status_line

    now = [1000.0]
    monkeypatch.setattr(task_status_line, "_now", lambda: now[0])
    tid = await _claimed(store)
    other = await _claimed(store, "agent-2")
    assert await store.set_status_note(tid, "agent-1", "one") is None
    now[0] += 9.9
    assert (await store.set_status_note(tid, "agent-1", "two"))[0] == 429
    assert (await store.set_status_note(tid, "agent-1", ""))[0] == 429
    assert await store.set_status_note(tid, "agent-1", "one") is None  # no change
    assert await store.set_status_note(other, "agent-2", "two") is None  # per card
    now[0] += 0.2
    assert await store.set_status_note(tid, "agent-1", "two") is None
    assert (await store.get_task(tid))["status_note"] == "two"


@pytest.mark.parametrize(
    "given, kept",
    [
        ("  Writing the form \n", "Writing the form"),
        ("one\ntwo\tthree", "one two three"),
        ("a\x00b\x1bc\x7fd", "abcd"),
        ("up\u2028down\u202eback", "up downback"),
        ("<b>bold</b> **x**", "<b>bold</b> **x**"),
        ("\x07 \n", ""),
    ],
)
def test_the_line_is_one_plain_line(given, kept):
    from tinyagentos.projects.task_status_line import clean_note

    assert clean_note(given) == kept
