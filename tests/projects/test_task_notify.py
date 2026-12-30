"""tsk-76z7rt: task lifecycle notifications, shaped by the round-6 rulings.

The store layer owns this notification path (lead ruling 17641/17646). The
behaviour contract lives in test_task_notify_round6.py; this file keeps the two
entitlement/best-effort invariants that file does not cover:

* an unowned project notifies nobody (never a broadcast);
* with no notification store wired, a task mutation still succeeds.

The old round-1 expectations (a single source ``"task"``, and ``created``
notifying) are gone on purpose: 17629 rules that only ``claimed`` and ``closed``
notify, and 17641 keeps the sources ``task.claimed``/``task.closed`` so the
per-person mute works unchanged.
"""

import pytest
import pytest_asyncio

from tinyagentos.notifications import NotificationStore
from tinyagentos.projects.events import ProjectEventBroker
from tinyagentos.projects.task_store import ProjectTaskStore


class _OwnerProjectStore:
    """Minimal project store: get_project returns the owner user_id."""

    def __init__(self, owners: dict):
        self._owners = owners

    async def get_project(self, project_id: str):
        owner = self._owners.get(project_id)
        if owner is None:
            return None
        return {"id": project_id, "user_id": owner}


class _FakeRegistry:
    """Minimal agent registry: get returns a record for registered ids only."""

    def __init__(self, agent_ids: set):
        self._ids = agent_ids

    async def get(self, canonical_id: str):
        if canonical_id in self._ids:
            return {"canonical_id": canonical_id, "handle": canonical_id}
        return None


@pytest_asyncio.fixture
async def wired(tmp_path):
    """A task store with a real NotificationStore, owner-scoped."""
    notif = NotificationStore(tmp_path / "notifications.db")
    await notif.init()
    owners = _OwnerProjectStore({"prj-owner": "user-owner"})
    s = ProjectTaskStore(
        tmp_path / "tasks.db",
        broker=ProjectEventBroker(),
        project_store=owners,
        notifications=notif,
        agent_registry=_FakeRegistry({"agent-grok"}),
    )
    await s.init()
    yield s, notif
    await s.close()
    await notif.close()


@pytest.mark.asyncio
async def test_claim_fires_owner_notification_with_title(wired):
    """Claiming a task fires a notification to the project owner, naming the
    task and the claimer (the card's example: "@grok claimed 'Bug: ...'")."""
    store, notif = wired
    task = await store.create_task(
        project_id="prj-owner", title="Bug: login fails", created_by="user-owner",
    )
    assert await store.claim_task(task["id"], "agent-grok") is True

    rows = [r for r in await notif.list(user_id="user-owner")
            if r["source"] == "task.claimed"]
    assert rows, "no notification fired to the project owner on claim"
    assert any("Bug: login fails" in r["message"] for r in rows), \
        "the claim notification must name the task"


@pytest.mark.asyncio
async def test_close_fires_owner_notification(wired):
    """Closing a task fires a notification to the project owner."""
    store, notif = wired
    task = await store.create_task(
        project_id="prj-owner", title="Ship it", created_by="user-owner",
    )
    await store.claim_task(task["id"], "agent-grok")
    assert await store.close_task(task["id"], "agent-grok") is True

    rows = [r for r in await notif.list(user_id="user-owner")
            if r["source"] == "task.closed"]
    assert rows, "no notification fired to the project owner on close"


@pytest.mark.asyncio
async def test_create_fires_no_notification(wired):
    """17629: only claimed and closed notify. Creating a task writes no row."""
    store, notif = wired
    await store.create_task(
        project_id="prj-owner", title="New idea", created_by="agent-grok",
    )
    rows = await notif.list(user_id="user-owner")
    assert rows == [], "creating a task must not notify (17629: no flood)"


@pytest.mark.asyncio
async def test_unowned_project_fires_no_notification(tmp_path):
    """Entitlement: a project with no owner must not notify anyone (no
    broadcast) -- mirrors the OS-event bridge's no-owner rule."""
    notif = NotificationStore(tmp_path / "notifications.db")
    await notif.init()
    s = ProjectTaskStore(
        tmp_path / "tasks.db",
        broker=ProjectEventBroker(),
        project_store=_OwnerProjectStore({}),  # no owner for any project
        notifications=notif,
        agent_registry=_FakeRegistry({"agent-grok"}),
    )
    await s.init()
    try:
        task = await s.create_task(project_id="prj-orphan", title="Orphan", created_by="u")
        assert await s.claim_task(task["id"], "agent-grok") is True
        rows = await notif.list(source="task.claimed")
        assert rows == [], "an unowned project must not notify anyone"
    finally:
        await s.close()
        await notif.close()


@pytest.mark.asyncio
async def test_no_notifier_wired_does_not_break_mutation(tmp_path):
    """Best-effort: with no notification store wired, task mutations still work
    (the notification seam must never break a committed mutation)."""
    s = ProjectTaskStore(
        tmp_path / "tasks.db",
        broker=ProjectEventBroker(),
        project_store=_OwnerProjectStore({"prj-owner": "user-owner"}),
    )
    await s.init()
    try:
        task = await s.create_task(project_id="prj-owner", title="No notifier", created_by="u")
        assert await s.claim_task(task["id"], "agent-grok") is True
    finally:
        await s.close()