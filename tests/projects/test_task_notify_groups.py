"""Who gets an entry when agents claim and close tasks, and how it counts up."""
import asyncio

import pytest
import pytest_asyncio

from tinyagentos.notifications import NotificationStore
from tinyagentos.projects.events import ProjectEventBroker
from tinyagentos.projects.task_notify import notify_task_event
from tinyagentos.projects.task_store import ProjectTaskStore


class _OwnerProjectStore:
    def __init__(self, owners: dict):
        self._owners = owners

    async def get_project(self, project_id: str):
        owner = self._owners.get(project_id)
        if owner is None:
            return None
        return {"id": project_id, "user_id": owner}


class _FakeAuth:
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
    def __init__(self, agent_ids: set):
        self._ids = agent_ids

    async def get(self, canonical_id: str):
        if canonical_id in self._ids:
            return {"canonical_id": canonical_id, "handle": canonical_id}
        return None


class _Config:
    def __init__(self, agents):
        self.agents = agents


class _RecordingWebhook:
    def __init__(self):
        self.calls = []

    async def notify(self, title, message, level):
        self.calls.append((title, message, level))


@pytest_asyncio.fixture
async def wired(tmp_path):
    notif = NotificationStore(tmp_path / "notifications.db")
    await notif.init()
    owners = _OwnerProjectStore({"prj-owner": "user-owner"})
    auth = _FakeAuth([
        {"id": "user-owner", "is_admin": False, "username": "owner"},
        {"id": "user-admin", "is_admin": True, "username": "admin"},
    ])
    registry = _FakeRegistry({"agent-canonical"})
    config = _Config([{"name": "grok-name", "registry_canonical_id": "agent-canonical"}])
    s = ProjectTaskStore(
        tmp_path / "tasks.db",
        broker=ProjectEventBroker(),
        project_store=owners,
        notifications=notif,
        agent_registry=registry,
        auth=auth,
        get_config=lambda: s.current_config,
    )
    s.current_config = config
    await s.init()
    yield s, notif
    await s.close()
    await notif.close()


async def _claimed(notif, user="user-owner"):
    return [r for r in await notif.list(user_id=user) if r["source"] == "task.claimed"]


@pytest.mark.asyncio
async def test_configured_agent_name_actor_writes_bell_row(wired):
    store, notif = wired
    task = await store.create_task(project_id="prj-owner", title="T1", created_by="agent-canonical")
    assert await store.claim_task(task["id"], "grok-name") is True
    rows = await _claimed(notif)
    assert len(rows) == 1
    assert "@grok-name" in rows[0]["message"] or "grok-name" in rows[0]["message"]


@pytest.mark.asyncio
async def test_an_agent_added_after_the_start_counts_as_an_agent(wired):
    store, notif = wired
    # Settings puts a new object in place of the old one
    store.current_config = _Config([{"name": "new-one", "registry_canonical_id": "agent-canonical"}])
    task = await store.create_task(project_id="prj-owner", title="T1", created_by="agent-canonical")
    assert await store.claim_task(task["id"], "new-one") is True
    assert len(await _claimed(notif)) == 1


@pytest.mark.asyncio
async def test_unknown_name_actor_does_not_write_bell_row(wired):
    store, notif = wired
    task = await store.create_task(project_id="prj-owner", title="T2", created_by="agent-canonical")
    assert await store.claim_task(task["id"], "not-an-agent") is True
    assert await _claimed(notif) == []


@pytest.mark.asyncio
async def test_two_events_at_once_make_one_row_per_person(wired):
    store, notif = wired
    real_add = notif.add

    async def slow_add(*args, **kwargs):
        await asyncio.sleep(0.05)  # long enough for the second event to look for an open group
        return await real_add(*args, **kwargs)

    notif.add = slow_add
    groups: dict = {}

    async def claimed(task_id):
        await notify_task_event(
            notif, kind="task.claimed", payload={"id": task_id, "claimed_by": "agent-canonical"},
            project_id="prj-owner", title=task_id, label_state=store._label_state, groups=groups,
        )

    await asyncio.gather(claimed("a"), claimed("b"))
    for user in ("user-owner", "user-admin"):
        rows = await _claimed(notif, user)
        assert len(rows) == 1
        assert "2 tasks" in rows[0]["message"]


