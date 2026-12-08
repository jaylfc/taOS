import asyncio

import pytest
import pytest_asyncio

from tinyagentos.projects.events import ProjectEventBroker
from tinyagentos.projects.task_store import ProjectTaskStore


@pytest_asyncio.fixture
async def store(tmp_path):
    s = ProjectTaskStore(tmp_path / "tasks.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def store_with_broker(tmp_path):
    broker = ProjectEventBroker()
    s = ProjectTaskStore(tmp_path / "tasks.db", broker=broker)
    await s.init()
    yield s, broker
    await s.close()


@pytest.mark.asyncio
async def test_create_and_get_task(store):
    t = await store.create_task(
        project_id="prj-aaa",
        title="Draft outline",
        body="Use 5 sections",
        created_by="user-1",
    )
    assert t["id"].startswith("tsk-")
    assert t["status"] == "open"
    assert t["title"] == "Draft outline"
    assert t["claimed_by"] is None
    assert t["parent_task_id"] is None

    again = await store.get_task(t["id"])
    assert again == t


@pytest.mark.asyncio
async def test_create_subtask(store):
    parent = await store.create_task(project_id="prj-aaa", title="P", created_by="u")
    child = await store.create_task(
        project_id="prj-aaa",
        title="C",
        created_by="u",
        parent_task_id=parent["id"],
    )
    assert child["parent_task_id"] == parent["id"]


@pytest.mark.asyncio
async def test_list_tasks_filter_by_status(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    b = await store.create_task(project_id="p", title="B", created_by="u")
    await store.close_task(b["id"], closed_by="u")

    open_tasks = await store.list_tasks(project_id="p", status="open")
    closed_tasks = await store.list_tasks(project_id="p", status="closed")
    assert [t["id"] for t in open_tasks] == [a["id"]]
    assert [t["id"] for t in closed_tasks] == [b["id"]]


@pytest.mark.asyncio
async def test_atomic_claim_only_one_winner(store):
    t = await store.create_task(project_id="p", title="A", created_by="u")
    first = await store.claim_task(t["id"], claimer_id="agent-1")
    second = await store.claim_task(t["id"], claimer_id="agent-2")
    assert first is True
    assert second is False
    again = await store.get_task(t["id"])
    assert again["claimed_by"] == "agent-1"
    assert again["status"] == "claimed"


@pytest.mark.asyncio
async def test_agent_cannot_hold_two_active_claims(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    b = await store.create_task(project_id="p", title="B", created_by="u")
    first = await store.claim_task(a["id"], claimer_id="agent-1")
    second = await store.claim_task(b["id"], claimer_id="agent-1")
    assert first is True
    assert second is False
    assert (await store.get_task(b["id"]))["status"] == "open"
    assert await store.held_task("agent-1") == a["id"]


@pytest.mark.asyncio
async def test_can_claim_again_after_release(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    b = await store.create_task(project_id="p", title="B", created_by="u")
    await store.claim_task(a["id"], claimer_id="agent-1")
    await store.release_task(a["id"], releaser_id="agent-1")
    assert await store.held_task("agent-1") is None
    assert await store.claim_task(b["id"], claimer_id="agent-1") is True


@pytest.mark.asyncio
async def test_can_claim_again_after_close(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    b = await store.create_task(project_id="p", title="B", created_by="u")
    await store.claim_task(a["id"], claimer_id="agent-1")
    await store.close_task(a["id"], closed_by="agent-1", reason="done")
    assert await store.held_task("agent-1") is None
    assert await store.claim_task(b["id"], claimer_id="agent-1") is True


@pytest.mark.asyncio
async def test_release_task(store):
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.claim_task(t["id"], claimer_id="agent-1")
    await store.release_task(t["id"], releaser_id="agent-1")
    again = await store.get_task(t["id"])
    assert again["claimed_by"] is None
    assert again["status"] == "open"


@pytest.mark.asyncio
async def test_release_only_by_claimer(store):
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.claim_task(t["id"], claimer_id="agent-1")
    ok = await store.release_task(t["id"], releaser_id="agent-2")
    assert ok is False
    again = await store.get_task(t["id"])
    assert again["claimed_by"] == "agent-1"


@pytest.mark.asyncio
async def test_close_task_records_metadata(store):
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.close_task(t["id"], closed_by="agent-1", reason="done")
    again = await store.get_task(t["id"])
    assert again["status"] == "closed"
    assert again["closed_by"] == "agent-1"
    assert again["close_reason"] == "done"
    assert again["closed_at"] is not None


@pytest.mark.asyncio
async def test_reopen_task_returns_closed_task_to_open_pool(store):
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.claim_task(t["id"], claimer_id="agent-1")
    await store.close_task(t["id"], closed_by="agent-1", reason="oops")
    assert await store.reopen_task(t["id"], reopened_by="jay") is True
    reopened = await store.get_task(t["id"])
    assert reopened["status"] == "open"
    assert reopened["closed_by"] is None
    assert reopened["closed_at"] is None
    assert reopened["close_reason"] is None
    # reopened task must return to the claimable pool, so the old claimer clears
    assert reopened["claimed_by"] is None
    assert reopened["claimed_at"] is None


@pytest.mark.asyncio
async def test_reopen_task_is_noop_when_not_closed(store):
    t = await store.create_task(project_id="p", title="A", created_by="u")
    assert await store.reopen_task(t["id"], reopened_by="jay") is False
    assert (await store.get_task(t["id"]))["status"] == "open"


@pytest.mark.asyncio
async def test_unquarantine_returns_claimed_task_to_claimable_pool(store):
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.claim_task(t["id"], claimer_id="agent-1")
    assert await store.quarantine_task(t["id"], actor="lead") is True
    assert await store.unquarantine_task(t["id"], actor="lead") is True
    back = await store.get_task(t["id"])
    assert back["status"] == "open"
    # unquarantined task must return to the claimable pool, so the old claimer clears
    assert back["claimed_by"] is None
    assert back["claimed_at"] is None
    # the pool must be real: claim_task requires claimed_by IS NULL, so a stale
    # claimer would leave the card open-but-unclaimable forever
    assert await store.claim_task(t["id"], claimer_id="agent-2") is True


@pytest.mark.asyncio
async def test_update_task_status_open_returns_task_to_claimable_pool(store):
    # Same class via the generic edit path: the owner/admin PATCH route can
    # set status='open' on a claimed card directly through update_task.
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.claim_task(t["id"], claimer_id="agent-1")
    await store.update_task(t["id"], status="open")
    back = await store.get_task(t["id"])
    assert back["status"] == "open"
    assert back["claimed_by"] is None
    assert back["claimed_at"] is None
    assert await store.claim_task(t["id"], claimer_id="agent-2") is True


@pytest.mark.asyncio
async def test_add_relationship_and_list(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    b = await store.create_task(project_id="p", title="B", created_by="u")
    rel = await store.add_relationship(
        project_id="p",
        from_task_id=a["id"],
        to_task_id=b["id"],
        kind="blocks",
        created_by="u",
    )
    assert rel["id"].startswith("rel-")
    rels = await store.list_relationships(a["id"])
    assert [r["to_task_id"] for r in rels] == [b["id"]]


@pytest.mark.asyncio
async def test_ready_tasks_excludes_blocked(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    b = await store.create_task(project_id="p", title="B", created_by="u")
    # b blocks a
    await store.add_relationship(
        project_id="p", from_task_id=a["id"], to_task_id=b["id"], kind="blocks", created_by="u"
    )
    ready = await store.list_ready_tasks(project_id="p")
    assert [t["id"] for t in ready] == [b["id"]]

    await store.close_task(b["id"], closed_by="u")
    ready = await store.list_ready_tasks(project_id="p")
    assert [t["id"] for t in ready] == [a["id"]]


@pytest.mark.asyncio
async def test_ready_tasks_excludes_claimed(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    await store.claim_task(a["id"], "agent-1")
    ready = await store.list_ready_tasks(project_id="p")
    assert ready == []


@pytest.mark.asyncio
async def test_threaded_comments(store):
    t = await store.create_task(project_id="p", title="A", created_by="u")
    c1 = await store.add_comment(task_id=t["id"], author_id="u", body="root")
    c2 = await store.add_comment(
        task_id=t["id"], author_id="u2", body="reply", replies_to_comment_id=c1["id"]
    )
    assert c1["id"].startswith("cmt-")
    assert c2["replies_to_comment_id"] == c1["id"]

    comments = await store.list_comments(task_id=t["id"])
    assert [c["id"] for c in comments] == [c1["id"], c2["id"]]


@pytest.mark.asyncio
async def test_closing_blocker_unblocks_ready_view(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    b = await store.create_task(project_id="p", title="B", created_by="u")
    c = await store.create_task(project_id="p", title="C", created_by="u")
    # a is blocked by both b and c
    await store.add_relationship(project_id="p", from_task_id=a["id"], to_task_id=b["id"], kind="blocks", created_by="u")
    await store.add_relationship(project_id="p", from_task_id=a["id"], to_task_id=c["id"], kind="blocks", created_by="u")

    ready = await store.list_ready_tasks(project_id="p")
    assert {t["id"] for t in ready} == {b["id"], c["id"]}

    await store.close_task(b["id"], closed_by="u")
    ready = await store.list_ready_tasks(project_id="p")
    assert {t["id"] for t in ready} == {c["id"]}

    await store.close_task(c["id"], closed_by="u")
    ready = await store.list_ready_tasks(project_id="p")
    assert {t["id"] for t in ready} == {a["id"]}


# ---------------------------------------------------------------------------
# get_task_context — goal ancestry + blocker graph
# ---------------------------------------------------------------------------

class _FakeProjectStore:
    def __init__(self, projects: dict):
        self._projects = projects

    async def get_project(self, project_id: str):
        return self._projects.get(project_id)


@pytest.mark.asyncio
async def test_get_task_context_not_found(store):
    with pytest.raises(ValueError):
        await store.get_task_context("tsk-nope")


@pytest.mark.asyncio
async def test_get_task_context_ancestry_order(store):
    root = await store.create_task(project_id="p", title="Root", created_by="u")
    mid = await store.create_task(
        project_id="p", title="Mid", created_by="u", parent_task_id=root["id"]
    )
    leaf = await store.create_task(
        project_id="p", title="Leaf", created_by="u", parent_task_id=mid["id"]
    )

    ctx = await store.get_task_context(leaf["id"])
    assert [a["id"] for a in ctx["ancestry"]] == [root["id"], mid["id"]]
    assert ctx["ancestry"][0]["title"] == "Root"
    assert ctx["ancestry"][1]["title"] == "Mid"
    # The task itself is excluded from its own ancestry.
    assert leaf["id"] not in [a["id"] for a in ctx["ancestry"]]


@pytest.mark.asyncio
async def test_get_task_context_no_ancestry_for_root_task(store):
    root = await store.create_task(project_id="p", title="Root", created_by="u")
    ctx = await store.get_task_context(root["id"])
    assert ctx["ancestry"] == []


@pytest.mark.asyncio
async def test_get_task_context_cycle_guard(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    b = await store.create_task(
        project_id="p", title="B", created_by="u", parent_task_id=a["id"]
    )
    # Force a cycle: a's parent becomes b, so a -> b -> a.
    await store.update_task(a["id"], parent_task_id=b["id"])

    ctx = await store.get_task_context(a["id"])
    # Must terminate (no infinite loop / crash) and not include a itself.
    assert a["id"] not in [x["id"] for x in ctx["ancestry"]]
    assert len(ctx["ancestry"]) <= 2


@pytest.mark.asyncio
async def test_get_task_context_blockers_and_is_blocked(store):
    dependent = await store.create_task(project_id="p", title="Dependent", created_by="u")
    blocker = await store.create_task(project_id="p", title="Blocker", created_by="u")
    await store.add_relationship(
        project_id="p", from_task_id=dependent["id"], to_task_id=blocker["id"],
        kind="blocks", created_by="u",
    )

    ctx = await store.get_task_context(dependent["id"])
    assert [b["id"] for b in ctx["blockers"]] == [blocker["id"]]
    assert ctx["is_blocked"] is True

    await store.close_task(blocker["id"], closed_by="u")
    ctx = await store.get_task_context(dependent["id"])
    assert ctx["is_blocked"] is False
    assert ctx["blockers"][0]["status"] == "closed"


@pytest.mark.asyncio
async def test_get_task_context_ignores_non_blocks_relationships(store):
    a = await store.create_task(project_id="p", title="A", created_by="u")
    b = await store.create_task(project_id="p", title="B", created_by="u")
    await store.add_relationship(
        project_id="p", from_task_id=a["id"], to_task_id=b["id"],
        kind="relates_to", created_by="u",
    )
    ctx = await store.get_task_context(a["id"])
    assert ctx["blockers"] == []
    assert ctx["is_blocked"] is False


@pytest.mark.asyncio
async def test_get_task_context_project_enrichment(tmp_path):
    fake_project_store = _FakeProjectStore(
        {"prj-1": {"id": "prj-1", "name": "Alpha", "description": "Ship the thing"}}
    )
    s = ProjectTaskStore(tmp_path / "tasks2.db", project_store=fake_project_store)
    await s.init()
    try:
        t = await s.create_task(project_id="prj-1", title="T", created_by="u")
        ctx = await s.get_task_context(t["id"])
        assert ctx["project"] == {"id": "prj-1", "name": "Alpha", "description": "Ship the thing"}
    finally:
        await s.close()


@pytest.mark.asyncio
async def test_get_task_context_project_falls_back_without_project_store(store):
    t = await store.create_task(project_id="p", title="T", created_by="u")
    ctx = await store.get_task_context(t["id"])
    assert ctx["project"]["id"] == "p"


# ---------------------------------------------------------------------------
# Checklist item tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_create_checklist_item(store):
    t = await store.create_task(project_id="p", title="Objective", created_by="u")
    item = await store.create_checklist_item(task_id=t["id"], text="First item", created_by="u")
    assert item["id"].startswith("cki-")
    assert item["text"] == "First item"
    assert item["done"] is False
    assert item["verified"] is False
    assert item["reported"] is False
    assert item["archived"] is False

    items = await store.list_checklist_items(task_id=t["id"])
    assert len(items) == 1
    assert items[0]["id"] == item["id"]

    all_items = await store.list_checklist_items(task_id=t["id"], include_archived=True)
    assert len(all_items) == 1


@pytest.mark.asyncio
async def test_cannot_archive_unverified(store):
    t = await store.create_task(project_id="p", title="Objective", created_by="u")
    item = await store.create_checklist_item(task_id=t["id"], text="Unverified item", created_by="u")
    with pytest.raises(ValueError, match="item cannot be archived: not verified"):
        await store.archive_checklist_item(item_id=item["id"])


@pytest.mark.asyncio
async def test_cannot_archive_unreported(store):
    t = await store.create_task(project_id="p", title="Objective", created_by="u")
    item = await store.create_checklist_item(task_id=t["id"], text="Unreported item", created_by="u")
    await store.update_checklist_item(item_id=item["id"], verified=True)
    with pytest.raises(ValueError, match="item cannot be archived: not reported"):
        await store.archive_checklist_item(item_id=item["id"])


@pytest.mark.asyncio
async def test_can_archive_after_verification_and_report(store):
    t = await store.create_task(project_id="p", title="Objective", created_by="u")
    item = await store.create_checklist_item(task_id=t["id"], text="Complete item", created_by="u")
    await store.update_checklist_item(item_id=item["id"], verified=True, reported=True)
    archived = await store.archive_checklist_item(item_id=item["id"])
    assert archived["archived"] is True
    all_items = await store.list_checklist_items(task_id=t["id"], include_archived=True)
    assert any(i["id"] == item["id"] for i in all_items)


@pytest.mark.asyncio
async def test_survives_agent_restart(store):
    t = await store.create_task(project_id="p", title="Objective", created_by="u")
    item = await store.create_checklist_item(task_id=t["id"], text="Persistent item", created_by="u")
    items = await store.list_checklist_items(task_id=t["id"])
    assert len(items) == 1
    assert items[0]["text"] == "Persistent item"
    assert items[0]["archived"] is False
    all_items = await store.list_checklist_items(task_id=t["id"], include_archived=True)
    assert len(all_items) == 1


@pytest.mark.asyncio
async def test_checklist_item_event_delivered_at_project_scope(store_with_broker):
    """Defect 1: checklist.item.created must be published under the PROJECT id
    so project-scoped subscribers receive it.

    On the BASE branch the event is published under the task_id, so the project
    subscription never fires and this test fails.
    """
    store, broker = store_with_broker
    t = await store.create_task(project_id="proj-red", title="Objective", created_by="u")
    queue = await broker.subscribe("proj-red")
    await store.create_checklist_item(task_id=t["id"], text="step one", created_by="u")
    collected = []
    while not queue.empty():
        collected.append(queue.get_nowait())
    checklist_events = [e for e in collected if e.kind == "checklist.item.created"]
    assert checklist_events, (
        f"expected checklist.item.created at project scope, got: {[e.kind for e in collected]}"
    )
    assert checklist_events[0].payload["task_id"] == t["id"]


async def _delete_task_row(store, task_id: str) -> None:
    """Drop a task row out from under its checklist items.

    ``task_checklist_items.task_id`` declares ``REFERENCES project_tasks(id)``
    but ProjectTaskStore never issues ``PRAGMA foreign_keys = ON``, so SQLite
    does not enforce it and a live checklist item can outlive its task.
    """
    await store._db.execute("DELETE FROM project_tasks WHERE id = ?", (task_id,))
    await store._db.commit()


@pytest.mark.asyncio
async def test_archive_checklist_item_refuses_when_task_is_gone(store_with_broker):
    """Archiving an orphaned item must raise, not publish off-topic.

    The fallback resolved the publish topic to something that is not a
    project_id, so ``checklist.item.archived`` landed on a channel no
    project subscriber listens to and the mutation was silently lost.
    """
    store, broker = store_with_broker
    t = await store.create_task(project_id="proj-orphan", title="Objective", created_by="u")
    item = await store.create_checklist_item(task_id=t["id"], text="step one", created_by="u")
    await store.update_checklist_item(item_id=item["id"], verified=True, reported=True)
    await _delete_task_row(store, t["id"])

    # Captured rather than asserted with pytest.raises so the topic assertion
    # below is the one that reports the defect, not an unreached line after it.
    raised: ValueError | None = None
    try:
        await store.archive_checklist_item(item_id=item["id"])
    except ValueError as exc:
        raised = exc

    # Nothing may reach a non-project channel: "" is the current fallback
    # topic, the task_id is the pre-#2622 one. Both are dead letter boxes.
    for dead_topic in ("", t["id"]):
        queue = await broker.subscribe(dead_topic)
        stray = []
        while not queue.empty():
            stray.append(queue.get_nowait().kind)
        assert not stray, f"event published to dead topic {dead_topic!r}: {stray}"

    assert raised is not None and "task not found" in str(raised), (
        f"archive must refuse an item whose task is gone, raised: {raised!r}"
    )
    # The refused archive must not have mutated the row either.
    again = await store.get_checklist_item(item["id"])
    assert again["archived"] is False


@pytest.mark.asyncio
async def test_create_checklist_item_refuses_when_task_is_missing(store_with_broker):
    """Same defect on the sibling create path — it must refuse, not orphan a row."""
    store, broker = store_with_broker

    raised: ValueError | None = None
    try:
        await store.create_checklist_item(task_id="tsk-ghost", text="step one", created_by="u")
    except ValueError as exc:
        raised = exc

    for dead_topic in ("", "tsk-ghost"):
        queue = await broker.subscribe(dead_topic)
        stray = []
        while not queue.empty():
            stray.append(queue.get_nowait().kind)
        assert not stray, f"event published to dead topic {dead_topic!r}: {stray}"

    assert raised is not None and "task not found" in str(raised), (
        f"create must refuse a missing task, raised: {raised!r}"
    )
    assert await store.list_checklist_items(task_id="tsk-ghost", include_archived=True) == []


@pytest.mark.asyncio
async def test_checklist_item_created_by_persists(store):
    """Acceptance 1: Round-trip test: create_checklist_item(created_by="u") -> list_checklist_items returns created_by == "u". RED on origin/dev (column absent), green on the fix."""
    t = await store.create_task(project_id="p", title="Objective", created_by="u")
    item = await store.create_checklist_item(task_id=t["id"], text="Test item", created_by="user-123")
    assert item["created_by"] == "user-123"

    items = await store.list_checklist_items(task_id=t["id"])
    assert len(items) == 1
    assert items[0]["created_by"] == "user-123"
    assert items[0]["text"] == "Test item"


@pytest.mark.asyncio
async def test_checklist_item_created_by_upgrade_from_pre_schema(tmp_path):
    """Acceptance 2: Existing-DB upgrade test: build a db with the PRE-change schema (no created_by), run store init, then create_checklist_item succeeds and persists created_by."""
    db_path = tmp_path / "old_schema.db"
    await _create_old_schema_db(db_path)

    s = ProjectTaskStore(db_path)
    await s.init()

    try:
        t = await s.create_task(project_id="p", title="Objective", created_by="u")
        item = await s.create_checklist_item(task_id=t["id"], text="Test item", created_by="upgraded-user")
        assert item["created_by"] == "upgraded-user"

        items = await s.list_checklist_items(task_id=t["id"])
        assert len(items) == 1
        assert items[0]["created_by"] == "upgraded-user"
    finally:
        await s.close()


@pytest.mark.asyncio
async def test_checklist_item_created_by_migration_failure(tmp_path, monkeypatch):
    """Acceptance 3: a non-duplicate ALTER failure surfaces (raises); it is NOT
    read as already-migrated. Fault-injects the ALTER statement itself so the
    failure hits exactly the migration hunk -- a coarser fault (locking the
    whole db) fails init before the migration runs and stays green even
    against a blind except-pass."""
    import sqlite3

    import aiosqlite

    db_path = tmp_path / "old_schema.db"
    await _create_old_schema_db(db_path)

    orig_execute = aiosqlite.Connection.execute

    def _failing_execute(conn_self, sql, *args, **kwargs):
        if isinstance(sql, str) and sql.lstrip().startswith(
            "ALTER TABLE task_checklist_items ADD COLUMN created_by"
        ):
            raise sqlite3.OperationalError("disk I/O error")
        return orig_execute(conn_self, sql, *args, **kwargs)

    monkeypatch.setattr(aiosqlite.Connection, "execute", _failing_execute)
    s = ProjectTaskStore(db_path)
    try:
        with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
            await s.init()
    finally:
        monkeypatch.undo()
        try:
            await s.close()
        except Exception:
            pass


async def _create_old_schema_db(db_path):
    """Helper to create a database with the pre-change schema (without created_by column)."""
    import aiosqlite
    async with aiosqlite.connect(str(db_path)) as db:
        await db.execute("""
            CREATE TABLE task_checklist_items (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                text TEXT NOT NULL DEFAULT '',
                done INTEGER NOT NULL DEFAULT 0,
                verified INTEGER NOT NULL DEFAULT 0,
                reported INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
        """)
        await db.commit()


@pytest.mark.asyncio
async def test_archive_nonexistent_item_raises_value_error(store):
    """Defect 2: archiving a missing checklist item should raise a clean
    ValueError, not a TypeError from indexing None.
    """
    with pytest.raises(ValueError, match="not found"):
        await store.archive_checklist_item(item_id="cki-nonexistent")


# ── close_task ownership guard ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_close_by_claimer_passes(store):
    """Claim holder can close their own claimed card."""
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.claim_task(t["id"], claimer_id="agent-1")
    ok = await store.close_task(t["id"], closed_by="agent-1", reason="done")
    assert ok is True
    again = await store.get_task(t["id"])
    assert again["status"] == "closed"
    assert again["closed_by"] == "agent-1"


@pytest.mark.asyncio
async def test_close_by_stranger_rejected(store):
    """A non-claimer cannot close a claimed card (ownership guard)."""
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.claim_task(t["id"], claimer_id="agent-1")
    ok = await store.close_task(t["id"], closed_by="agent-2", reason="intruder")
    assert ok is False
    again = await store.get_task(t["id"])
    assert again["status"] == "claimed"
    assert again["claimed_by"] == "agent-1"


@pytest.mark.asyncio
async def test_close_by_lead_passes(store):
    """Lead/curator can force-close a card claimed by someone else."""
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.claim_task(t["id"], claimer_id="agent-1")
    ok = await store.close_task(t["id"], closed_by="lead", reason="escalation", force=True)
    assert ok is True
    again = await store.get_task(t["id"])
    assert again["status"] == "closed"
    assert again["closed_by"] == "lead"


@pytest.mark.asyncio
async def test_close_unclaimed_unchanged(store):
    """Unclaimed cards can still be closed by any authorised caller."""
    t = await store.create_task(project_id="p", title="A", created_by="u")
    ok = await store.close_task(t["id"], closed_by="reviewer", reason="stale")
    assert ok is True
    again = await store.get_task(t["id"])
    assert again["status"] == "closed"
    assert again["closed_by"] == "reviewer"


@pytest.mark.asyncio
async def test_park_task(store):
    """park_task sets status to parked and records audit."""
    t = await store.create_task(project_id="p", title="A", created_by="u")
    ok = await store.park_task(t["id"], actor="system")
    assert ok is True
    back = await store.get_task(t["id"])
    assert back["status"] == "parked"


@pytest.mark.asyncio
async def test_park_already_parked_is_noop(store):
    """park_task on an already-parked task returns False."""
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.park_task(t["id"], actor="system")
    ok = await store.park_task(t["id"], actor="system")
    assert ok is False


@pytest.mark.asyncio
async def test_park_closed_task_is_noop(store):
    """park_task on a closed task returns False."""
    t = await store.create_task(project_id="p", title="A", created_by="u")
    await store.close_task(t["id"], closed_by="u")
    ok = await store.park_task(t["id"], actor="system")
    assert ok is False


@pytest.mark.asyncio
async def test_create_task_retries_on_id_collision(store, monkeypatch):
    """new_id collision must be retried, not surfaced as IntegrityError.

    tsk-jn37rt note: create_task now also allocates a ``task_events`` id, so
    the collision fake is scoped to ``tsk`` ids only -- otherwise the event
    id would consume the collision budget and the retry assertion would go
    vacuous (the event insert would absorb the collision).
    """
    import tinyagentos.projects.task_store as task_store_mod

    real_new_id = task_store_mod.new_id
    call_count = 0
    duplicate_id = "tsk-collision"
    fresh_id = "tsk-fresh"

    def fake_new_id(prefix):
        nonlocal call_count
        if prefix != "tsk":
            return real_new_id(prefix)
        call_count += 1
        if call_count <= 2:
            return duplicate_id
        return fresh_id

    monkeypatch.setattr(task_store_mod, "new_id", fake_new_id)

    t1 = await store.create_task(project_id="p", title="T1", created_by="u")
    assert t1["id"] == duplicate_id

    t2 = await store.create_task(project_id="p", title="T2", created_by="u")
    assert t2["id"] == fresh_id
    assert call_count == 3


# ---------------------------------------------------------------------------
# tsk-yh36f7 (S2 producer side): a task mutation must surface on the OS-level
# event bus as a projects.task.changed frame carrying project_id, scoped to the
# project owner's channel. Before this the task store only talked to the
# per-project ProjectEventBroker, so /api/os/events never saw task changes.
# ---------------------------------------------------------------------------

from tinyagentos.events.bus import EventBus  # noqa: E402


class _OwnerProjectStore:
    """Minimal project store: get_project returns owner user_id (entitlement key)."""

    def __init__(self, owners: dict):
        self._owners = owners

    async def get_project(self, project_id: str):
        owner = self._owners.get(project_id)
        if owner is None:
            return None
        return {"id": project_id, "user_id": owner}


@pytest_asyncio.fixture
async def store_with_bus(tmp_path):
    bus = EventBus()
    owners = _OwnerProjectStore({"prj-owner": "user-owner"})
    s = ProjectTaskStore(
        tmp_path / "tasks.db", broker=ProjectEventBroker(), project_store=owners,
        event_bus=bus,
    )
    await s.init()
    yield s, bus
    await s.close()


@pytest.mark.asyncio
async def test_task_mutation_publishes_os_event_with_project_id(store_with_bus):
    """A created task emits projects.task.changed with project_id on the owner channel."""
    store, bus = store_with_bus
    q = await bus.subscribe("user:user-owner")

    task = await store.create_task(
        project_id="prj-owner", title="Live window", created_by="user-owner",
    )

    # Drain whatever the broker/tx produced; the OS frame must arrive on the bus.
    ev = None
    for _ in range(20):
        try:
            candidate = q.get_nowait()
        except asyncio.QueueEmpty:
            break
        if candidate.kind == "projects.task.changed":
            ev = candidate
            break
    assert ev is not None, "no projects.task.changed frame reached the owner channel"
    assert ev.payload.get("project_id") == "prj-owner"
    assert ev.payload.get("task_id") == task["id"]
    # The frame must NOT carry the task payload (S2 spec: kind + id only).
    assert "task" not in ev.payload
    assert ev.targets == ["user:user-owner"]


@pytest.mark.asyncio
async def test_task_mutation_not_published_to_other_users_channel(store_with_bus):
    """Entitlement: a non-owner's channel must NOT receive the frame."""
    store, bus = store_with_bus
    intruder_q = await bus.subscribe("user:user-intruder")

    await store.create_task(
        project_id="prj-owner", title="Private", created_by="user-owner",
    )

    kinds = []
    for _ in range(10):
        try:
            kinds.append(intruder_q.get_nowait().kind)
        except asyncio.QueueEmpty:
            break
    assert "projects.task.changed" not in kinds


@pytest.mark.asyncio
async def test_no_event_bus_no_frame_but_broker_still_works(tmp_path):
    """Without an event_bus the mutation still reaches the per-project broker."""
    broker = ProjectEventBroker()
    s = ProjectTaskStore(tmp_path / "tasks.db", broker=broker)
    await s.init()
    q = await broker.subscribe("prj-x")
    await s.create_task(project_id="prj-x", title="T", created_by="u")
    got = [q.get_nowait().kind for _ in range(5) if not q.empty()]
    assert any(k.startswith("task.") for k in got)
    await s.close()
