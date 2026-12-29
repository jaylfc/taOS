"""Guest DM autocreate: approving chat_session puts a registry agent in
Messages at once -- DM created, right name, no reload -- on both approval
paths and at startup. No existing test file is touched.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_grants_store import AgentGrantsStore
from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.auth_requests_store import AuthRequestsStore
from tinyagentos.agent_scope_requests_store import AgentScopeRequestsStore
from tinyagentos.chat.guest_agents import ensure_guest_dm, list_guests
from tinyagentos.chat.hub import ChatHub
from taos_test_csrf import csrf_event_hooks


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def env(app):
    """app.state with registry, grants and chat channels initialised."""
    state = app.state
    for store in (state.agent_registry, state.agent_grants, state.chat_channels):
        if store._db is None:
            await store.init()
    return state


async def _register(
    state,
    *,
    handle="hermes",
    display="Stanley",
    status="active",
    owner="owner-1",
    framework="claude",
):
    rec = await state.agent_registry.register(
        framework=framework,
        display_name=display,
        user_id=owner,
        origin="taos-deployed",
        handle=handle,
    )
    cid = rec["canonical_id"]
    if status != "active":
        await state.agent_registry.set_status(cid, status, actor=owner)
    return cid


async def _grant(state, canonical_id, scope="chat_session", expired=False):
    expires_at = None
    if expired:
        expires_at = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    await state.agent_grants.add_grant(
        canonical_id, scope, tier="once", project_id=None, expires_at=expires_at, renew=False
    )


async def _dms(state, slug):
    return [
        c
        for c in await state.chat_channels.list_channels(member_id="user")
        if c.get("type") == "dm" and slug in (c.get("members") or [])
    ]


async def _wire(state, monkeypatch, tmp_path):
    """Wire fresh stores onto app.state for route-level tests."""
    registry = AgentRegistryStore(tmp_path / "reg.db")
    await registry.init()
    grants = AgentGrantsStore(tmp_path / "grants.db")
    await grants.init()
    ar = AuthRequestsStore(tmp_path / "auth.db")
    await ar.init()
    scope_store = AgentScopeRequestsStore(tmp_path / "scope.db")
    await scope_store.init()
    monkeypatch.setattr(state, "agent_registry", registry)
    monkeypatch.setattr(state, "agent_grants", grants)
    monkeypatch.setattr(state, "auth_requests", ar)
    monkeypatch.setattr(state, "agent_scope_requests", scope_store)
    return SimpleNamespace(registry=registry, grants=grants)


# ---------------------------------------------------------------------------
# ensure_guest_dm itself
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ensure_guest_dm_creates_dm_with_registry_name_and_owner(env):
    cid = await _register(env)
    await _grant(env, cid)

    channel = await ensure_guest_dm(env, cid)
    assert channel is not None
    assert channel["type"] == "dm"
    assert channel["name"] == "Stanley"
    assert channel["members"] == ["user", "stanley"]
    assert (channel["settings"] or {}).get("owner_user_id") == "owner-1"

    dms = await _dms(env, "stanley")
    assert len(dms) == 1
    assert dms[0]["id"] == channel["id"]


@pytest.mark.asyncio
async def test_ensure_guest_dm_second_call_creates_nothing(env):
    cid = await _register(env)
    await _grant(env, cid)

    first = await ensure_guest_dm(env, cid)
    second = await ensure_guest_dm(env, cid)
    assert first is not None
    assert second is not None
    assert second["id"] == first["id"]
    assert len(await _dms(env, "stanley")) == 1


@pytest.mark.asyncio
async def test_ensure_guest_dm_concurrent_calls_leave_one_dm(env):
    cid = await _register(env)
    await _grant(env, cid)

    results = await asyncio.gather(
        ensure_guest_dm(env, cid), ensure_guest_dm(env, cid)
    )
    ids = {r["id"] for r in results if r is not None}
    assert len(ids) == 1
    assert len(await _dms(env, "stanley")) == 1


@pytest.mark.asyncio
async def test_grant_without_chat_session_creates_none(env):
    cid = await _register(env)
    await _grant(env, cid, scope="a2a_send")

    assert await ensure_guest_dm(env, cid) is None
    assert len(await _dms(env, "stanley")) == 0


@pytest.mark.asyncio
async def test_expired_grant_creates_none(env):
    cid = await _register(env)
    await _grant(env, cid, expired=True)

    assert await ensure_guest_dm(env, cid) is None
    assert len(await _dms(env, "stanley")) == 0


@pytest.mark.asyncio
async def test_suspended_agent_creates_none(env):
    cid = await _register(env, status="suspended")
    await _grant(env, cid)

    assert await ensure_guest_dm(env, cid) is None
    assert len(await _dms(env, "stanley")) == 0


@pytest.mark.asyncio
async def test_archived_dm_creates_none_and_is_not_reopened(env):
    cid = await _register(env)
    await _grant(env, cid)
    await env.chat_channels.create_channel(
        name="Stanley", type="dm", created_by="user", members=["user", "stanley"],
        description="", settings={"archived": True, "owner_user_id": "owner-1"},
    )

    assert await ensure_guest_dm(env, cid) is None
    dms = await _dms(env, "stanley")
    assert len(dms) == 1
    assert dms[0]["settings"].get("archived") is True


@pytest.mark.asyncio
async def test_guest_listing_shows_display_name(env):
    cid = await _register(env)
    await _grant(env, cid)

    guests = await list_guests(env)
    found = [g for g in guests if g["canonical_id"] == cid]
    assert found
    assert found[0]["name"] == "stanley"
    assert found[0]["display_name"] == "Stanley"


@pytest.mark.asyncio
async def test_failing_channel_store_never_raises(env):
    cid = await _register(env)
    await _grant(env, cid)

    class _Boom:
        async def list_channels(self, member_id=None):
            raise RuntimeError("store down")

        async def create_channel(self, **kwargs):
            raise RuntimeError("store down")

    real = env.chat_channels
    env.chat_channels = _Boom()  # type: ignore[assignment]
    assert await ensure_guest_dm(env, cid) is None
    # The boom store never created anything; prove it with the real store back.
    env.chat_channels = real  # type: ignore[assignment]
    assert len(await _dms(env, "stanley")) == 0


@pytest.mark.asyncio
async def test_broadcast_reaches_owner_only(env):
    cid = await _register(env)
    await _grant(env, cid)
    hub: ChatHub = env.chat_hub
    sent = []
    real_send = hub.send_to_user

    async def _spy(user_id, event):
        sent.append((user_id, event))
        return await real_send(user_id, event)

    hub.send_to_user = _spy  # type: ignore[assignment]

    channel = await ensure_guest_dm(env, cid)
    assert channel is not None
    assert len(sent) == 1
    recipient, event = sent[0]
    assert recipient == "owner-1"
    assert event["type"] == "channel_created"
    assert event["channel"]["id"] == channel["id"]

    # A second user never receives the event.
    assert all(uid != "other-1" for uid, _ in sent)


# ---------------------------------------------------------------------------
# Approval paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_consent_approve_creates_one_dm(client, monkeypatch, tmp_path):
    state = client._transport.app.state
    await _wire(state, monkeypatch, tmp_path)
    admin = state.auth.find_user("admin")
    owner_uid = admin["id"]

    resp = await client.post(
        "/api/agents/auth-requests",
        json={
            "identity_claim": "hermes",
            "framework": "claude",
            "requested_scopes": ["chat_session"],
            "duration_secs": None,
        },
    )
    assert resp.status_code == 200, resp.text
    req_id = resp.json()["request_id"]

    hub: ChatHub = state.chat_hub
    sent = []
    real_send = hub.send_to_user

    async def _spy(user_id, event):
        sent.append((user_id, event))
        return await real_send(user_id, event)

    hub.send_to_user = _spy  # type: ignore[assignment]

    resp = await client.post(
        f"/api/agents/auth-requests/{req_id}/approve",
        json={"granted_scopes": ["chat_session"]},
    )
    assert resp.status_code == 200, resp.text

    dms = await _dms(state, "hermes")
    assert len(dms) == 1
    dm = dms[0]
    assert dm["name"] == "hermes"
    assert dm["members"] == ["user", "hermes"]
    assert (dm["settings"] or {}).get("owner_user_id") == owner_uid

    # Owner receives the live event exactly once.
    assert len(sent) == 1 and sent[0][0] == owner_uid


@pytest.mark.asyncio
async def test_consent_approve_without_chat_session_creates_none(
    client, monkeypatch, tmp_path
):
    state = client._transport.app.state
    await _wire(state, monkeypatch, tmp_path)

    resp = await client.post(
        "/api/agents/auth-requests",
        json={
            "identity_claim": "hermes",
            "framework": "claude",
            "requested_scopes": ["a2a_send"],
            "duration_secs": None,
        },
    )
    assert resp.status_code == 200, resp.text
    req_id = resp.json()["request_id"]

    resp = await client.post(
        f"/api/agents/auth-requests/{req_id}/approve",
        json={"granted_scopes": ["a2a_send"]},
    )
    assert resp.status_code == 200, resp.text

    assert len(await _dms(state, "hermes")) == 0


@pytest.mark.asyncio
async def test_scope_approve_creates_one_dm(client, monkeypatch, tmp_path):
    state = client._transport.app.state
    env = await _wire(state, monkeypatch, tmp_path)
    admin = state.auth.find_user("admin")
    owner_uid = admin["id"]

    cid = (await env.registry.register(
        framework="claude", display_name="Stanley", user_id=owner_uid,
        origin="taos-deployed", handle="hermes",
    ))["canonical_id"]

    resp = await client.post(
        f"/api/agents/registry/{cid}/scope-requests",
        json={"requested_scopes": ["chat_session"], "reason": "need chat"},
    )
    assert resp.status_code == 200, resp.text
    req_id = resp.json()["request_id"]

    resp = await client.post(
        f"/api/agents/registry/{cid}/scope-requests/{req_id}/approve",
        json={"granted_scopes": ["chat_session"]},
    )
    assert resp.status_code == 200, resp.text

    dms = await _dms(state, "stanley")
    assert len(dms) == 1
    assert dms[0]["name"] == "Stanley"
    assert (dms[0]["settings"] or {}).get("owner_user_id") == owner_uid


@pytest.mark.asyncio
async def test_scope_approve_again_creates_none(client, monkeypatch, tmp_path):
    state = client._transport.app.state
    env = await _wire(state, monkeypatch, tmp_path)
    owner_uid = state.auth.find_user("admin")["id"]

    cid = (await env.registry.register(
        framework="claude", display_name="Stanley", user_id=owner_uid,
        origin="taos-deployed", handle="hermes",
    ))["canonical_id"]

    for _ in range(2):
        resp = await client.post(
            f"/api/agents/registry/{cid}/scope-requests",
            json={"requested_scopes": ["chat_session"], "reason": "need chat"},
        )
        assert resp.status_code == 200, resp.text
        req_id = resp.json()["request_id"]
        resp = await client.post(
            f"/api/agents/registry/{cid}/scope-requests/{req_id}/approve",
            json={"granted_scopes": ["chat_session"]},
        )
        assert resp.status_code == 200, resp.text

    assert len(await _dms(state, "stanley")) == 1


@pytest.mark.asyncio
async def test_failing_channel_store_still_approves(
    client, monkeypatch, tmp_path
):
    state = client._transport.app.state
    await _wire(state, monkeypatch, tmp_path)

    class _Boom:
        async def list_channels(self, member_id=None):
            raise RuntimeError("store down")

        async def create_channel(self, **kwargs):
            raise RuntimeError("store down")

    monkeypatch.setattr(state, "chat_channels", _Boom())

    resp = await client.post(
        "/api/agents/auth-requests",
        json={
            "identity_claim": "hermes",
            "framework": "claude",
            "requested_scopes": ["chat_session"],
            "duration_secs": None,
        },
    )
    assert resp.status_code == 200, resp.text
    req_id = resp.json()["request_id"]

    resp = await client.post(
        f"/api/agents/auth-requests/{req_id}/approve",
        json={"granted_scopes": ["chat_session"]},
    )
    assert resp.status_code == 200, resp.text  # approval succeeds despite the store


@pytest.mark.asyncio
async def test_second_user_does_not_receive_event_or_read_dm(
    client, monkeypatch, tmp_path
):
    state = client._transport.app.state
    await _wire(state, monkeypatch, tmp_path)

    # A second person exists on the same taOS.
    code = state.auth.add_user_invite("bob", "admin")
    state.auth.complete_invite("bob", code, "Bob", "", "bobpass123")
    bob = state.auth.find_user("bob")
    bob_session = state.auth.create_session(user_id=bob["id"], long_lived=True)

    resp = await client.post(
        "/api/agents/auth-requests",
        json={
            "identity_claim": "hermes",
            "framework": "claude",
            "requested_scopes": ["chat_session"],
            "duration_secs": None,
        },
    )
    assert resp.status_code == 200, resp.text
    req_id = resp.json()["request_id"]

    hub: ChatHub = state.chat_hub
    sent = []
    real_send = hub.send_to_user

    async def _spy(user_id, event):
        sent.append((user_id, event))
        return await real_send(user_id, event)

    hub.send_to_user = _spy  # type: ignore[assignment]

    resp = await client.post(
        f"/api/agents/auth-requests/{req_id}/approve",
        json={"granted_scopes": ["chat_session"]},
    )
    assert resp.status_code == 200, resp.text

    # Bob never receives the broadcast event.
    assert all(uid != bob["id"] for uid, _ in sent)

    # Bob cannot read the DM: it is not in his channel list.
    async with AsyncClient(
        transport=ASGITransport(app=state.app if hasattr(state, "app") else client._transport.app),
        base_url="http://test",
        cookies={"taos_session": bob_session},
        event_hooks=csrf_event_hooks(),
    ) as bob_client:
        resp = await bob_client.get("/api/chat/channels")
        assert resp.status_code == 200, resp.text
        ids = {c["id"] for c in resp.json().get("channels", [])}
        dms = await _dms(state, "hermes")
        assert dms[0]["id"] not in ids


# ---------------------------------------------------------------------------
# Startup pass
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_startup_pass_creates_missing_dm_once(env):
    """Simulate the startup pass (list_guests + ensure_guest_dm per guest) on an
    existing database: guests approved before this fix get their DM once; a
    second pass creates nothing."""
    cid = await _register(env)
    await _grant(env, cid)

    async def run_pass():
        before = len(await _dms(env, "stanley"))
        for g in await list_guests(env):
            await ensure_guest_dm(env, g["canonical_id"])
        return len(await _dms(env, "stanley")) - before

    assert await run_pass() == 1
    assert len(await _dms(env, "stanley")) == 1
    assert await run_pass() == 0  # idempotent: second pass creates nothing
    assert len(await _dms(env, "stanley")) == 1