@pytest.mark.asyncio
async def test_unmuted_recipient_gets_row_on_later_grouped_event(wired):
    store, notif = wired
    await notif.set_event_pref("user-owner", "task.claimed", muted=True)
    t1 = await store.create_task(project_id="prj-owner", title="A", created_by="agent-canonical")
    assert await store.claim_task(t1["id"], "agent-canonical") is True
    assert await _claimed(notif, "user-owner") == []
    assert len(await _claimed(notif, "user-admin")) == 1

    await notif.set_event_pref("user-owner", "task.claimed", muted=False)
    t2 = await store.create_task(project_id="prj-owner", title="B", created_by="agent-canonical")
    assert await store.close_task(t1["id"], "agent-canonical") is True
    assert await store.claim_task(t2["id"], "agent-canonical") is True
    owner_rows = await _claimed(notif, "user-owner")
    assert len(owner_rows) == 1
    assert "2 tasks" in owner_rows[0]["message"] or "B" in owner_rows[0]["message"]


@pytest.mark.asyncio
async def test_muted_after_first_event_does_not_update_row(wired):
    store, notif = wired
    t1 = await store.create_task(project_id="prj-owner", title="A", created_by="agent-canonical")
    assert await store.claim_task(t1["id"], "agent-canonical") is True
    row = (await _claimed(notif, "user-owner"))[0]
    await notif.mark_read(row["id"], user_id="user-owner")
    await notif.set_event_pref("user-owner", "task.claimed", muted=True)
    t2 = await store.create_task(project_id="prj-owner", title="B", created_by="agent-canonical")
    assert await store.close_task(t1["id"], "agent-canonical") is True
    assert await store.claim_task(t2["id"], "agent-canonical") is True
    owner_rows = await _claimed(notif, "user-owner")
    assert len(owner_rows) == 1
    # should remain read and not updated to 2 tasks
    assert owner_rows[0]["read"] is True
    assert "2 tasks" not in owner_rows[0]["message"]


@pytest.mark.asyncio
async def test_notification_title_lookup_failure_does_not_break_mutation(tmp_path):
    notif = NotificationStore(tmp_path / "notifications2.db")
    await notif.init()
    owners = _OwnerProjectStore({"prj-owner": "user-owner"})
    auth = _FakeAuth([{"id": "user-owner", "is_admin": False, "username": "owner"}])
    registry = _FakeRegistry({"agent-canonical"})
    s = ProjectTaskStore(
        tmp_path / "tasks2.db",
        broker=ProjectEventBroker(),
        project_store=owners,
        notifications=notif,
        agent_registry=registry,
        auth=auth,
    )
    await s.init()
    task = await s.create_task(project_id="prj-owner", title="T1", created_by="agent-canonical")
    real_get = s.get_task

    async def flaky(task_id):
        if task_id == task["id"]:
            flaky.calls += 1
            # allow reads during claim/close internals; fail on notification prep read
            if flaky.calls >= 2:
                raise RuntimeError("db read failed")
        return await real_get(task_id)

    flaky.calls = 0
    s.get_task = flaky  # type: ignore[assignment]
    ok = await s.claim_task(task["id"], "agent-canonical")
    assert ok is True
    s.get_task = real_get  # type: ignore[assignment]
    claimed = await s.get_task(task["id"])
    assert claimed["status"] == "claimed"
    await s.close()
    await notif.close()


async def _two_claims(store):
    """Two claims of one agent within a minute; the test goes on in between."""
    first = await store.create_task(project_id="prj-owner", title="A", created_by="agent-canonical")
    second = await store.create_task(project_id="prj-owner", title="B", created_by="agent-canonical")
    assert await store.claim_task(first["id"], "agent-canonical") is True
    yield
    assert await store.close_task(first["id"], "agent-canonical") is True
    assert await store.claim_task(second["id"], "agent-canonical") is True
    yield


