"""Channel connections belong to the agent's owner.

Two members, one agent each, plus the administrator the install was set up
with. A member works with their own agent; the administrator with any.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from starlette.websockets import WebSocketDisconnect
from taos_test_csrf import arm_test_client, csrf_event_hooks

HUB = "/api/channel-hub"
START = "tinyagentos.channel_hub.telegram_connector.TelegramConnector.start"


def _session(app, user_id=None, bearer=None):
    kwargs = {}
    if user_id:
        token = app.state.auth.create_session(user_id=user_id, long_lived=True)
        kwargs = {"cookies": {"taos_session": token}, "event_hooks": csrf_event_hooks()}
    if bearer:
        kwargs = {"headers": {"Authorization": f"Bearer {bearer}"}}
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test", **kwargs)


@pytest_asyncio.fixture
async def people(app, client):
    """Return ids and canonical ids; ``client`` is the administrator."""
    auth = app.state.auth
    for store in (app.state.agent_registry, app.state.device_store):
        if store._db is None:
            await store.init()
    found = {}
    for person in ("alice", "bob"):
        code = auth.add_user_invite(person, "admin")
        auth.complete_invite(person, code, person.title(), "", "testpass")
        uid = auth.find_user(person)["id"]
        row = await app.state.agent_registry.register(
            framework="generic", display_name=f"{person}-bot", user_id=uid,
        )
        app.state.config.agents.append(
            {"name": f"{person}-bot", "registry_canonical_id": row["canonical_id"]}
        )
        found[person] = {"id": uid, "cid": row["canonical_id"]}
    for person in ("alice", "bob"):
        await app.state.secrets.add(
            name=f"{person}-token", value="t", agents=[f"{person}-bot"],
        )
    yield found
    for store in (app.state.agent_registry, app.state.device_store):
        await store.close()


def _connectors(app):
    return app.state.channel_hub_connectors


async def _seed(app, client):
    """The administrator connects Alice's agent; it also has an adapter port."""
    r = await client.post(f"{HUB}/connect", json={"platform": "webchat", "agent_name": "alice-bot"})
    assert r.status_code == 200
    app.state.channel_hub_router._agent_ports["alice-bot"] = 1
    app.state.channel_hub_router.assign_channel("telegram", "alice-token", "alice-bot")


@pytest.mark.asyncio
class TestOtherMembersAgent:
    @pytest.mark.parametrize("platform", ["webchat", "meshtastic", "telegram"])
    async def test_connect_is_refused(self, app, people, platform):
        body = {"platform": platform, "agent_name": "alice-bot", "bot_token_secret": "bob-token"}
        with patch(START, new_callable=AsyncMock):
            async with _session(app, people["bob"]["id"]) as bob:
                r = await bob.post(f"{HUB}/connect", json=body)
        assert r.status_code == 403
        assert f"{platform}:alice-bot" not in _connectors(app)

    async def test_disconnect_is_refused(self, app, client, people):
        await _seed(app, client)
        async with _session(app, people["bob"]["id"]) as bob:
            r = await bob.post(f"{HUB}/disconnect", json={"platform": "webchat", "agent_name": "alice-bot"})
        assert r.status_code == 403
        assert "webchat:alice-bot" in _connectors(app)

    async def test_status_leaves_it_out(self, app, client, people):
        await _seed(app, client)
        async with _session(app, people["bob"]["id"]) as bob:
            r = await bob.get(f"{HUB}/status")
        assert r.json() == {"connectors": {}, "adapters": {}, "channel_assignments": {}}

    async def test_adapters_leaves_it_out(self, app, client, people):
        await _seed(app, client)
        async with _session(app, people["bob"]["id"]) as bob:
            r = await bob.get(f"{HUB}/adapters")
        assert r.json() == {"adapters": []}

    async def test_webhook_is_refused(self, app, people):
        async with _session(app, people["bob"]["id"]) as bob:
            r = await bob.post(f"{HUB}/webhook/alice-bot", json={"text": "hi"})
        assert r.status_code == 403
        assert "webhook:alice-bot" not in _connectors(app)

    async def test_socket_is_refused(self, app, people):
        ws_client = TestClient(app)
        ws_client.cookies.set("taos_session", app.state.auth.create_session(user_id=people["bob"]["id"]))
        arm_test_client(ws_client)
        with pytest.raises(WebSocketDisconnect) as closed:
            with ws_client.websocket_connect("/ws/chat/alice-bot"):
                pass
        assert closed.value.code == 1008
        assert "webchat:alice-bot" not in _connectors(app)

    async def test_unknown_agent_answers_the_same(self, app, people):
        async with _session(app, people["bob"]["id"]) as bob:
            other = await bob.post(f"{HUB}/connect", json={"platform": "webchat", "agent_name": "alice-bot"})
            unknown = await bob.post(f"{HUB}/connect", json={"platform": "webchat", "agent_name": "nobody"})
        assert (other.status_code, other.json()) == (unknown.status_code, unknown.json())


