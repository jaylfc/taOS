"""Actionable notifications name things, not raw ids (tsk-i7ghpa).

A notification is often the only surface a human decides from, so its text must
name the project, task, agent and user the way the reader knows them, instead
of prj-/tsk-/user ids that need a lookup the reader cannot perform.
"""
import pytest
import pytest_asyncio


@pytest_asyncio.fixture
async def registry(client):
    store = client._transport.app.state.agent_registry
    opened = store._db is None
    if opened:
        await store.init()
    yield store
    if opened:
        await store.close()


def _admin_id(client) -> str:
    return client._transport.app.state.auth.find_user("admin")["id"]


async def _project_and_task(client):
    pid = (await client.post("/api/projects", json={"name": "taOS", "slug": "taos"})).json()["id"]
    task = (await client.post(f"/api/projects/{pid}/tasks", json={"title": "Fix login"})).json()
    return pid, task


async def _messages(client, source):
    notifs = (await client.get("/api/notifications")).json()
    return [n["message"] for n in notifs if n["source"] == source]


@pytest.mark.asyncio
async def test_task_closed_names_task_project_and_agent(client, registry):
    """A task close by an AGENT names the task, the project and the agent (the
    card's example), never raw ids. The message is '{agent} closed '{title}' on
    {project}' (tsk-76z7rt round 6 reshaped the old '"title" closed by ...' form)."""
    pid, task = await _project_and_task(client)
    uid = _admin_id(client)
    agent = await registry.register(framework="claude-code", display_name="Dev", handle="@dev-lead")

    resp = await client.post(
        f"/api/projects/{pid}/tasks/{task['id']}/claim",
        json={"claimer_id": agent["canonical_id"]},
    )
    assert resp.status_code == 200, resp.text
    resp = await client.post(
        f"/api/projects/{pid}/tasks/{task['id']}/close",
        json={"closed_by": agent["canonical_id"], "reason": "done"},
    )
    assert resp.status_code == 200, resp.text

    [msg] = await _messages(client, "task.closed")
    assert msg == "@dev-lead closed 'Fix login' on taOS"
    assert task["id"] not in msg and uid not in msg and pid not in msg


@pytest.mark.asyncio
async def test_task_claimed_names_agent_by_handle(client, registry):
    """A task claim by an AGENT names the agent by its registered handle. The
    store layer resolves the actor's name through the registry, so a session
    caller claiming as an agent id is a hand actor (no row); to exercise the
    naming we drive the store directly with a registered agent actor."""
    pid, task = await _project_and_task(client)
    agent = await registry.register(framework="claude-code", display_name="Dev", handle="@dev-lead")
    store = client._transport.app.state.project_task_store

    assert await store.claim_task(task["id"], agent["canonical_id"]) is True

    [msg] = await _messages(client, "task.claimed")
    assert msg == "@dev-lead claimed 'Fix login' on taOS"


@pytest.mark.asyncio
async def test_task_reopened_writes_no_notification(client, registry):
    """17629: only claimed and closed notify. Reopening writes no row."""
    pid, task = await _project_and_task(client)
    uid = _admin_id(client)
    rec = await registry.register(framework="claude-code", display_name="Dev", handle="@dev-lead")
    store = client._transport.app.state.project_task_store
    assert await store.claim_task(task["id"], rec["canonical_id"]) is True
    assert await store.close_task(task["id"], rec["canonical_id"], reason="done") is True

    resp = await client.post(
        f"/api/projects/{pid}/tasks/{task['id']}/reopen", json={"reopened_by": uid}
    )
    assert resp.status_code == 200, resp.text

    assert await _messages(client, "task.reopened") == []


@pytest.mark.asyncio
async def test_unknown_actor_writes_no_row(client):
    """A ``claimer_id`` that is not a registered agent is a hand actor (17629
    item 1): the webhook may fire, but no bell row is written."""
    pid, task = await _project_and_task(client)

    resp = await client.post(
        f"/api/projects/{pid}/tasks/{task['id']}/claim", json={"claimer_id": "agent-1"}
    )
    assert resp.status_code == 200, resp.text

    assert await _messages(client, "task.claimed") == []