@pytest.mark.asyncio
async def test_linked_controllers_get_the_counted_up_entry(wired):
    store, notif = wired
    sent = []

    async def on_add(row):
        sent.append(row)

    notif.set_mirror_hooks(on_add=on_add, on_state=None)
    claims = _two_claims(store)
    await anext(claims)
    await anext(claims)
    mine = [r for r in sent if r["source"] == "task.claimed" and r["user_id"] == "user-owner"]
    assert [r["data"]["rev"] for r in mine] == [1, 2]
    assert mine[0]["id"] == mine[1]["id"]
    assert "2 tasks" in mine[1]["message"]


@pytest.mark.asyncio
async def test_counting_up_leaves_a_message_of_another_controller_alone(wired):
    store, notif = wired
    claims = _two_claims(store)
    await anext(claims)
    own = (await _claimed(notif))[0]
    # another controller numbers its messages itself, so the same number can come twice
    other = await notif.add_mirrored(
        origin_did="peer-1", origin_id=str(own["id"]), title="Backup", message="Backup done", user_id="user-owner",
    )
    await anext(claims)
    assert (await notif.get(own["id"]))["message"].startswith("2 tasks")
    assert (await notif.get(other))["message"] == "Backup done"


@pytest.mark.asyncio
async def test_an_archived_entry_is_followed_by_a_new_one(wired):
    store, notif = wired
    claims = _two_claims(store)
    await anext(claims)
    old = (await _claimed(notif))[0]
    await notif.archive(old["id"], user_id="user-owner")
    await anext(claims)
    rows = [r for r in await _claimed(notif) if r["id"] != old["id"]]
    assert len(rows) == 1 and rows[0]["read"] is False


@pytest.mark.asyncio
async def test_only_a_newer_version_changes_a_mirrored_copy(wired):
    _store, notif = wired

    async def receive(message, rev):
        return await notif.add_mirrored(
            origin_did="peer-1", origin_id="7", title="Task claimed", message=message,
            source="task.claimed", data={"rev": rev}, user_id="user-owner",
        )

    copy = await receive("claimed 'A'", 1)
    await notif.mark_read(copy, user_id="user-owner")
    assert await receive("claimed 'A'", 1) == copy  # delivered twice
    assert (await notif.get(copy))["read"] is True

    assert await receive("2 tasks claimed", 2) == copy
    assert (await notif.get(copy))["read"] is False
    await receive("claimed 'A'", 1)  # late
    assert (await notif.get(copy))["message"] == "2 tasks claimed"


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["read", "dismissed"])
async def test_read_before_the_words_of_that_version_arrive(wired, state):
    _store, notif = wired

    async def receive(rev):
        return await notif.add_mirrored(
            origin_did="peer-1", origin_id="7", title="Task claimed", message=f"{rev} tasks claimed",
            source="task.claimed", data={"rev": rev}, user_id="user-owner",
        )

    copy = await receive(1)
    await notif.apply_mirrored_state(
        origin_did="peer-1", origin_id="7", state=state, rev=3, user_id="user-owner", local_did="me",
    )
    for rev in (2, 3):
        await receive(rev)
        row = await notif.get(copy)
        assert (row["message"], row["read"]) == (f"{rev} tasks claimed", True)
        shown = [r["id"] for r in await notif.list(user_id="user-owner")]
        assert (copy in shown) is (state == "read")
    await receive(4)  # not seen by anybody yet
    assert (await notif.get(copy))["read"] is False
    assert copy in [r["id"] for r in await notif.list(user_id="user-owner")]


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["read", "dismissed"])
async def test_what_was_read_elsewhere_counts_only_for_that_version(wired, state):
    _store, notif = wired
    row_id = await notif.add(title="Task claimed", message="2 tasks", source="task.claimed", data={"rev": 2}, user_id="user-owner")

    async def report(rev):
        _state, changed = await notif.apply_mirrored_state(
            origin_did="me", origin_id=str(row_id), state=state, rev=rev, user_id="user-owner", local_did="me",
        )
        return changed

    assert await report(1) == 0
    assert (await notif.get(row_id))["read"] is False
    assert await report(2) == 1
