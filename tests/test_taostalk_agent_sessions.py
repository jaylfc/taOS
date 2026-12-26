"""Route tests for taOStalk per-agent chat sessions."""
from __future__ import annotations

import pytest
import pytest_asyncio

AGENT = "test-agent"


async def _make_dm(client, name="test-agent"):
    resp = await client.post("/api/chat/channels", json={
        "name": name, "type": "dm", "members": ["user", AGENT],
    })
    assert resp.status_code == 200
    return resp.json()


async def _post_user_message(client, channel_id, content):
    resp = await client.post("/api/chat/messages", json={
        "channel_id": channel_id, "author_id": "user",
        "author_type": "user", "content": content,
    })
    assert resp.status_code == 200
    return resp.json()


@pytest.mark.asyncio
async def test_list_sessions_empty_for_fresh_agent(client):
    resp = await client.get(f"/api/chat/agents/{AGENT}/sessions")
    assert resp.status_code == 200
    assert resp.json()["sessions"] == []


@pytest.mark.asyncio
async def test_create_session_makes_dm_channel(client):
    resp = await client.post(f"/api/chat/agents/{AGENT}/sessions")
    assert resp.status_code == 200
    sess = resp.json()["session"]
    assert sess["id"]
    assert sess["title"]
    ch = await client.get(f"/api/chat/channels/{sess['id']}")
    assert ch.status_code == 200
    assert ch.json()["type"] == "dm"
    assert AGENT in ch.json()["members"]


@pytest.mark.asyncio
async def test_create_session_stamps_model_and_framework(client, app):
    app.state.config.agents[0]["model"] = "test-model-9"
    app.state.config.agents[0]["framework"] = "claude-code"
    resp = await client.post(f"/api/chat/agents/{AGENT}/sessions")
    assert resp.status_code == 200
    sess = resp.json()["session"]
    assert sess["model"] == "test-model-9"
    assert sess["framework"] == "claude-code"


@pytest.mark.asyncio
async def test_create_session_with_title_and_harness_session_id(client):
    resp = await client.post(f"/api/chat/agents/{AGENT}/sessions", json={
        "title": "My session",
        "harness_session_id": "hs-123",
    })
    assert resp.status_code == 200
    sess = resp.json()["session"]
    assert sess["title"] == "My session"
    assert sess["harness_session_id"] == "hs-123"


@pytest.mark.asyncio
async def test_new_session_preserves_previous(client):
    first = (await client.post(
        f"/api/chat/agents/{AGENT}/sessions")).json()["session"]
    await _post_user_message(client, first["id"], "hello from the first chat")
    second = (await client.post(
        f"/api/chat/agents/{AGENT}/sessions")).json()["session"]
    assert second["id"] != first["id"]

    resp = await client.get(f"/api/chat/agents/{AGENT}/sessions")
    ids = [s["id"] for s in resp.json()["sessions"]]
    assert first["id"] in ids and second["id"] in ids
    msgs = await client.get(f"/api/chat/channels/{first['id']}/messages")
    assert any(m["content"] == "hello from the first chat" for m in msgs.json()["messages"])


@pytest.mark.asyncio
async def test_list_most_recent_first_and_title_from_first_user_message(client):
    older = await _make_dm(client)
    await _post_user_message(client, older["id"], "my very first question")
    newer = (await client.post(
        f"/api/chat/agents/{AGENT}/sessions")).json()["session"]

    resp = await client.get(f"/api/chat/agents/{AGENT}/sessions")
    sesss = resp.json()["sessions"]
    assert sesss[0]["id"] == newer["id"]
    by_id = {s["id"]: s for s in sesss}
    assert by_id[older["id"]]["title"] == "my very first question"


@pytest.mark.asyncio
async def test_last_message_preview(client):
    sess = (await client.post(
        f"/api/chat/agents/{AGENT}/sessions")).json()["session"]
    await _post_user_message(client, sess["id"], "preview this message")
    resp = await client.get(f"/api/chat/agents/{AGENT}/sessions")
    by_id = {s["id"]: s for s in resp.json()["sessions"]}
    assert "preview this message" in (by_id[sess["id"]]["last_message_preview"] or "")


@pytest.mark.asyncio
async def test_updated_at_present(client):
    sess = (await client.post(
        f"/api/chat/agents/{AGENT}/sessions")).json()["session"]
    assert sess.get("updated_at") is not None


@pytest.mark.asyncio
async def test_patch_rename_and_bind_harness(client):
    sess = (await client.post(
        f"/api/chat/agents/{AGENT}/sessions")).json()["session"]
    resp = await client.patch(
        f"/api/chat/agents/{AGENT}/sessions/{sess['id']}",
        json={"title": "Renamed", "harness_session_id": "hs-9"},
    )
    assert resp.status_code == 200
    out = resp.json()["session"]
    assert out["title"] == "Renamed"
    assert out["harness_session_id"] == "hs-9"


@pytest.mark.asyncio
async def test_unknown_agent_404(client):
    assert (await client.get(
        "/api/chat/agents/nope/sessions")).status_code == 404
    assert (await client.post(
        "/api/chat/agents/nope/sessions")).status_code == 404


@pytest.mark.asyncio
async def test_group_channel_with_agent_is_not_a_session(client):
    resp = await client.post("/api/chat/channels", json={
        "name": "group", "type": "group",
        "members": ["user", AGENT, "other"],
    })
    assert resp.status_code == 200
    resp = await client.get(f"/api/chat/agents/{AGENT}/sessions")
    assert resp.json()["sessions"] == []


# backwards compat: existing single-DM channel appears
@pytest.mark.asyncio
async def test_existing_dm_appears_as_session(client):
    ch = await _make_dm(client)
    resp = await client.get(f"/api/chat/agents/{AGENT}/sessions")
    ids = [s["id"] for s in resp.json()["sessions"]]
    assert ch["id"] in ids


# auth
async def _invite_member(app):
    auth_mgr = app.state.auth
    existing = auth_mgr.find_user("member")
    if existing:
        return existing
    invite_code = auth_mgr.add_user_invite("member", "admin")
    auth_mgr.complete_invite(
        "member", invite_code, "Test Member", "", "memberauthzpass123")
    return auth_mgr.find_user("member")


@pytest_asyncio.fixture
async def member_client(app, client):
    from httpx import ASGITransport, AsyncClient
    from taos_test_csrf import csrf_event_hooks

    member = await _invite_member(app)
    token = app.state.auth.create_session(
        user_id=member["id"], long_lived=True)
    ac = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    )
    yield ac
    await ac.aclose()


@pytest.mark.asyncio
async def test_member_cannot_list_or_create_sessions(member_client):
    resp = await member_client.get(f"/api/chat/agents/{AGENT}/sessions")
    assert resp.status_code == 403
    resp = await member_client.post(f"/api/chat/agents/{AGENT}/sessions")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_agent_bound_local_token_gets_403(client, app):
    from httpx import ASGITransport, AsyncClient

    token = app.state.auth.mint_agent_local_token(AGENT)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    ) as ac:
        resp = await ac.get(f"/api/chat/agents/{AGENT}/sessions")
        assert resp.status_code == 403
        resp = await ac.post(f"/api/chat/agents/{AGENT}/sessions")
        assert resp.status_code == 403
