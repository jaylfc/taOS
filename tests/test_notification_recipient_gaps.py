"""A notice about one agent also finds a person when the usual way fails.

The owner's account can be gone, the owner lookup can break, and another person
can use the same short name for an agent of their own.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import tinyagentos.disk_quota as dq
import tinyagentos.restart_orchestrator as ro
from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.containers.backend import ContainerInfo
from tinyagentos.knowledge_ingest import IngestPipeline
from tinyagentos.notification_recipient import UNKNOWN_PERSON, owner_for_agent, person_of_request
from tinyagentos.notifications import NotificationStore
from tinyagentos.routes.agent_import import _notify_failure
from tinyagentos.tools.notify_tools import execute_notify_user

ADMIN = {"id": "admin-1", "is_admin": True}
MEMBER = {"id": "member-1", "is_admin": False}


def _auth(*users):
    return SimpleNamespace(list_users=lambda: list(users))


async def _registry(tmp_path):
    registry = AgentRegistryStore(tmp_path / "agent_registry.db")
    await registry.init()
    return registry


async def _register(registry, name, owner):
    rec = await registry.register(
        framework="claude-code", display_name=name, user_id=owner, origin="taos-deployed",
    )
    return rec["canonical_id"]


@pytest.mark.asyncio
async def test_rename_of_an_agent_whose_account_is_gone_reaches_the_admin(client):
    app = client._transport.app
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    cid = await _register(registry, "left-behind", "account-that-is-gone")
    resp = await client.patch(f"/api/agents/registry/{cid}", json={"display_name": "new-name"})
    assert resp.status_code == 200, resp.text
    admin_id = app.state.auth.find_user("admin")["id"]
    rows = await app.state.notifications.list(limit=100, source="agent_registry")
    assert [r["user_id"] for r in rows if r["title"] == "Agent renamed"] == [admin_id]


@pytest.mark.asyncio
async def test_owner_whose_account_is_gone_is_replaced_by_the_admin(tmp_path):
    registry = await _registry(tmp_path)
    cid = await _register(registry, "left-behind", "account-that-is-gone")
    config = SimpleNamespace(agents=[
        {"name": "left-behind", "registry_canonical_id": cid},
        {"name": "stamped", "user_id": "account-that-is-gone"},
    ])
    try:
        for name in ("left-behind", "stamped"):
            got = await owner_for_agent(name, config=config, registry=registry, auth=_auth(MEMBER, ADMIN))
            assert got == "admin-1", name
    finally:
        await registry.close()


@pytest.mark.asyncio
async def test_accounts_without_an_admin_mark_never_mean_everyone():
    assert await owner_for_agent("nobodys", auth=_auth(MEMBER)) == "member-1"


@pytest.mark.asyncio
async def test_a_broken_owner_lookup_does_not_stop_the_shutdown(tmp_path, monkeypatch):
    registry = SimpleNamespace(get=AsyncMock(side_effect=OSError("disk I/O error")))
    notifications = SimpleNamespace(add=AsyncMock())
    agent = {"name": "slow", "registry_canonical_id": "slow-1"}
    state = SimpleNamespace(
        config=SimpleNamespace(agents=[agent]), notifications=notifications, data_dir=tmp_path,
        agent_registry=registry, auth=_auth(ADMIN),
    )
    orchestrator = ro.RestartOrchestrator(state)
    monkeypatch.setattr(orchestrator, "_prepare_agent", AsyncMock(side_effect=asyncio.TimeoutError()))
    report = await orchestrator.prepare("all", "stop")
    assert "slow" in json.dumps(report)
    row = [c.kwargs for c in notifications.add.await_args_list if "timed out" in c.kwargs["title"]]
    assert [r["user_id"] for r in row] == ["admin-1"]


@pytest.mark.asyncio
async def test_knowledge_notice_ignores_another_persons_agent_of_the_same_name(tmp_path):
    registry = await _registry(tmp_path)
    await _register(registry, "reader", "member-1")
    mine = await _register(registry, "My reader", "admin-1")
    config = SimpleNamespace(agents=[{"name": "reader", "registry_canonical_id": mine}])
    store = MagicMock()
    store.get_item = AsyncMock(return_value={})
    store.subscribers_for_categories = AsyncMock(
        return_value=[{"agent_name": "reader", "category": "Tech", "auto_ingest": False}]
    )
    notifications = SimpleNamespace(emit_event=AsyncMock())
    pipeline = IngestPipeline(
        store=store, http_client=MagicMock(), notifications=notifications, category_engine=MagicMock(),
        config=config, registry=registry, auth=_auth(ADMIN, MEMBER),
    )
    try:
        await pipeline._notify("item-1", "A story", ["Tech"])
    finally:
        await registry.close()
    notifications.emit_event.assert_awaited_once()
    store.get_item.assert_awaited_once_with("item-1")
    assert notifications.emit_event.await_args.kwargs["title"] == "New knowledge item for reader: A story"
    assert notifications.emit_event.await_args.kwargs["user_id"] == "admin-1"


@pytest.mark.asyncio
async def test_the_app_hands_its_agent_list_to_the_knowledge_notices(client):
    app = client._transport.app
    assert app.state.ingest_pipeline._config is app.state.config


@pytest.mark.asyncio
@pytest.mark.parametrize("owner, accounts, expected", [
    ("member-1", json.dumps({"users": [ADMIN, MEMBER]}), "member-1"),
    ("account-that-is-gone", json.dumps({"users": [ADMIN, MEMBER]}), "admin-1"),
    ("member-1", "{ this file is broken", "member-1"),
    ("", "{ this file is broken", UNKNOWN_PERSON),
    ("member-1", "{}", "member-1"),
    ("", "{}", UNKNOWN_PERSON),
    ("", json.dumps({"users": None}), UNKNOWN_PERSON),
    ("", json.dumps({"users": [None]}), UNKNOWN_PERSON),
    ("", json.dumps({"users": [{"username": "no id"}]}), UNKNOWN_PERSON),
])
async def test_the_scan_command_names_the_owner(tmp_path, monkeypatch, owner, accounts, expected):
    registry = await _registry(tmp_path)
    cid = await _register(registry, "full", owner)
    await registry.close()
    (tmp_path / ".auth_user.json").write_text(accounts)
    config = SimpleNamespace(agents=[{"name": "full", "registry_canonical_id": cid}])
    backend = MagicMock()
    backend.list_containers = AsyncMock(return_value=[
        ContainerInfo(name="taos-agent-full", status="Running", ip=None, memory_mb=0, cpu_cores=0)
    ])
    monkeypatch.setattr(dq, "_default_data_dir", lambda: tmp_path)
    monkeypatch.setattr("tinyagentos.config.load_config", lambda path: config)
    monkeypatch.setattr("tinyagentos.config.save_config", lambda config, path: None)
    monkeypatch.setattr("tinyagentos.containers.backend.get_backend", lambda: backend)
    monkeypatch.setattr(dq.DiskQuotaMonitor, "_sample_usage", AsyncMock(return_value=39.0))
    await dq._cli_scan()
    store = NotificationStore(tmp_path / "notifications.db")
    await store.init()
    try:
        rows = await store.list(limit=10, source="disk_quota")
    finally:
        await store.close()
    assert [r["user_id"] for r in rows] == [expected]


def _unreadable():
    raise OSError("accounts cannot be read")


@pytest.mark.asyncio
async def test_unreadable_accounts_never_mean_everyone():
    broken = SimpleNamespace(list_users=_unreadable)
    assert await owner_for_agent("nobodys", auth=broken) == UNKNOWN_PERSON
    config = SimpleNamespace(agents=[{"name": "mine", "user_id": "member-1"}])
    assert await owner_for_agent("mine", config=config, auth=broken) == "member-1"


@pytest.mark.asyncio
async def test_a_name_that_is_the_full_id_finds_its_owner(tmp_path):
    registry = await _registry(tmp_path)
    try:
        cid = await _register(registry, "reader", "member-1")
        assert await owner_for_agent(cid, registry=registry, auth=_auth(ADMIN, MEMBER)) == "member-1"
    finally:
        await registry.close()


@pytest.mark.asyncio
async def test_a_second_agent_that_appears_during_the_lookup_is_never_picked():
    rows = [{"user_id": "member-1"}]

    class Registry:
        async def get(self, name):
            return None

        get_by_handle = get

        async def _then_an_older_one_appears(self, answer):
            if len(rows) == 1:
                rows.insert(0, {"user_id": "member-2"})
            return answer

        async def get_by_slug(self, name):
            return await self._then_an_older_one_appears(rows[0])

        async def count_by_slug(self, name):
            return await self._then_an_older_one_appears(len(rows))

    other = {"id": "member-2", "is_admin": False}
    got = await owner_for_agent("alpha", registry=Registry(), auth=_auth(ADMIN, MEMBER, other))
    assert got == "admin-1"


@pytest.mark.asyncio
@pytest.mark.parametrize("user_id, expected", [("member-1", "member-1"), ("account-that-is-gone", "admin-1")])
async def test_a_request_of_a_removed_account_reaches_the_admin(user_id, expected):
    notifications = SimpleNamespace(add=AsyncMock())
    request = SimpleNamespace(
        state=SimpleNamespace(user_id=user_id),
        app=SimpleNamespace(state=SimpleNamespace(notifications=notifications, auth=_auth(ADMIN, MEMBER))),
    )
    assert person_of_request(request) == expected
    await _notify_failure(request, "reader", "broken archive")
    await execute_notify_user({"message": "done"}, request)
    assert [c.kwargs["user_id"] for c in notifications.add.await_args_list] == [expected, expected]