@pytest.mark.asyncio
class TestSecrets:
    async def test_only_the_agents_own_secret_can_be_named(self, app, people):
        body = {"platform": "telegram", "agent_name": "bob-bot"}
        with patch(START, new_callable=AsyncMock):
            async with _session(app, people["bob"]["id"]) as bob:
                other = await bob.post(f"{HUB}/connect", json={**body, "bot_token_secret": "alice-token"})
                missing = await bob.post(f"{HUB}/connect", json={**body, "bot_token_secret": "no-token"})
                mine = await bob.post(f"{HUB}/connect", json={**body, "bot_token_secret": "bob-token"})
        assert other.status_code == 404
        assert other.json()["error"] == missing.json()["error"].replace("no-token", "alice-token")
        assert mine.status_code == 200

    async def test_github_events_are_for_the_administrator(self, app, client, people):
        body = {"platform": "github", "agent_name": "bob-bot", "bot_token_secret": "bob-token"}
        github = "tinyagentos.channel_hub.adapters.github.GithubConnector.start"
        with patch(github, new_callable=AsyncMock):
            async with _session(app, people["bob"]["id"]) as bob:
                member = await bob.post(f"{HUB}/connect", json=body)
            admin = await client.post(f"{HUB}/connect", json=body)
        assert member.status_code == 403
        assert admin.status_code == 200


@pytest.mark.asyncio
class TestOwnerAndAdministrator:
    async def test_owner_works_with_their_agent(self, app, client, people):
        await _seed(app, client)
        async with _session(app, people["alice"]["id"]) as alice:
            status = (await alice.get(f"{HUB}/status")).json()
            adapters = (await alice.get(f"{HUB}/adapters")).json()
            hook = await alice.post(f"{HUB}/webhook/alice-bot", json={"text": "hi"})
            gone = await alice.post(f"{HUB}/disconnect", json={"platform": "webchat", "agent_name": "alice-bot"})
        assert "webchat:alice-bot" in status["connectors"]
        assert status["channel_assignments"] == {"telegram:alice-token": "alice-bot"}
        assert [a["agent_name"] for a in adapters["adapters"]] == ["alice-bot"]
        assert hook.status_code == 200
        assert gone.status_code == 200
        ws_client = TestClient(app)
        ws_client.cookies.set("taos_session", app.state.auth.create_session(user_id=people["alice"]["id"]))
        with ws_client.websocket_connect("/ws/chat/alice-bot"):
            pass

    async def test_administrator_works_with_any_agent(self, app, client, people):
        await _seed(app, client)
        status = (await client.get(f"{HUB}/status")).json()
        assert "webchat:alice-bot" in status["connectors"]
        with patch(START, new_callable=AsyncMock):
            r = await client.post(f"{HUB}/connect", json={
                "platform": "telegram", "agent_name": "alice-bot", "bot_token_secret": "bob-token",
            })
        assert r.status_code == 200


@pytest.mark.asyncio
class TestOtherCredentials:
    async def test_agent_token_reaches_only_its_own_agent(self, app, client, people):
        await _seed(app, client)
        token = app.state.auth.mint_agent_local_token("bob-bot", canonical_id=people["bob"]["cid"])
        webchat = {"platform": "webchat", "agent_name": "alice-bot"}
        async with _session(app, bearer=token) as agent:
            answers = [
                await agent.post(f"{HUB}/connect", json=webchat),
                await agent.post(f"{HUB}/disconnect", json=webchat),
                await agent.post(f"{HUB}/webhook/alice-bot", json={"text": "hi"}),
            ]
            status = await agent.get(f"{HUB}/status")
            own = await agent.post(f"{HUB}/connect", json={**webchat, "agent_name": "bob-bot"})
            with patch(START, new_callable=AsyncMock):
                secret = await agent.post(f"{HUB}/connect", json={
                    "platform": "telegram", "agent_name": "bob-bot", "bot_token_secret": "alice-token",
                })
        assert [a.status_code for a in answers] == [403, 403, 403]
        assert "webchat:alice-bot" not in status.text
        assert own.status_code == 200
        assert secret.status_code == 404

    @pytest.mark.parametrize("who", ["device", "nobody"])
    async def test_without_a_session_nothing_is_reachable(self, app, people, who):
        bearer = None
        if who == "device":
            device = await app.state.device_store.register(user_id=people["bob"]["id"], platform="ios")
            bearer = device["scoped_token"]
        webchat = {"platform": "webchat", "agent_name": "alice-bot"}
        async with _session(app, bearer=bearer) as anon:
            answers = [
                await anon.get(f"{HUB}/status"),
                await anon.get(f"{HUB}/adapters"),
                await anon.post(f"{HUB}/connect", json=webchat),
                await anon.post(f"{HUB}/disconnect", json=webchat),
                await anon.post(f"{HUB}/webhook/alice-bot", json={"text": "hi"}),
            ]
        assert [a.status_code for a in answers] == [401] * 5
        ws_client = TestClient(app)
        if bearer:
            ws_client.headers["Authorization"] = f"Bearer {bearer}"
        with pytest.raises(WebSocketDisconnect):
            with ws_client.websocket_connect("/ws/chat/alice-bot"):
                pass
