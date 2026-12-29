"""RED tests for the agent list store (tsk-gs5qe4).

One running to-do list per agent, kept for good: no deletes, a history row
per change, an optimistic version, proof required to enter done, a reason
required to enter dropped, and the person's own words (asked) never changed
after creation. The store lives in the same database file as TodoStore.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from tinyagentos.todo.agent_list_store import AgentListStore


# --------------------------------------------------------------------- helpers

@pytest_asyncio.fixture
async def store(tmp_path):
    s = AgentListStore(tmp_path / "todo.db")
    await s.init()
    yield s
    await s.close()


# ------------------------------------------------------------------- creation

@pytest.mark.asyncio
async def test_add_item_writes_one_row(store):
    item = await store.add_item(
        agent_id="agent-a",
        text="buy milk",
        asked="please pick up milk",
        added_by="user-1",
    )
    assert item["id"]
    assert item["agent_id"] == "agent-a"
    assert item["text"] == "buy milk"
    assert item["asked"] == "please pick up milk"
    assert item["state"] == "open"
    assert item["version"] == 1
    assert item["project_id"] is None


@pytest.mark.asyncio
async def test_asked_is_written_once(store):
    import inspect

    item = await store.add_item(
        agent_id="agent-a", text="x", asked="the person's words", added_by="u1"
    )
    assert item["asked"] == "the person's words"
    # The store offers no way to change asked at all: change_item does not even
    # accept it, so the person's words cannot be rewritten through the store.
    params = inspect.signature(store.change_item).parameters
    assert "asked" not in params


# ------------------------------------------------------------------- no delete

@pytest.mark.asyncio
async def test_store_has_no_delete_method(store):
    # The new kind has no delete at all, in the store.
    assert not hasattr(store, "delete_item")
    assert not hasattr(store, "delete")


# --------------------------------------------------------------------- history

@pytest.mark.asyncio
async def test_every_change_writes_a_history_row(store):
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    await store.change_item(item["id"], state="working", by="agent-a", base_version=1)
    await store.change_item(item["id"], state="done", proof="tested ok", by="agent-a", base_version=2)

    history = await store.history_for_item(item["id"])
    # creation + two changes
    assert len(history) == 3
    versions = [h["version"] for h in history]
    assert versions == [1, 2, 3]
    assert all(h["item_id"] == item["id"] for h in history)
    assert all(h["who"] for h in history)
    assert all(h["changed_at"] for h in history)


@pytest.mark.asyncio
async def test_back_to_open_keeps_old_proof_in_history(store):
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    await store.change_item(item["id"], state="done", proof="did it", by="agent-a", base_version=1)
    await store.change_item(item["id"], state="open", by="agent-a", base_version=2)

    history = await store.history_for_item(item["id"])
    done_rows = [h for h in history if h.get("state") == "done"]
    assert done_rows, "the done state with its proof must survive in history"
    assert done_rows[0].get("proof") == "did it"


# ----------------------------------------------------------------------- proof

@pytest.mark.asyncio
async def test_done_without_proof_is_rejected(store):
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    with pytest.raises(ValueError, match="requires proof"):
        await store.change_item(item["id"], state="done", by="agent-a", base_version=1)
    assert await store.get_item(item["id"]) == item
    changed = await store.change_item(
        item["id"], state="done", by="agent-a", base_version=1, proof="ok"
    )
    assert changed["state"] == "done"


@pytest.mark.asyncio
async def test_dropped_without_reason_is_rejected(store):
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    with pytest.raises(ValueError, match="requires a reason"):
        await store.change_item(item["id"], state="dropped", by="agent-a", base_version=1)
    assert await store.get_item(item["id"]) == item
    changed = await store.change_item(
        item["id"], state="dropped", by="agent-a", base_version=1, reason="ok"
    )
    assert changed["state"] == "dropped"


@pytest.mark.asyncio
async def test_done_with_proof_and_dropped_with_reason_succeed(store):
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    done = await store.change_item(
        item["id"], state="done", proof="seen at https://example.com", by="agent-a",
        base_version=1,
    )
    assert done["state"] == "done"
    assert done["proof"] == "seen at https://example.com"

    dropped = await store.change_item(
        item["id"], state="dropped", reason="not needed", by="agent-a",
        base_version=2,
    )
    assert dropped["state"] == "dropped"
    assert dropped["reason"] == "not needed"


# --------------------------------------------------------------------- version

@pytest.mark.asyncio
async def test_version_bumped_on_every_change(store):
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    assert item["version"] == 1
    v2 = await store.change_item(item["id"], state="working", by="agent-a", base_version=1)
    assert v2["version"] == 2
    v3 = await store.change_item(item["id"], state="done", proof="ok", by="agent-a", base_version=2)
    assert v3["version"] == 3


@pytest.mark.asyncio
async def test_stale_version_is_rejected(store):
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    await store.change_item(item["id"], state="working", by="agent-a", base_version=1)
    # The caller still holds version 1; the item is now version 2.
    with pytest.raises(ConflictError):
        await store.change_item(
            item["id"], state="done", proof="ok", by="agent-a", base_version=1
        )


@pytest.mark.asyncio
async def test_change_without_base_version_is_rejected(store):
    """P5: base_version is required; a change without it is refused."""
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    with pytest.raises(ValueError, match="base_version is required"):
        await store.change_item(item["id"], state="working", by="agent-a")
    assert await store.get_item(item["id"]) == item


@pytest.mark.asyncio
async def test_current_version_matches(store):
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    cur = await store.current_version(item["id"])
    assert cur == 1


# ---------------------------------------------------------------- project view

@pytest.mark.asyncio
async def test_project_filter_returns_only_that_projects_items(store):
    a = await store.add_item(
        agent_id="agent-a", text="p1", asked="a", added_by="u1", project_id="proj-1"
    )
    b = await store.add_item(
        agent_id="agent-a", text="p2", asked="a", added_by="u1", project_id="proj-2"
    )
    c = await store.add_item(
        agent_id="agent-a", text="none", asked="a", added_by="u1"
    )
    rows = await store.list_items(agent_id="agent-a", project_id="proj-1")
    assert [r["id"] for r in rows] == [a["id"]]
    assert b["id"] not in [r["id"] for r in rows]
    assert c["id"] not in [r["id"] for r in rows]


@pytest.mark.asyncio
async def test_list_items_filters_by_state(store):
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    await store.change_item(item["id"], state="working", by="agent-a", base_version=1)
    working = await store.list_items(agent_id="agent-a", state="working")
    open_rows = await store.list_items(agent_id="agent-a", state="open")
    assert [r["id"] for r in working] == [item["id"]]
    assert open_rows == []


# ------------------------------------------------------------------- migration

@pytest.mark.asyncio
async def test_existing_database_gets_the_new_tables(tmp_path):
    # A data folder from today's version (todo.db without the agent tables)
    # starts and gets the new tables on init.
    import aiosqlite

    db = tmp_path / "todo.db"
    async with aiosqlite.connect(str(db)) as conn:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS todo_lists ("
            "id TEXT PRIMARY KEY, owner_user_id TEXT NOT NULL)"
        )
        await conn.commit()

    s = AgentListStore(db)
    await s.init()
    async with aiosqlite.connect(str(db)) as conn:
        cur = await conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('agent_list_items','agent_list_history')"
        )
        names = {r[0] for r in await cur.fetchall()}
    assert names == {"agent_list_items", "agent_list_history"}
    await s.close()


# Import the conflict marker after the store so the test module loads even at
# RED (the store does not exist yet -> ImportError is the first red).
from tinyagentos.todo.agent_list_store import ConflictError  # noqa: E402


# ============================================================ L1 fix round (P5/P10/P11)

@pytest.mark.asyncio
async def test_history_enforces_unique_item_version(store):
    """P5: the history table carries UNIQUE(item_id, version), so two rows can
    never claim the same version of one item."""
    import sqlite3

    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    # Version 1 is already taken by the creation row; insert a fresh version 2,
    # then try to claim version 2 again: the second must be refused.
    await store._db.execute(
        "INSERT INTO agent_list_history (id, item_id, version, who, changed_at, what)"
        " VALUES ('dup-1', ?, 2, 'u1', 0, '{}')",
        (item["id"],),
    )
    await store._db.commit()
    with pytest.raises(sqlite3.IntegrityError):
        await store._db.execute(
            "INSERT INTO agent_list_history (id, item_id, version, who, changed_at, what)"
            " VALUES ('dup-2', ?, 2, 'u1', 0, '{}')",
            (item["id"],),
        )


@pytest.mark.asyncio
async def test_change_item_text_writes_old_text_to_history(store):
    """P10: text is correctable; the old text goes to the history row."""
    item = await store.add_item(agent_id="agent-a", text="old text", asked="a", added_by="u1")
    updated = await store.change_item(
        item["id"], text="new text", by="agent-a", base_version=1
    )
    assert updated["text"] == "new text"
    history = await store.history_for_item(item["id"])
    text_row = [h for h in history if h.get("old_text") == "old text"]
    assert text_row, "the previous text must survive in history"


@pytest.mark.asyncio
async def test_change_item_rejects_unknown_state(store):
    """P9/P10: state is one of the five; anything else is refused."""
    item = await store.add_item(agent_id="agent-a", text="x", asked="a", added_by="u1")
    with pytest.raises(ValueError, match="unknown state"):
        await store.change_item(item["id"], state="bogus", by="agent-a", base_version=1)
    assert await store.get_item(item["id"]) == item
    changed = await store.change_item(
        item["id"], state="working", by="agent-a", base_version=1
    )
    assert changed["state"] == "working"


@pytest.mark.asyncio
async def test_old_todo_db_from_today_keeps_rows_and_gets_tables_started_twice(tmp_path):
    """P11: a todo.db made by the present dev version opens, keeps its rows and
    gets the new tables, started twice."""
    import aiosqlite

    db = tmp_path / "todo.db"
    async with aiosqlite.connect(str(db)) as conn:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS todo_lists ("
            "id TEXT PRIMARY KEY, owner_user_id TEXT NOT NULL)"
        )
        await conn.execute(
            "INSERT INTO todo_lists (id, owner_user_id) VALUES ('legacy-1', 'u1')"
        )
        await conn.commit()

    # First start: the new tables appear, the legacy row survives.
    s1 = AgentListStore(db)
    await s1.init()
    async with aiosqlite.connect(str(db)) as conn:
        cur = await conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        names = {r[0] for r in await cur.fetchall()}
        assert "agent_list_items" in names
        assert "agent_list_history" in names
        cur = await conn.execute("SELECT id FROM todo_lists WHERE id='legacy-1'")
        assert (await cur.fetchone()) is not None, "the legacy row must survive"
    await s1.close()

    # Second start: idempotent, the legacy row still there, the new tables still
    # there, and a row written on the first start survives.
    s2 = AgentListStore(db)
    await s2.init()
    item = await s2.add_item(agent_id="agent-a", text="second start", asked="a", added_by="u1")
    async with aiosqlite.connect(str(db)) as conn:
        cur = await conn.execute("SELECT id FROM todo_lists WHERE id='legacy-1'")
        assert (await cur.fetchone()) is not None
        cur = await conn.execute(
            "SELECT text FROM agent_list_items WHERE id=?", (item["id"],)
        )
        assert (await cur.fetchone()) is not None
    await s2.close()


# --------------------------------------------- found while reading before merge

@pytest.mark.asyncio
async def test_a_second_start_leaves_the_history_table_alone(tmp_path):
    first = AgentListStore(tmp_path / "todo.db")
    await first.init()
    item = await first.add_item(agent_id="agent-a", text="kept", added_by="u1")
    await first.close()

    second = AgentListStore(tmp_path / "todo.db")
    statements: list[str] = []
    real = second._post_init

    async def _traced():
        await second._db.set_trace_callback(statements.append)
        await real()

    second._post_init = _traced
    await second.init()
    try:
        assert [s for s in statements if "DROP TABLE" in s.upper()] == []
        assert len(await second.history_for_item(item["id"])) == 1
    finally:
        await second.close()


@pytest.mark.asyncio
async def test_a_retried_write_answers_each_item_once(store):
    """A locked database runs the whole write again; the first try's ids must not stay in the answer."""
    import sqlite3

    real, tries = store._write_history, []

    async def _locked_once(**kw):
        tries.append(1)
        if len(tries) == 1:
            raise sqlite3.OperationalError("database is locked")
        await real(**kw)

    store._write_history = _locked_once
    created = await store.add_items([("one", "", "u1", None, None, None)], agent_id="agent-a")
    assert [i and i["text"] for i in created] == ["one"]

    tries.clear()
    moved = await store.reorder_items([(created[0]["id"], 4, "u1", 1)], agent_id="agent-a")
    assert [(i["id"], i["position"]) for i in moved] == [(created[0]["id"], 4)]


@pytest.mark.asyncio
async def test_proof_and_reason_can_be_corrected_and_never_vanish(store):
    item = await store.add_item(agent_id="agent-a", text="x", added_by="u1")
    with pytest.raises(ValueError):  # not done yet: said, not silently dropped
        await store.change_item(item["id"], proof="early", by="u1", base_version=1)
    await store.change_item(item["id"], state="done", proof="first", by="u1", base_version=1)
    fixed = await store.change_item(item["id"], proof="second", by="u1", base_version=2)
    assert (fixed["proof"], fixed["version"]) == ("second", 3)
    proofs = [h.get("proof") for h in await store.history_for_item(item["id"])]
    assert proofs == [None, "first", "second"]


@pytest.mark.asyncio
async def test_a_stale_change_is_refused_even_when_it_changes_nothing(store):
    item = await store.add_item(agent_id="agent-a", text="x", added_by="u1")
    await store.change_item(item["id"], state="working", by="u1", base_version=1)
    with pytest.raises(ConflictError):
        await store.change_item(item["id"], state="working", by="u1", base_version=1)
