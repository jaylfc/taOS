"""Notices about one person's agent or permission go to that person only.

Before this fix, several callers described ONE person's agent (a rename, a
permission question, a failed deploy, an agent's own notice, a paused agent, a
disk quota, a restart timeout, a knowledge item) but called ``add()`` /
``emit_event()`` with no ``user_id``. A row without a recipient is a broadcast:
it lands in every account's bell and, on a phone, only when its source is a
notice for everyone (``is_for_everyone`` in PR #5063). These tests pin that the
row is scoped to the owner.

Two people are used throughout: the ``client`` fixture's admin and an invited
member. Each test calls the REAL route or function, not the helper alone.
"""
from __future__ import annotations

import asyncio
import types
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.containers.backend import ContainerInfo
from tinyagentos.disk_quota import DiskQuotaMonitor
from tinyagentos.knowledge_ingest import IngestPipeline
from tinyagentos.scheduler.failure_handler import WorkerUnavailableError, handle_call

import tinyagentos.restart_orchestrator as ro
from taos_test_csrf import csrf_event_hooks


async def _member(app) -> dict:
    """Invite + complete a non-admin member; returns the user record."""
    auth_mgr = app.state.auth
    existing = auth_mgr.find_user("member")
    if existing:
        return existing
    code = auth_mgr.add_user_invite("member", "admin")
    auth_mgr.complete_invite("member", code, "Test Member", "", "memberpass1234")
    return auth_mgr.find_user("member")


def _member_client(app, member):
    token = app.state.auth.create_session(user_id=member["id"], long_lived=True)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    )


async def _rows(app, source):
    return await app.state.notifications.list(limit=100, source=source)


async def _register_owned(app, display_name, owner_id, canonical=None, origin="taos-deployed"):
    """Register an agent owned by *owner_id*; optionally a config entry pointing at it."""
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    rec = await registry.register(
        framework="claude-code", display_name=display_name, user_id=owner_id,
        origin=origin, allow_reserved=True,
    )
    cid = rec["canonical_id"]
    if rec.get("status") != "active":
        await registry.set_status(cid, "active")
    if canonical is not None:
        app.state.config.agents.append(
            {"name": canonical, "registry_canonical_id": cid, "paused": False}
        )
    return rec


# ---------------------------------------------------------------------------
# 1. rename (case 1): reaches only the owner of the registry entry.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rename_reaches_only_owner(client):
    app = client._transport.app
    member = await _member(app)
    rec = await _register_owned(app, "rename-agent", member["id"])
    resp = await client.patch(
        f"/api/agents/registry/{rec['canonical_id']}", json={"display_name": "renamed-agent"}
    )
    assert resp.status_code == 200, resp.text
    rows = await _rows(app, "agent_registry")
    hits = [n for n in rows if n["title"] == "Agent renamed"]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == member["id"], "rename notification was broadcast to every user"


# ---------------------------------------------------------------------------
# 2. permission question (case 2): reaches only the person it is asked of.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_permission_question_reaches_only_asked_person(client):
    app = client._transport.app
    member = await _member(app)
    member_client = _member_client(app, member)
    try:
        resp = await member_client.post(
            "/api/apps/demo-app/request-consent", json={"capabilities": ["app.llm"]}
        )
        assert resp.status_code == 200, resp.text
    finally:
        await member_client.aclose()
    rows = await _rows(app, "decisions")
    hits = [n for n in rows if n["title"] == "Permission needed"]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == member["id"], "permission notice was broadcast to every user"


# ---------------------------------------------------------------------------
# 3. failed deploy (case 4): reaches only the person who asked.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_failed_deploy_reaches_only_asker(client, app, monkeypatch):
    async def fake_deploy(req):
        return {"success": False, "name": req.name, "error": "boom"}

    monkeypatch.setattr("tinyagentos.deployer.deploy_agent", fake_deploy)

    class _FakeCatalog:
        def all_models(self, capability=None):
            return [{"name": "test-model", "id": "test-model"}]

    app.state.backend_catalog = _FakeCatalog()
    app.state.cluster_manager._workers.clear()
    resp = await client.post(
        "/api/agents/deploy",
        json={"name": "deploy-fail", "framework": "none", "model": "test-model"},
    )
    assert resp.status_code == 200, resp.text
    await asyncio.sleep(0.3)
    admin_id = app.state.auth.find_user("admin")["id"]
    rows = await _rows(app, "agents.deploy")
    hits = [n for n in rows if n["title"].startswith("Deploy failed")]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == admin_id, "failed deploy was broadcast to every user"


