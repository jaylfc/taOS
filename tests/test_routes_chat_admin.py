"""Tests for chat admin REST endpoints (PATCH channel, POST members, POST muted)."""
import pytest
import yaml

from httpx import AsyncClient, ASGITransport
from tinyagentos.app import create_app
from taos_test_csrf import csrf_event_hooks


def _make_app(tmp_path):
    cfg = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [{"name": "tom", "host": "localhost", "color": "#fff"}],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    (tmp_path / "config.yaml").write_text(yaml.dump(cfg))
    (tmp_path / ".setup_complete").touch()
    return create_app(data_dir=tmp_path)


async def _setup_client(tmp_path):
    app = _make_app(tmp_path)
    await app.state.chat_channels.init()
    await app.state.chat_messages.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    rec = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True)
    client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    )
    return app, client


async def _make_channel(app, **kwargs):
    defaults = dict(
        name="test", type="group", description="", topic="",
        members=["user", "tom"], settings={}, created_by="user",
    )
    defaults.update(kwargs)
    ch = await app.state.chat_channels.create_channel(**defaults)
    return ch["id"] if isinstance(ch, dict) else ch


# ── PATCH /api/chat/channels/{id} ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_patch_sets_response_mode(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app)
        r = await client.patch(
            f"/api/chat/channels/{ch_id}",
            json={"response_mode": "lively"},
        )
        assert r.status_code == 200
        assert r.json()["ok"] is True
        ch = await app.state.chat_channels.get_channel(ch_id)
        assert ch["settings"]["response_mode"] == "lively"


@pytest.mark.asyncio
async def test_patch_invalid_response_mode_returns_400(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app)
        r = await client.patch(
            f"/api/chat/channels/{ch_id}",
            json={"response_mode": "blasting"},
        )
        assert r.status_code == 400
        assert "invalid response_mode" in r.json()["error"]


@pytest.mark.asyncio
async def test_patch_max_hops_out_of_range_returns_400(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app)
        r = await client.patch(
            f"/api/chat/channels/{ch_id}",
            json={"max_hops": 99},
        )
        assert r.status_code == 400


@pytest.mark.asyncio
async def test_patch_topic_too_long_returns_400(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app)
        r = await client.patch(
            f"/api/chat/channels/{ch_id}",
            json={"topic": "x" * 501},
        )
        assert r.status_code == 400
        assert "topic" in r.json()["error"]


@pytest.mark.asyncio
async def test_patch_unknown_channel_returns_404(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        r = await client.patch(
            "/api/chat/channels/doesnotexist",
            json={"response_mode": "quiet"},
        )
        assert r.status_code == 404


# ── POST /api/chat/channels/{id}/members ─────────────────────────────────────

@pytest.mark.asyncio
async def test_members_add_known_agent(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app, members=["user"])
        r = await client.post(
            f"/api/chat/channels/{ch_id}/members",
            json={"action": "add", "slug": "tom"},
        )
        assert r.status_code == 200
        ch = await app.state.chat_channels.get_channel(ch_id)
        assert "tom" in ch["members"]


@pytest.mark.asyncio
async def test_members_remove(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app, members=["user", "tom"])
        r = await client.post(
            f"/api/chat/channels/{ch_id}/members",
            json={"action": "remove", "slug": "tom"},
        )
        assert r.status_code == 200
        ch = await app.state.chat_channels.get_channel(ch_id)
        assert "tom" not in ch["members"]


@pytest.mark.asyncio
async def test_members_unknown_slug_returns_400(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app)
        r = await client.post(
            f"/api/chat/channels/{ch_id}/members",
            json={"action": "add", "slug": "nobody"},
        )
        assert r.status_code == 400
        assert "unknown agent" in r.json()["error"]


# ── POST /api/chat/channels/{id}/muted ───────────────────────────────────────

@pytest.mark.asyncio
async def test_muted_add_agent(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app)
        r = await client.post(
            f"/api/chat/channels/{ch_id}/muted",
            json={"action": "add", "slug": "tom"},
        )
        assert r.status_code == 200
        ch = await app.state.chat_channels.get_channel(ch_id)
        assert "tom" in ch["settings"]["muted"]

@pytest.mark.asyncio
async def test_non_admin_cannot_patch_or_mute(tmp_path):
    app = _make_app(tmp_path)
    await app.state.chat_channels.init()
    await app.state.chat_messages.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    code = app.state.auth.add_user_invite("bob", "admin")
    rec = app.state.auth.complete_invite("bob", code, "Bob", "", "bobpass1")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True)
    client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token},
        event_hooks=csrf_event_hooks(),
    )
    async with client:
        ch_id = await _make_channel(app)
        r = await client.patch(f"/api/chat/channels/{ch_id}", json={"archived": True})
        assert r.status_code == 403
        r = await client.post(f"/api/chat/channels/{ch_id}/muted", json={"action": "add", "slug": "tom"})
        assert r.status_code == 403
        r = await client.post(f"/api/chat/channels/{ch_id}/members", json={"action": "add", "slug": "tom"})
        assert r.status_code == 403


