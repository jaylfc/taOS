"""tsk-76z7rt round 6: the store layer owns task notifications (lead ruling
17646, option b).

The notification path is reshaped so that:

* the audience is the project's owner + admins, one row per person, never a
  broadcast;
* a webhook posts ONCE per event for EVERY actor (a hand actor included), via
  the new ``NotificationStore.post_webhook``;
* a bell row is written ONLY when an agent did it, and several agent events on
  the same task within a minute collapse into one row;
* a muted first recipient no longer loses the webhook (the fault of today:
  ``emit_event`` returns early on a mute and the webhook, which rode the first
  row, never fired).

These tests are RED on the round-5 head: the webhook is lost when the first
audience member muted, hand actors get a bell row they should not, and there is
no ``post_webhook`` seam to post a webhook without a row.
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


class _FakeAuth:
    """Minimal auth: list_users returns the given admins."""

    def __init__(self, admins: list):
        self._admins = admins

    def list_users(self):
        return self._admins

    def get_user_by_id(self, user_id: str):
        for u in self._admins:
            if u.get("id") == user_id:
                return u
        return None


class _FakeRegistry:
    """Minimal agent registry: get returns a record for registered ids only."""

    def __init__(self, agent_ids: set):
        self._ids = agent_ids

    async def get(self, canonical_id: str):
        if canonical_id in self._ids:
            return {"canonical_id": canonical_id, "handle": canonical_id}
        return None


class _RecordingWebhook:
    def __init__(self):
        self.calls: list[tuple] = []

    async def notify(self, title, message, level):
        self.calls.append((title, message, level))


@pytest_asyncio.fixture
async def wired(tmp_path):
    """A task store with a real NotificationStore, owner + one admin audience."""
    notif = NotificationStore(tmp_path / "notifications.db")
    await notif.init()
    owners = _OwnerProjectStore({"prj-owner": "user-owner"})
    auth = _FakeAuth([
        {"id": "user-owner", "is_admin": False, "username": "owner"},
        {"id": "user-admin", "is_admin": True, "username": "admin"},
    ])
    registry = _FakeRegistry({"agent-grok"})
    s = ProjectTaskStore(
        tmp_path / "tasks.db",
        broker=ProjectEventBroker(),
        project_store=owners,
        notifications=notif,
        agent_registry=registry,
        auth=auth,
    )
    await s.init()
    yield s, notif
    await s.close()
    await notif.close()


@pytest.mark.asyncio
async def test_muted_first_recipient_still_gets_the_webhook(wired):
    """RED on dev: today the webhook rides the first row, and emit_event
    returns early when the first audience member muted, so the webhook is
    lost. The webhook must post once per event for every actor, mute or not."""
    store, notif = wired
    # Mute the FIRST audience member (the owner) for task.claimed.
    await notif.set_event_pref("user-owner", "task.claimed", muted=True)
    webhook = _RecordingWebhook()
    notif.set_webhook_notifier(webhook)

    task = await store.create_task(
        project_id="prj-owner", title="Bug: login fails", created_by="agent-grok",
    )
    assert await store.claim_task(task["id"], "agent-grok") is True

    assert len(webhook.calls) >= 1, \
        "the webhook was lost: a muted first recipient must not swallow it"


@pytest.mark.asyncio
async def test_hand_actor_gets_webhook_but_no_row(wired):
    """A hand actor (not in the agent registry): one webhook, no bell row."""
    store, notif = wired
    webhook = _RecordingWebhook()
    notif.set_webhook_notifier(webhook)

    task = await store.create_task(
        project_id="prj-owner", title="Manual", created_by="user-owner",
    )
    assert await store.claim_task(task["id"], "user-owner") is True

    assert len(webhook.calls) >= 1, "a hand actor must still post the webhook"
    rows = [r for r in await notif.list(user_id="user-owner")
            if r["source"] in ("task.claimed", "task")]
    assert rows == [], "a hand actor must not write a bell row"


@pytest.mark.asyncio
async def test_agent_gets_webhook_and_one_row_per_person(wired):
    """An agent actor: one webhook, one bell row per audience member."""
    store, notif = wired
    webhook = _RecordingWebhook()
    notif.set_webhook_notifier(webhook)

    task = await store.create_task(
        project_id="prj-owner", title="Agent work", created_by="agent-grok",
    )
    assert await store.claim_task(task["id"], "agent-grok") is True

    assert len(webhook.calls) == 1, "exactly one webhook per event"
    owner_rows = [r for r in await notif.list(user_id="user-owner")
                  if r["source"] == "task.claimed"]
    admin_rows = [r for r in await notif.list(user_id="user-admin")
                  if r["source"] == "task.claimed"]
    assert len(owner_rows) == 1, "the owner gets one row"
    assert len(admin_rows) == 1, "the admin gets one row"


@pytest.mark.asyncio
async def test_grouped_agent_events_collapse_into_one_row(wired):
    """Several agent events on the same project within a minute: one webhook
    per event, and the bell rows collapse into one (updated in place)."""
    store, notif = wired
    webhook = _RecordingWebhook()
    notif.set_webhook_notifier(webhook)

    # Two tasks on the same project, claimed in quick succession.
    task_a = await store.create_task(
        project_id="prj-owner", title="Task A", created_by="agent-grok",
    )
    assert await store.claim_task(task_a["id"], "agent-grok") is True
    assert await store.close_task(task_a["id"], "agent-grok") is True

    task_b = await store.create_task(
        project_id="prj-owner", title="Task B", created_by="agent-grok",
    )
    assert await store.claim_task(task_b["id"], "agent-grok") is True

    # Three webhook posts: claim A, close A, claim B (one per event).
    assert len(webhook.calls) == 3, "one webhook per event"

    # The two claims on prj-owner within 60s collapse into ONE row per person.
    owner_claimed = [r for r in await notif.list(user_id="user-owner")
                     if r["source"] == "task.claimed"]
    admin_claimed = [r for r in await notif.list(user_id="user-admin")
                     if r["source"] == "task.claimed"]
    assert len(owner_claimed) == 1, \
        f"two claims on the same project should group into one row, got {len(owner_claimed)}"
    assert len(admin_claimed) == 1, \
        f"two claims on the same project should group into one row, got {len(admin_claimed)}"

    # The grouped row's message reflects the count.
    assert "2 tasks" in owner_claimed[0]["message"], \
        f"grouped message should say '2 tasks', got: {owner_claimed[0]['message']}"


async def _claimed(notif, user="user-owner"):
    return [r for r in await notif.list(user_id=user) if r["source"] == "task.claimed"]


@pytest.mark.asyncio
async def test_the_same_task_claimed_twice_is_one_task(wired):
    store, notif = wired
    task = await store.create_task(project_id="prj-owner", title="Task A", created_by="agent-grok")
    assert await store.claim_task(task["id"], "agent-grok")
    assert await store.release_task(task["id"], "agent-grok")
    assert await store.claim_task(task["id"], "agent-grok")
    row, = await _claimed(notif)
    assert "'Task A'" in row["message"] and "2 tasks" not in row["message"]


@pytest.mark.asyncio
async def test_an_entry_that_grows_is_unread_again(wired):
    store, notif = wired
    a = await store.create_task(project_id="prj-owner", title="A", created_by="agent-grok")
    b = await store.create_task(project_id="prj-owner", title="B", created_by="agent-grok")
    assert await store.claim_task(a["id"], "agent-grok")
    row, = await _claimed(notif)
    await notif.mark_read(row["id"], user_id="user-owner")
    assert (await _claimed(notif))[0]["read"]
    assert await store.close_task(a["id"], "agent-grok")  # an agent holds one task at a time
    assert await store.claim_task(b["id"], "agent-grok")
    assert not (await _claimed(notif))[0]["read"]


@pytest.mark.asyncio
async def test_a_quiet_sync_sends_nothing_and_ends(wired):
    from tinyagentos.github_sync import sync_issues_to_board
    from tinyagentos.projects import task_notify

    store, notif = wired
    webhook = _RecordingWebhook()
    notif.set_webhook_notifier(webhook)
    issues = [{"number": n, "title": f"I{n}", "state": "closed"} for n in range(20)]
    with task_notify.quiet():
        assert (await sync_issues_to_board(store, "prj-owner", issues))["closed"] == 20
    assert webhook.calls == []
    task = await store.create_task(project_id="prj-owner", title="A", created_by="agent-grok")
    assert await store.claim_task(task["id"], "agent-grok")
    assert len(webhook.calls) == 1
