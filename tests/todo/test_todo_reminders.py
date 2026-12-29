"""Tests for To do reminder job and persistence (tsk-lqs6ev)."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
import pytest_asyncio

from tinyagentos.notifications import NotificationStore
from tinyagentos.todo.reminder_runner import run_due_reminders_once
from tinyagentos.todo.todo_store import TodoStore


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


@pytest.mark.asyncio
async def test_reminder_fires_once_for_owner_and_survives_restart(env):
    state, todo_db, _notif_db = env
    now = 1_800_000_000.0
    doc = await state.todo_store.create_list("user-alice", "Errands")
    item = await state.todo_store.add_item(
        doc["id"], "Call the dentist", author="user-alice", remind_at=now - 5.0
    )

    # First sweep sends one notification to the list owner.
    sent = await run_due_reminders_once(state, now=now)
    assert sent == 1

    notifs = await state.notifications.list(user_id="user-alice", unread_only=True)
    assert len(notifs) == 1
    assert notifs[0]["source"] == "todo"
    assert notifs[0]["user_id"] == "user-alice"
    assert "Call the dentist" in notifs[0]["message"]
    assert notifs[0]["data"]["item_id"] == item["id"]
    assert notifs[0]["data"]["list_id"] == doc["id"]

    # Another user does not receive the owner's reminder.
    bob_notifs = await state.notifications.list(user_id="user-bob", unread_only=True)
    assert bob_notifs == []

    # Second sweep in the same process does not re-send.
    assert await run_due_reminders_once(state, now=now + 60.0) == 0

    # Simulate a server restart by closing and re-opening TodoStore on the same DB.
    await state.todo_store.close()
    reopened = TodoStore(todo_db)
    await reopened.init()
    state.todo_store = reopened

    assert await run_due_reminders_once(state, now=now + 120.0) == 0
    notifs_after = await state.notifications.list(user_id="user-alice", unread_only=True)
    assert len(notifs_after) == 1


@pytest.mark.asyncio
async def test_late_reminder_after_downtime_fires_once(env):
    state, todo_db, _notif_db = env
    scheduled = 1_800_000_000.0
    doc = await state.todo_store.create_list("user-alice", "Home")
    await state.todo_store.add_item(
        doc["id"], "Take bins out", author="user-alice", remind_at=scheduled
    )

    # Simulate downtime: close before remind_at, reopen 3 hours later.
    await state.todo_store.close()
    reopened = TodoStore(todo_db)
    await reopened.init()
    state.todo_store = reopened

    after_downtime = scheduled + 3 * 3600.0
    assert await run_due_reminders_once(state, now=after_downtime) == 1
    assert await run_due_reminders_once(state, now=after_downtime + 60.0) == 0

    notifs = await state.notifications.list(user_id="user-alice", unread_only=True)
    assert len(notifs) == 1
    assert "Take bins out" in notifs[0]["message"]


@pytest.mark.asyncio
async def test_editing_remind_at_rearms_reminder(env):
    state, _todo_db, _notif_db = env
    t0 = 1_800_000_000.0
    doc = await state.todo_store.create_list("user-alice", "Work")
    item = await state.todo_store.add_item(
        doc["id"], "Send invoice", author="user-alice", remind_at=t0 - 10.0
    )

    assert await run_due_reminders_once(state, now=t0) == 1
    assert await run_due_reminders_once(state, now=t0 + 10.0) == 0

    # Editing remind_at to a future time re-arms the reminder.
    t_new = t0 + 600.0
    updated = await state.todo_store.patch_item(item["id"], remind_at=t_new)
    assert updated["reminded_at"] is None

    # Not due yet before t_new.
    assert await run_due_reminders_once(state, now=t_new - 1.0) == 0
    # Fires once when t_new arrives.
    assert await run_due_reminders_once(state, now=t_new + 1.0) == 1
    assert await run_due_reminders_once(state, now=t_new + 60.0) == 0

    notifs = await state.notifications.list(user_id="user-alice")
    assert len(notifs) == 2


@pytest.mark.asyncio
async def test_ticked_and_archived_items_stay_silent(env):
    state, _todo_db, _notif_db = env
    now = 1_800_000_000.0

    # Ticked (done) item in an active list.
    active = await state.todo_store.create_list("user-alice", "Active")
    done_item = await state.todo_store.add_item(
        active["id"], "Already finished", author="user-alice", remind_at=now - 30.0
    )
    await state.todo_store.patch_item(done_item["id"], done=True)

    # Open item in an archived list.
    archived = await state.todo_store.create_list("user-alice", "Old list")
    await state.todo_store.add_item(
        archived["id"], "Archived task", author="user-alice", remind_at=now - 30.0
    )
    await state.todo_store.archive_list(archived["id"])

    # Future item not yet due.
    await state.todo_store.add_item(
        active["id"], "Future task", author="user-alice", remind_at=now + 3600.0
    )

    assert await run_due_reminders_once(state, now=now) == 0
    notifs = await state.notifications.list(user_id="user-alice")
    assert notifs == []


@pytest.mark.asyncio
async def test_dismissing_once_clears_across_devices(env):
    state, _todo_db, _notif_db = env
    now = 1_800_000_000.0
    doc = await state.todo_store.create_list("user-alice", "Sync")
    await state.todo_store.add_item(
        doc["id"], "Check oven", author="user-alice", remind_at=now - 1.0
    )

    assert await run_due_reminders_once(state, now=now) == 1

    # Device A fetches unread notifications and marks it read.
    device_a_unread = await state.notifications.list(
        user_id="user-alice", unread_only=True
    )
    assert len(device_a_unread) == 1
    notif_id = device_a_unread[0]["id"]
    await state.notifications.mark_read(notif_id, user_id="user-alice")

    # Device B sees zero unread notifications for the owner.
    device_b_unread = await state.notifications.list(
        user_id="user-alice", unread_only=True
    )
    assert device_b_unread == []


@pytest.mark.asyncio
async def test_existing_db_migrates_reminded_at_column(tmp_path):
    """A pre-existing todo.db without reminded_at upgrades cleanly in _post_init."""
    import aiosqlite

    db_path = tmp_path / "legacy_todo.db"
    async with aiosqlite.connect(db_path) as db:
        await db.executescript(
            """
            CREATE TABLE todo_lists (
                id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                migrated_from TEXT,
                migration_complete INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                archived_at REAL
            );
            CREATE TABLE todo_items (
                id TEXT PRIMARY KEY,
                list_id TEXT NOT NULL REFERENCES todo_lists(id),
                text TEXT NOT NULL DEFAULT '',
                done INTEGER NOT NULL DEFAULT 0,
                position INTEGER NOT NULL DEFAULT 0,
                due_at REAL,
                remind_at REAL,
                author TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            INSERT INTO todo_lists VALUES ('tl-old', 'user-alice', 'Legacy', NULL, 0, 100, 100, NULL);
            INSERT INTO todo_items VALUES ('ti-past', 'tl-old', 'Already past', 0, 0, NULL, 150.0, 'user-alice', 100, 100);
            INSERT INTO todo_items VALUES ('ti-future', 'tl-old', 'Still future', 0, 1, NULL, 9999999999.0, 'user-alice', 100, 100);
            """
        )
        await db.commit()

    store = TodoStore(db_path)
    await store.init()
    try:
        # Past reminder stamped on upgrade so first start does not spam old reminders.
        due_now = await store.list_due_reminders(time.time())
        assert due_now == []
        past_item = await store.get_item("ti-past")
        assert past_item["reminded_at"] is not None

        # Future reminder remains un-reminded and still fires when its time arrives.
        future_item = await store.get_item("ti-future")
        assert future_item["reminded_at"] is None
        due_future = await store.list_due_reminders(10000000000.0)
        assert [i["id"] for i in due_future] == ["ti-future"]
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_failed_notification_gives_claim_back_for_retry(env):
    state, _todo_db, _notif_db = env
    now = 1_800_000_000.0
    doc = await state.todo_store.create_list("user-alice", "Retry")
    item = await state.todo_store.add_item(
        doc["id"], "Take medicine", author="user-alice", remind_at=now - 5.0
    )

    real_add = state.notifications.add
    boom = True

    async def flaky_add(*args, **kwargs):
        nonlocal boom
        if boom:
            boom = False
            raise RuntimeError("transient notification failure")
        return await real_add(*args, **kwargs)

    state.notifications.add = flaky_add

    # First sweep fails during notifications.add -> claim must be released.
    assert await run_due_reminders_once(state, now=now) == 0
    after_fail = await state.todo_store.get_item(item["id"])
    assert after_fail["reminded_at"] is None

    # Next sweep succeeds and delivers once.
    assert await run_due_reminders_once(state, now=now + 30.0) == 1
    notifs = await state.notifications.list(user_id="user-alice", unread_only=True)
    assert len(notifs) == 1
    assert "Take medicine" in notifs[0]["message"]


@pytest.mark.asyncio
async def test_patch_item_same_remind_at_does_not_rearm(env):
    state, _todo_db, _notif_db = env
    t0 = 1_800_000_000.0
    doc = await state.todo_store.create_list("user-alice", "Idempotent")
    item = await state.todo_store.add_item(
        doc["id"], "Water plants", author="user-alice", remind_at=t0 - 10.0
    )

    assert await run_due_reminders_once(state, now=t0) == 1

    # Client sends back the whole item with the unchanged remind_at value.
    updated = await state.todo_store.patch_item(
        item["id"], text="Water plants (updated)", remind_at=t0 - 10.0
    )
    assert updated["reminded_at"] is not None
    assert await run_due_reminders_once(state, now=t0 + 60.0) == 0
    notifs = await state.notifications.list(user_id="user-alice")
    assert len(notifs) == 1


@pytest.mark.asyncio
async def test_cancelled_delivery_stays_recoverable_and_idempotent(env):
    import asyncio

    state, _todo_db, _notif_db = env
    t0 = 1_800_000_000.0
    doc = await state.todo_store.create_list("user-alice", "Cancel")
    item = await state.todo_store.add_item(
        doc["id"], "Check flight", author="user-alice", remind_at=t0 - 5.0
    )

    real_add = state.notifications.add

    async def cancel_mid_add(*args, **kwargs):
        raise asyncio.CancelledError

    state.notifications.add = cancel_mid_add
    with pytest.raises(asyncio.CancelledError):
        await run_due_reminders_once(state, now=t0)

    # Claim is held (reminded_at is still NULL), so within 5 min it is not re-claimed,
    # and after the 5 min lease expires it is recovered and delivered once.
    row = await state.todo_store.get_item(item["id"])
    assert row["reminded_at"] is None
    assert row["claimed_at"] == t0

    state.notifications.add = real_add
    assert await run_due_reminders_once(state, now=t0 + 60.0) == 0
    assert await run_due_reminders_once(state, now=t0 + 301.0) == 1

    # Even if notifications.add is called again with the same idempotency key
    # the runner builds (item id + remind_at + remind_gen), only 1 row exists.
    key = (
        f"todo-reminder:{item['id']}:{item['remind_at']}"
        f":{row.get('remind_gen', 0)}"
    )
    await state.notifications.add(
        title="Dup", message="Dup", source="todo", user_id="user-alice", os_client_id=key
    )
    notifs = await state.notifications.list(user_id="user-alice")
    assert len(notifs) == 1


@pytest.mark.asyncio
async def test_claim_rejects_archived_list(env):
    state, _todo_db, _notif_db = env
    now = 1_800_000_000.0
    doc = await state.todo_store.create_list("user-alice", "ArchiveRace")
    item = await state.todo_store.add_item(
        doc["id"], "Old errand", author="user-alice", remind_at=now - 5.0
    )
    await state.todo_store.archive_list(doc["id"])
    assert await state.todo_store.claim_reminder(item["id"], item["remind_at"], now) is False


@pytest.mark.asyncio
async def test_upgrade_rolls_back_on_interruption_between_alter_and_backfill(tmp_path):
    """If upgrade fails after ALTER TABLE before backfill commits, both roll back."""
    import aiosqlite

    db_path = tmp_path / "rollback_todo.db"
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
            INSERT INTO todo_lists VALUES ('tl-1', 'user-alice', 'Legacy', NULL, 0, 100, 100, NULL);
            INSERT INTO todo_items VALUES ('ti-1', 'tl-1', 'Old task', 0, 0, NULL, 150.0, 'user-alice', 100, 100);
            """
        )
        await db.commit()

    class _InterruptStore(TodoStore):
        async def _backfill_reminded_at(self, now: float) -> None:
            raise RuntimeError("simulated crash during backfill")

    broken = _InterruptStore(db_path)
    with pytest.raises(RuntimeError, match="simulated crash"):
        await broken.init()
    await broken.close()

    # On next boot, normal TodoStore must still see the column absent and run the backfill.
    recovered = TodoStore(db_path)
    await recovered.init()
    try:
        assert await recovered.list_due_reminders(time.time()) == []
        item = await recovered.get_item("ti-1")
        assert item["reminded_at"] is not None
    finally:
        await recovered.close()


@pytest.mark.asyncio
async def test_a_reminder_set_again_during_delivery_is_still_delivered(env):
    """Cleared and set to the same time while the old one is on its way: that is a new reminder."""
    state, _todo_db, _notif_db = env
    t0 = 1_800_000_000.0
    doc = await state.todo_store.create_list("user-alice", "Again")
    item = await state.todo_store.add_item(
        doc["id"], "Call mum", author="user-alice", remind_at=t0 - 5.0
    )
    real_add = state.notifications.add

    async def set_again_meanwhile(*args, **kwargs):
        state.notifications.add = real_add
        result = await real_add(*args, **kwargs)
        await state.todo_store.patch_item(item["id"], remind_at=None)
        await state.todo_store.patch_item(item["id"], remind_at=t0 - 5.0)
        return result

    state.notifications.add = set_again_meanwhile
    assert await run_due_reminders_once(state, now=t0) == 1
    assert (await state.todo_store.get_item(item["id"]))["reminded_at"] is None
    assert await run_due_reminders_once(state, now=t0 + 30.0) == 1
    assert await run_due_reminders_once(state, now=t0 + 60.0) == 0
    assert len(await state.notifications.list(user_id="user-alice")) == 2