@pytest.mark.asyncio
async def test_patch_archived_round_trip(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app)
        await app.state.chat_messages.send_message(
            channel_id=ch_id, author_id="user", author_type="user",
            content="hello", content_type="text",
        )

        r = await client.patch(f"/api/chat/channels/{ch_id}", json={"archived": True})
        assert r.status_code == 200
        assert r.json()["ok"] is True

        listed = await client.get("/api/chat/channels?archived=false")
        ids = [c["id"] for c in listed.json()["channels"]]
        assert ch_id not in ids

        listed = await client.get("/api/chat/channels?archived=true")
        ids = [c["id"] for c in listed.json()["channels"]]
        assert ch_id in ids

        msgs = await client.get(f"/api/chat/channels/{ch_id}/messages")
        assert msgs.status_code == 200
        assert len(msgs.json()["messages"]) == 1
        assert msgs.json()["messages"][0]["content"] == "hello"

        r = await client.patch(f"/api/chat/channels/{ch_id}", json={"archived": False})
        assert r.status_code == 200
        listed = await client.get("/api/chat/channels?archived=false")
        ids = [c["id"] for c in listed.json()["channels"]]
        assert ch_id in ids


@pytest.mark.asyncio
async def test_patch_archived_rejects_non_bool(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app)
        r = await client.patch(f"/api/chat/channels/{ch_id}", json={"archived": "yes"})
        assert r.status_code == 400
        assert "archived" in r.json()["error"]


@pytest.mark.asyncio
@pytest.mark.parametrize("still_there", [False, True])
async def test_deleting_a_chat_drops_the_number_of_an_archive_that_is_gone(tmp_path, still_there):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app)
        await app.state.chat_channels.set_settings(ch_id, {"archived": False, "archived_agent_id": "a1"})
        app.state.config.archived_agents = [{"id": "a1", "name": "tom"}] if still_there else [{"id": "b2"}]
        r = await client.patch(f"/api/chat/channels/{ch_id}", json={"archived": True})
        assert r.status_code == 200
        settings = (await app.state.chat_channels.get_channel(ch_id))["settings"]
        assert settings["archived"] is True
        assert settings["archived_agent_id"] == ("a1" if still_there else None)


@pytest.mark.asyncio
async def test_unread_tells_the_level_of_a_channel_without_the_person_in_it(tmp_path):
    app, client = await _setup_client(tmp_path)
    async with client:
        ch_id = await _make_channel(app, members=[])
        r = await client.put(f"/api/chat/channels/{ch_id}/notification-level", json={"level": "muted"})
        assert r.status_code == 200
        body = (await client.get("/api/chat/unread")).json()
        assert body["notification_levels"][ch_id] == "muted"
        assert ch_id not in body["unread"]


@pytest.mark.asyncio
async def test_unread_never_names_a_channel_the_person_may_not_read(tmp_path):
    app, client = await _setup_client(tmp_path)
    rec = app.state.auth.complete_invite("bob", app.state.auth.add_user_invite("bob", "admin"), "Bob", "", "bobpass1")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True)
    ch_id = await _make_channel(app, members=["someone-else"], created_by="someone-else")
    await app.state.chat_channels.set_notification_level(rec["id"], ch_id, "muted")
    bob = AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                      cookies={"taos_session": token}, event_hooks=csrf_event_hooks())
    async with client, bob:
        assert ch_id not in (await bob.get("/api/chat/unread")).json()["notification_levels"]