# ---------------------------------------------------------------------------
# 4. an agent's own notice (case 5): reaches the owner of the calling agent.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_agents_own_notice_reaches_owner(client, app):
    member = await _member(app)
    rec = await _register_owned(app, "notice-agent", member["id"], canonical="notice-agent")
    priv, _pub = app.state.agent_registry_keypair
    token = mint_registry_token(rec["canonical_id"], priv, user_id=member["id"], framework="claude-code")
    if app.state.skills._db is None:
        await app.state.skills.init()
    await app.state.skills.assign_skill("notice-agent", "notify_user", None)
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as ac:
        resp = await ac.post(
            "/api/skill-exec/notify_user/call", json={"args": {"message": "Build finished"}}
        )
    assert resp.status_code == 200, resp.text
    rows = await _rows(app, "agent")
    hits = [n for n in rows if n["title"] == "Agent update"]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == member["id"], "an agent's own notice was broadcast to every user"


# ---------------------------------------------------------------------------
# 5. broker access request (case 3): reaches the install owner (first admin).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_access_request_reaches_admin(client):
    app = client._transport.app
    admin_id = app.state.auth.find_user("admin")["id"]
    resp = await client.post(
        "/api/broker/request", json={"provider_id": "exa", "agent_identity": "some-agent"}
    )
    assert resp.status_code == 200, resp.text
    rows = await _rows(app, "broker")
    hits = [n for n in rows if n["title"] == "Agent access request"]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == admin_id, "access request was broadcast to every user"


# ---------------------------------------------------------------------------
# 6. agent without an owner (case 6 helper): reaches the first admin.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_paused_agent_without_owner_reaches_first_admin(client):
    app = client._transport.app
    admin_id = app.state.auth.find_user("admin")["id"]
    config = types.SimpleNamespace(agents=[{"name": "orphan-agent", "paused": False}])
    notif_store = app.state.notifications
    cluster = MagicMock()
    cluster.get_worker.return_value = None

    async def _fail():
        raise ConnectionError("down")

    with pytest.raises(WorkerUnavailableError):
        await handle_call(
            "orphan-agent", _fail, [], "fallback", cluster, notif_store, config,
            primary_worker="w1", grace_secs=0, auth=app.state.auth,
        )
    rows = await _rows(app, "agent.paused")
    hits = [n for n in rows if "paused" in (n.get("title") or "")]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == admin_id, "paused notice for an ownerless agent was broadcast"


# ---------------------------------------------------------------------------
# 7. install without accounts (case 6 helper): the row still arrives (broadcast).
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_install_without_accounts_still_gets_the_row(client):
    app = client._transport.app
    auth = MagicMock()
    auth.list_users.return_value = []  # no accounts at all
    config = types.SimpleNamespace(agents=[{"name": "solo-agent", "paused": False}])
    notif_store = app.state.notifications
    cluster = MagicMock()
    cluster.get_worker.return_value = None

    async def _fail():
        raise ConnectionError("down")

    with pytest.raises(WorkerUnavailableError):
        await handle_call(
            "solo-agent", _fail, [], "fallback", cluster, notif_store, config,
            primary_worker="w1", grace_secs=0, auth=auth,
        )
    rows = await _rows(app, "agent.paused")
    hits = [n for n in rows if "paused" in (n.get("title") or "")]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] is None, "an install with no accounts must still see its notices"


# ---------------------------------------------------------------------------
# 8. a machine row still reaches both (control): broadcast is preserved.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_machine_row_still_reaches_both(client):
    app = client._transport.app
    member = await _member(app)
    # A machine row is added directly to the store with no recipient (the
    # "leave alone" class: rows about machines / the whole system).
    await app.state.notifications.add(
        title="taOS update installed", message="Update applied", level="info", source="system.update"
    )
    admin_id = app.state.auth.find_user("admin")["id"]
    admin_rows = await app.state.notifications.list(limit=100, user_id=admin_id)
    member_rows = await app.state.notifications.list(limit=100, user_id=member["id"])
    assert any(n["title"] == "taOS update installed" for n in admin_rows)
    assert any(n["title"] == "taOS update installed" for n in member_rows)