@pytest.mark.asyncio
async def test_access_request_names_the_requested_project(client, monkeypatch, tmp_path):
    from tinyagentos.agent_grants_store import AgentGrantsStore
    from tinyagentos.agent_registry_store import AgentRegistryStore, load_or_create_signing_keypair
    from tinyagentos.auth_requests_store import AuthRequestsStore

    state = client._transport.app.state
    registry = AgentRegistryStore(tmp_path / "reg.db")
    await registry.init()
    auth_store = AuthRequestsStore(tmp_path / "auth.db")
    await auth_store.init()
    grants = AgentGrantsStore(tmp_path / "grants.db")
    await grants.init()
    monkeypatch.setattr(state, "agent_registry", registry)
    monkeypatch.setattr(state, "auth_requests", auth_store)
    monkeypatch.setattr(state, "agent_grants", grants)
    monkeypatch.setattr(
        state, "agent_registry_keypair", load_or_create_signing_keypair(tmp_path / "keys")
    )
    pid, _task = await _project_and_task(client)

    resp = await client.post(
        "/api/agents/auth-requests",
        json={
            "identity_claim": "taos-dev",
            "framework": "claude-code",
            "requested_scopes": ["project_tasks"],
            "project_id": pid,
        },
    )
    assert resp.status_code == 200, resp.text
    request_id = resp.json()["request_id"]

    [notif] = [
        n for n in await state.notifications.list()
        if (n.get("data") or {}).get("request_id") == request_id
    ]
    assert notif["message"] == "taos-dev is requesting project_tasks on taOS"
    # The id still rides in data so the approval surface can preselect it.
    assert notif["data"]["project_id"] == pid

    await registry.close()
    await auth_store.close()
    await grants.close()


@pytest.mark.asyncio
async def test_decision_from_agent_names_agent_by_handle(client, registry):
    agent = await registry.register(framework="claude-code", display_name="Dev", handle="@dev-lead")

    resp = await client.post(
        "/api/decisions",
        json={"from_agent": agent["canonical_id"], "question": "Ship it?", "type": "approve_deny"},
    )
    assert resp.status_code in (200, 201), resp.text

    [msg] = await _messages(client, "decisions")
    assert msg == "@dev-lead needs a decision: Ship it?"


@pytest.mark.asyncio
async def test_invite_access_request_names_project_and_carries_its_id(client):
    import asyncio
    from types import SimpleNamespace

    from tinyagentos.routes.project_invites import _notify_pending_invite

    pid, _task = await _project_and_task(client)
    added = []

    class _Notifs:
        async def add(self, **kw):
            added.append(kw)

    app_state = client._transport.app.state
    state = SimpleNamespace(
        notifications=_Notifs(), project_store=app_state.project_store, auth=app_state.auth
    )
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    _notify_pending_invite(
        request,
        {
            "id": "ar-1",
            "identity_claim": "taos-dev",
            "framework": "claude-code",
            "requested_scopes": ["project_tasks"],
            "project_id": pid,
        },
    )
    for _ in range(50):
        if added:
            break
        await asyncio.sleep(0.01)

    [kw] = added
    assert kw["message"] == "taos-dev is requesting project_tasks on taOS"
    assert kw["data"]["project_id"] == pid
    assert kw["user_id"] == _admin_id(client)


@pytest.mark.asyncio
async def test_session_reopen_without_reopened_by_writes_no_notification(client, registry):
    """17629: reopening writes no row, with or without a reopened_by."""
    pid, task = await _project_and_task(client)
    rec = await registry.register(framework="claude-code", display_name="Dev", handle="@dev-lead")
    store = client._transport.app.state.project_task_store
    assert await store.claim_task(task["id"], rec["canonical_id"]) is True
    assert await store.close_task(task["id"], rec["canonical_id"], reason="done") is True

    resp = await client.post(f"/api/projects/{pid}/tasks/{task['id']}/reopen")
    assert resp.status_code == 200, resp.text

    assert await _messages(client, "task.reopened") == []


# tsk-g7w4yu: a notification that names a project or task must reach only the
# users allowed to see that project, never every user as a broadcast.


async def _visible_to(client, user_id, source):
    store = client._transport.app.state.notifications
    return [n["message"] for n in await store.list(user_id=user_id) if n["source"] == source]


@pytest.mark.asyncio
async def test_task_event_names_reach_only_the_project_audience(client, registry):
    """An AGENT close reaches the project's audience (owner + admins), never a
    broadcast. Here the only audience member is the session admin."""
    pid, task = await _project_and_task(client)
    uid = _admin_id(client)
    agent = await registry.register(framework="claude-code", display_name="Dev", handle="@dev-lead")
    store = client._transport.app.state.project_task_store

    assert await store.claim_task(task["id"], agent["canonical_id"]) is True
    assert await store.close_task(task["id"], agent["canonical_id"], reason="done") is True

    assert await _visible_to(client, uid, "task.closed") == [
        "@dev-lead closed 'Fix login' on taOS"
    ]
    assert await _visible_to(client, "someone-else", "task.closed") == []


