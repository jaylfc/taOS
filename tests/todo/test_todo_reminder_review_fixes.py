"""Review-fix tests for the reminder job (PR #5184, CodeRabbit round).

Covers the two backend review findings:
- notifications.py add(): DND must be re-checked after the awaited webhook
  and before the live fan-out, the second read must never raise after the
  row is committed, and a failure falls back to the first answer.
- reminder dedupe: the key must carry a per-item generation that advances
  only when remind_at really changes, so clearing a reminder and setting
  the same time again delivers a second notification while retries and
  same-value edits do not.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos.notifications import NotificationStore
from tinyagentos.todo.reminder_runner import run_due_reminders_once
from tinyagentos.todo.todo_store import TodoStore

U1 = "user-alice"


@pytest_asyncio.fixture
async def env(tmp_path):
    """Fresh TodoStore + NotificationStore wired into a minimal app_state."""
    todo_db = tmp_path / "todo.db"
    notif_db = tmp_path / "notifications.db"
    todo_store = TodoStore(todo_db)
    notif_store = NotificationStore(notif_db)
    await todo_store.init()
    await notif_store.init()
    state = SimpleNamespace(todo_store=todo_store, notifications=notif_store)
    yield state, todo_db, notif_db
    await todo_store.close()
    await notif_store.close()


# ---------------------------------------------------------------- thread 3: DND re-check


@pytest.mark.asyncio
async def test_dnd_activated_during_webhook_blocks_live_delivery(env):
    """DND turned on while the webhook is awaited suppresses the live fan-out.

    The row is already committed, so it must still be stored and the row id
    returned; only the toast/web-push delivery is suppressed.
    """
    state, _todo_db, _notif_db = env
    store = state.notifications

    live_rows = []

    async def _capture(row):
        live_rows.append(row)

    async def _webhook(title, message, level):
        # DND activates while the webhook round-trip is in flight.
        await store.set_dnd(U1, enabled=True, start="00:00", end="00:00")

    store.set_event_emitter(_capture)
    store.set_webhook_notifier(SimpleNamespace(notify=_webhook))

    row_id = await store.add(
        title="Deploy done",
        message="Shipped",
        source="todo",
        user_id=U1,
    )

    assert row_id is not None
    assert live_rows == []
    # The row is stored regardless of the delivery decision.
    notifs = await store.list(user_id=U1)
    assert len(notifs) == 1
    assert notifs[0]["id"] == row_id


@pytest.mark.asyncio
async def test_post_commit_dnd_read_failure_falls_back_to_first_answer(
    env, caplog
):
    """A failing second DND read is logged and the first answer is used.

    add() must never raise after the row is committed: the notification is
    stored and the first (pre-insert) delivery decision stands.
    """
    state, _todo_db, _notif_db = env
    store = state.notifications

    live_rows = []

    async def _capture(row):
        live_rows.append(row)

    async def _webhook(title, message, level):
        pass

    store.set_event_emitter(_capture)
    store.set_webhook_notifier(SimpleNamespace(notify=_webhook))

    real_dnd_active = store.dnd_active
    calls = {"n": 0}

    async def flaky_dnd(user_id, now=None):
        calls["n"] += 1
        if calls["n"] == 1:
            # First (pre-insert) read: DND off, delivery allowed.
            return False
        # Second (post-webhook) read: the store read fails.
        raise RuntimeError("dnd read exploded")

    store.dnd_active = flaky_dnd
    try:
        with caplog.at_level(logging.WARNING, logger="tinyagentos.notifications"):
            row_id = await store.add(
                title="Still delivered",
                message="First answer stands",
                source="todo",
                user_id=U1,
            )
    finally:
        store.dnd_active = real_dnd_active

    assert row_id is not None
    assert calls["n"] == 2
    # First answer (deliver) is used after the second read failed.
    assert len(live_rows) == 1
    assert live_rows[0]["id"] == row_id
    # The failure is logged, never raised out of add().
    assert "DND" in caplog.text or "dnd" in caplog.text.lower()


# ---------------------------------------------------------------- thread 4: remind_gen dedupe


@pytest.mark.asyncio
async def test_remind_gen_advances_only_when_remind_at_changes(env):
    """remind_gen bumps on a real change, stays put on retries and same-value edits."""
    state, _todo_db, _notif_db = env
    t0 = 1_800_000_000.0
    doc = await state.todo_store.create_list(U1, "Gen")
    item = await state.todo_store.add_item(
        doc["id"], "Gen task", author=U1, remind_at=t0
    )
    assert item["remind_gen"] == 0

    # Same-value edit does not advance the generation.
    updated = await state.todo_store.patch_item(item["id"], remind_at=t0)
    assert updated["remind_gen"] == 0

    # Real change advances it.
    updated = await state.todo_store.patch_item(item["id"], remind_at=t0 + 60.0)
    assert updated["remind_gen"] == 1

    # Another real change advances it again.
    updated = await state.todo_store.patch_item(item["id"], remind_at=t0 + 120.0)
    assert updated["remind_gen"] == 2

    # Clearing the reminder also advances the generation (NULL is a change).
    updated = await state.todo_store.patch_item(item["id"], remind_at=None)
    assert updated["remind_gen"] == 3
    assert updated["remind_at"] is None


@pytest.mark.asyncio
async def test_clearing_and_resetting_same_time_delivers_again(env):
    """Clear a reminder, set the same time again: a second notification fires.

    The remind_at-only dedupe key blocked this: the os_client_id idempotency
    returned the stale row. The generation in the key unblocks it.
    """
    state, _todo_db, _notif_db = env
    t0 = 1_800_000_000.0
    doc = await state.todo_store.create_list(U1, "Re-arm")
    item = await state.todo_store.add_item(
        doc["id"], "Water plants", author=U1, remind_at=t0
    )

    # First delivery.
    assert await run_due_reminders_once(state, now=t0) == 1
    notifs = await state.notifications.list(user_id=U1)
    assert len(notifs) == 1

    # Clear the reminder, then set the SAME time again.
    await state.todo_store.patch_item(item["id"], remind_at=None)
    await state.todo_store.patch_item(item["id"], remind_at=t0)

    # The re-armed reminder fires a second notification.
    assert await run_due_reminders_once(state, now=t0 + 1.0) == 1
    notifs = await state.notifications.list(user_id=U1)
    assert len(notifs) == 2

    # And it does not fire a third time for the same schedule.
    assert await run_due_reminders_once(state, now=t0 + 60.0) == 0
    notifs = await state.notifications.list(user_id=U1)
    assert len(notifs) == 2


@pytest.mark.asyncio
async def test_remind_gen_migration_on_existing_database(tmp_path):
    """A legacy todo.db gains remind_gen in the same transaction as the rest.

    The legacy database has neither reminded_at nor claimed_at nor remind_gen.
    After init() all three exist, past reminders are stamped, and the
    clear-and-reset-same-time flow delivers a second notification.
    """
    import aiosqlite

    db_path = tmp_path / "legacy_gen.db"
    async with aiosqlite.connect(db_path) as db:
        await db.executescript(
            """
            CREATE TABLE todo_lists (
                id TEXT PRIMARY KEY, owner_user_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
                migrated_from TEXT, migration_complete INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL, updated_at REAL NOT NULL, archived_at REAL
            );
            CREATE TABLE todo_items (
                id TEXT PRIMARY KEY, list_id TEXT NOT NULL REFERENCES todo_lists(id),
                text TEXT NOT NULL DEFAULT '', done INTEGER NOT NULL DEFAULT 0,
                position INTEGER NOT NULL DEFAULT 0, due_at REAL, remind_at REAL,
                author TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL
            );
            INSERT INTO todo_lists VALUES ('tl-old', 'user-alice', 'Legacy', NULL, 0, 100, 100, NULL);
            INSERT INTO todo_items VALUES ('ti-old', 'tl-old', 'Old task', 0, 0, NULL, 150.0, 'user-alice', 100, 100);
            """
        )
        await db.commit()

    todo_store = TodoStore(db_path)
    notif_store = NotificationStore(tmp_path / "notifications.db")
    await todo_store.init()
    await notif_store.init()
    try:
        # All three columns exist after the upgrade.
        async with aiosqlite.connect(db_path) as db:
            cur = await db.execute("PRAGMA table_info(todo_items)")
            cols = {row[1] for row in await cur.fetchall()}
        assert "reminded_at" in cols
        assert "claimed_at" in cols
        assert "remind_gen" in cols

        item = await todo_store.get_item("ti-old")
        assert item["remind_gen"] == 0
        assert item["reminded_at"] is not None  # past reminder stamped

        state = SimpleNamespace(todo_store=todo_store, notifications=notif_store)

        # Re-arm the legacy item at its own time and fire.
        await todo_store.patch_item("ti-old", remind_at=None)
        await todo_store.patch_item("ti-old", remind_at=150.0)
        assert await run_due_reminders_once(state, now=1_800_000_000.0) == 1

        # Clear and set the same time again: a second notification fires.
        await todo_store.patch_item("ti-old", remind_at=None)
        await todo_store.patch_item("ti-old", remind_at=150.0)
        assert await run_due_reminders_once(state, now=1_800_000_001.0) == 1
        notifs = await notif_store.list(user_id=U1)
        assert len(notifs) == 2
    finally:
        await todo_store.close()
        await notif_store.close()