# ---------------------------------------------------------------------------
# 9. paused agent (case 6): reaches the owner of that agent.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_paused_agent_reaches_its_owner(client):
    app = client._transport.app
    member = await _member(app)
    await _register_owned(app, "pause-me", member["id"], canonical="pause-me")
    config = app.state.config
    notif_store = app.state.notifications
    cluster = MagicMock()
    cluster.get_worker.return_value = None

    async def _fail():
        raise ConnectionError("down")

    with pytest.raises(WorkerUnavailableError):
        await handle_call(
            "pause-me", _fail, [], "fallback", cluster, notif_store, config,
            primary_worker="w1", grace_secs=0,
            registry=app.state.agent_registry, auth=app.state.auth,
        )
    rows = await _rows(app, "agent.paused")
    hits = [n for n in rows if "pause-me" in (n.get("title") or "")]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == member["id"], "paused notice was broadcast to every user"


# ---------------------------------------------------------------------------
# 10. disk quota (case 6): reaches the owner of that agent.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_disk_quota_reaches_owner(client):
    app = client._transport.app
    member = await _member(app)
    await _register_owned(app, "disk-agent", member["id"], canonical="disk-agent")
    config = app.state.config
    notif_store = app.state.notifications
    backend = MagicMock()
    backend.list_containers = AsyncMock(
        return_value=[ContainerInfo(name="taos-agent-disk-agent", status="Running", ip=None, memory_mb=0, cpu_cores=0)]
    )
    monitor = DiskQuotaMonitor(config, backend, notif_store, registry=app.state.agent_registry, auth=app.state.auth)
    with pytest.MonkeyPatch().context() as mp:
        mp.setattr(monitor, "_sample_usage", AsyncMock(return_value=35.0))
        await monitor.scan_all()
    rows = await _rows(app, "disk_quota")
    hits = [n for n in rows if "disk-agent" in (n.get("title") or "")]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == member["id"], "disk quota notice was broadcast to every user"


# ---------------------------------------------------------------------------
# 11. restart timeout (case 6): reaches the owner of that agent.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_restart_timeout_reaches_owner(client):
    app = client._transport.app
    member = await _member(app)
    await _register_owned(app, "slow-agent", member["id"], canonical="slow-agent")
    state = app.state
    orch = ro.RestartOrchestrator(state)

    async def timeout_prepare(*args, **kwargs):
        raise asyncio.TimeoutError()

    mp = pytest.MonkeyPatch()
    mp.setattr(orch, "_prepare_agent", timeout_prepare)
    try:
        await orch.prepare("all", "stop")
    finally:
        mp.undo()
    rows = await _rows(app, "system.lifecycle")
    hits = [n for n in rows if "slow-agent" in (n.get("title") or "") and "timed out" in (n.get("title") or "")]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == member["id"], "restart timeout notice was broadcast to every user"


# ---------------------------------------------------------------------------
# 12. knowledge item for one agent (case 7): reaches that agent's owner.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_knowledge_item_for_agent_reaches_owner(client):
    app = client._transport.app
    member = await _member(app)
    await _register_owned(app, "reader-agent", member["id"], canonical="reader-agent")
    store = MagicMock()
    store.get_item = AsyncMock(return_value={"user_id": member["id"]})
    store.subscribers_for_categories = AsyncMock(
        return_value=[{"agent_name": "reader-agent", "category": "Tech", "auto_ingest": False}]
    )
    http = MagicMock()
    cat = MagicMock()
    cat.categorise = AsyncMock(return_value=["Tech"])
    notif_store = app.state.notifications
    pipeline = IngestPipeline(
        store=store, http_client=http, fetch_client=http, notifications=notif_store,
        category_engine=cat, qmd_base_url="", llm_base_url="",
        registry=app.state.agent_registry, auth=app.state.auth,
    )
    await pipeline._notify("item-1", "A story", ["Tech"])
    store.get_item.assert_awaited_once_with("item-1")
    rows = await _rows(app, "knowledge.item.ready")
    hits = [n for n in rows if "reader-agent" in (n.get("title") or "")]
    assert len(hits) == 1, hits
    assert hits[0]["user_id"] == member["id"], "knowledge notice was broadcast to every user"