@pytest.mark.asyncio
async def test_access_request_project_name_reaches_only_admins(client, monkeypatch, tmp_path):
    from tinyagentos.agent_grants_store import AgentGrantsStore
    from tinyagentos.agent_registry_store import AgentRegistryStore, load_or_create_signing_keypair
    from tinyagentos.auth_requests_store import AuthRequestsStore

    state = client._transport.app.state
    registry = AgentRegistryStore(tmp_path / "reg.db")
    await registry.init()
    auth_store = AuthRequestsStore(tmp_path / "auth.db")
    await auth_store.init()
    grants = AgentGrantsStore(tmp_path / "grants.db")
    await grants.init()
    monkeypatch.setattr(state, "agent_registry", registry)
    monkeypatch.setattr(state, "auth_requests", auth_store)
    monkeypatch.setattr(state, "agent_grants", grants)
    monkeypatch.setattr(
        state, "agent_registry_keypair", load_or_create_signing_keypair(tmp_path / "keys")
    )
    pid, _task = await _project_and_task(client)

    resp = await client.post(
        "/api/agents/auth-requests",
        json={
            "identity_claim": "taos-dev",
            "framework": "claude-code",
            "requested_scopes": ["project_tasks"],
            "project_id": pid,
        },
    )
    assert resp.status_code == 200, resp.text

    assert await _visible_to(client, _admin_id(client), "auth_requests") == [
        "taos-dev is requesting project_tasks on taOS"
    ]
    assert await _visible_to(client, "someone-else", "auth_requests") == []

    await registry.close()
    await auth_store.close()
    await grants.close()


@pytest.mark.asyncio
async def test_invite_access_request_project_name_reaches_only_admins(client):
    import asyncio
    from types import SimpleNamespace

    from tinyagentos.routes.project_invites import _notify_pending_invite

    pid, _task = await _project_and_task(client)
    uid = _admin_id(client)
    request = SimpleNamespace(app=client._transport.app)
    _notify_pending_invite(
        request,
        {
            "id": "ar-2",
            "identity_claim": "taos-dev",
            "framework": "claude-code",
            "requested_scopes": ["project_tasks"],
            "project_id": pid,
        },
    )
    for _ in range(50):
        if await _visible_to(client, uid, "auth_requests"):
            break
        await asyncio.sleep(0.01)

    assert await _visible_to(client, uid, "auth_requests") == [
        "taos-dev is requesting project_tasks on taOS"
    ]
    assert await _visible_to(client, "someone-else", "auth_requests") == []


@pytest.mark.asyncio
async def test_failed_task_notification_does_not_fail_the_committed_change(client, registry, monkeypatch):
    """Best-effort: a notification failure must never turn a committed task
    mutation into an error (17641 item 2). The failure is injected into the
    row-write path the store layer actually uses."""
    pid, task = await _project_and_task(client)
    store = client._transport.app.state.notifications
    agent = await registry.register(framework="claude-code", display_name="Dev", handle="@dev-lead")

    async def _boom(*args, **kwargs):
        raise RuntimeError("notification db unavailable")

    monkeypatch.setattr(store, "add", _boom)

    task_store = client._transport.app.state.project_task_store
    assert await task_store.claim_task(task["id"], agent["canonical_id"]) is True


@pytest.mark.asyncio
async def test_access_request_reaches_each_admin_but_webhooks_once(client, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from tinyagentos.routes.project_invites import _notify_pending_invite

    app_state = client._transport.app.state
    store = app_state.notifications
    posted = []

    class _Webhook:
        async def notify(self, title, message, level):
            posted.append(message)

    monkeypatch.setattr(store, "_webhook_notifier", _Webhook())

    class _Auth:
        def list_users(self):
            return [{"id": "admin-a", "is_admin": True}, {"id": "admin-b", "is_admin": True}]

    pid, _task = await _project_and_task(client)
    state = SimpleNamespace(
        notifications=store, project_store=app_state.project_store, auth=_Auth()
    )
    _notify_pending_invite(
        SimpleNamespace(app=SimpleNamespace(state=state)),
        {
            "id": "ar-3",
            "identity_claim": "taos-dev",
            "framework": "claude-code",
            "requested_scopes": ["project_tasks"],
            "project_id": pid,
        },
    )
    for _ in range(50):
        if await _visible_to(client, "admin-b", "auth_requests"):
            break
        await asyncio.sleep(0.01)

    assert await _visible_to(client, "admin-a", "auth_requests") == [
        "taos-dev is requesting project_tasks on taOS"
    ]
    assert await _visible_to(client, "admin-b", "auth_requests") == [
        "taos-dev is requesting project_tasks on taOS"
    ]
    assert posted == ["taos-dev is requesting project_tasks on taOS"]
