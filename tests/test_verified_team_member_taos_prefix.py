"""Tests for admin-only verified team member exception on reserved 'taos-' prefix."""
from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio
from helpers.two_nodes import close_node, make_node, node_env
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.agent_registry_store import AgentRegistryStore


@pytest_asyncio.fixture
async def auth_app(tmp_path: Path):
    node = await make_node("prefix-test", tmp_path / "data")
    for attr in ("notifications", "auth_requests", "agent_registry", "agent_grants", "relationships"):
        store = getattr(node.app.state, attr, None)
        if store is not None and getattr(store, "_db", None) is None and hasattr(store, "init"):
            await store.init()
    auth = node.app.state.auth
    with node_env(node.data_dir):
        auth.setup_user("admin", "Admin", "", "testpass")
        admin_rec = auth.find_user("admin")
        assert admin_rec is not None
        node.admin_cookie = auth.create_session(user_id=admin_rec["id"], long_lived=True)
        invite_tok = auth.add_user_invite("member", "admin")
        auth.complete_invite("member", invite_tok, "Member", "", "memberpass123")
        member_rec = auth.find_user("member")
        assert member_rec is not None
        node.member_cookie = auth.create_session(user_id=member_rec["id"], long_lived=True)
    try:
        yield node
    finally:
        for attr in ("notifications", "auth_requests", "agent_registry", "agent_grants", "relationships"):
            store = getattr(node.app.state, attr, None)
            if store is not None and getattr(store, "_db", None) is not None and hasattr(store, "close"):
                await store.close()
        await close_node(node)


async def _submit_request(node, identity_claim: str) -> str:
    async with AsyncClient(transport=ASGITransport(app=node.asgi), base_url="http://test") as bare:
        resp = await bare.post(
            "/api/agents/auth-requests",
            json={
                "identity_claim": identity_claim,
                "framework": "hermes",
                "requested_scopes": ["chat_session"],
                "reason": "verified team member agent",
            },
        )
        assert resp.status_code == 200, resp.text
        return resp.json()["request_id"]


@pytest.mark.asyncio
async def test_non_admin_cannot_approve_taos_prefix(auth_app):
    req_id = await _submit_request(auth_app, "taOS-quickfix")
    async with AsyncClient(
        transport=ASGITransport(app=auth_app.asgi),
        base_url="http://test",
        cookies={"taos_session": auth_app.member_cookie},
        event_hooks=csrf_event_hooks(),
    ) as member_client:
        resp = await member_client.post(
            f"/api/agents/auth-requests/{req_id}/approve",
            json={"granted_scopes": ["chat_session"], "verified_team_member": True},
        )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_admin_without_verified_flag_gets_clean_422(auth_app):
    req_id = await _submit_request(auth_app, "taOS-quickfix")
    async with AsyncClient(
        transport=ASGITransport(app=auth_app.asgi),
        base_url="http://test",
        cookies={"taos_session": auth_app.admin_cookie},
        event_hooks=csrf_event_hooks(),
    ) as admin_client:
        resp = await admin_client.post(
            f"/api/agents/auth-requests/{req_id}/approve",
            json={"granted_scopes": ["chat_session"]},
        )
    assert resp.status_code == 422
    assert "reserved prefix" in resp.json()["detail"]
    rec = await auth_app.app.state.auth_requests.get(req_id)
    assert rec["status"] == "pending"


@pytest.mark.asyncio
async def test_admin_with_verified_team_member_allows_taos_quickfix(auth_app):
    req_id = await _submit_request(auth_app, "taOS-quickfix")
    async with AsyncClient(
        transport=ASGITransport(app=auth_app.asgi),
        base_url="http://test",
        cookies={"taos_session": auth_app.admin_cookie},
        event_hooks=csrf_event_hooks(),
    ) as admin_client:
        resp = await admin_client.post(
            f"/api/agents/auth-requests/{req_id}/approve",
            json={"granted_scopes": ["chat_session"], "verified_team_member": True},
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "accepted"
    assert body["canonical_id"].startswith("taos-quickfix-")

    async with AsyncClient(transport=ASGITransport(app=auth_app.asgi), base_url="http://test") as bare:
        polled = await bare.get(f"/api/agents/auth-requests/{req_id}")
        assert polled.status_code == 200
        assert polled.json()["status"] == "accepted"
        assert polled.json()["token"]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_name", ["taOS", "admin-bot", "user-helper", "human-ops"])
async def test_verified_team_member_still_refuses_bare_taos_and_other_reserved_prefixes(auth_app, bad_name):
    req_id = await _submit_request(auth_app, bad_name)
    async with AsyncClient(
        transport=ASGITransport(app=auth_app.asgi),
        base_url="http://test",
        cookies={"taos_session": auth_app.admin_cookie},
        event_hooks=csrf_event_hooks(),
    ) as admin_client:
        resp = await admin_client.post(
            f"/api/agents/auth-requests/{req_id}/approve",
            json={"granted_scopes": ["chat_session"], "verified_team_member": True},
        )
    assert resp.status_code == 422
    assert "reserved prefix" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_registry_store_allow_taos_team_prefix_unit(tmp_path: Path):
    store = AgentRegistryStore(tmp_path / "reg.db")
    await store.init()
    try:
        rec = await store.register(
            framework="hermes",
            display_name="taOS-quickfix",
            origin="external-selfjoin",
            handle="taos-quickfix",
            allow_taos_team_prefix=True,
        )
        assert rec["canonical_id"].startswith("taos-quickfix-")

        for bad in ("taos", "admin-ops", "user-bot", "human-agent"):
            with pytest.raises(ValueError, match="reserved prefix"):
                await store.register(
                    framework="hermes",
                    display_name=bad,
                    origin="external-selfjoin",
                    handle=bad,
                    allow_taos_team_prefix=True,
                )
    finally:
        await store.close()
