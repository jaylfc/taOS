"""Card 4: human-assertion minting is human-session only, short-lived, and
bound to the configured bus id; an accepted auth-request token is handed over
once."""
from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.agent_registry_store import mint_registry_token, verify_registry_token

BUS_ID = "taos-main-bus"
_BUS_PATCH = "tinyagentos.routes.a2a_bus.httpx.AsyncClient"
URL = "/api/a2a/bus/human-assertion"


@pytest_asyncio.fixture
async def world(app, monkeypatch):
    monkeypatch.setenv("TAOS_A2A_BUS_ID", BUS_ID)
    for attr in ("agent_registry", "agent_grants", "metrics"):
        store = getattr(app.state, attr)
        if store._db is None:
            await store.init()
    auth = app.state.auth
    auth.setup_user("admin", "Test Admin", "", "testpass")
    admin = auth.find_user("admin")
    session = auth.create_session(user_id=admin["id"], long_lived=True)
    rec = await app.state.agent_registry.register(
        framework="taosmd", display_name="bot", handle="@bot", user_id=admin["id"]
    )
    app.state.config.agents.append(
        {"name": "bot", "registry_canonical_id": rec["canonical_id"]}
    )
    app.state._startup_complete = True
    yield {
        "app": app,
        "uid": admin["id"],
        "session": session,
        "agent_local": auth.mint_agent_local_token("bot", rec["canonical_id"]),
        "host_local": auth.get_local_token(),
        "cid": rec["canonical_id"],
    }
    for attr in ("agent_registry", "agent_grants", "metrics"):
        store = getattr(app.state, attr)
        if store._db is not None:
            await store.close()


def _human(w) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=w["app"]),
        base_url="http://test",
        cookies={"taos_session": w["session"]},
        event_hooks=csrf_event_hooks(),
    )


def _bearer(w, token) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=w["app"]),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


@pytest.mark.asyncio
class TestWhoMayMint:
    async def test_per_agent_local_token_refused(self, world):
        async with _bearer(world, world["agent_local"]) as c:
            resp = await c.post(URL)
        assert resp.status_code == 403, resp.text
        assert "assertion" not in resp.json()

    async def test_host_local_token_refused(self, world):
        async with _bearer(world, world["host_local"]) as c:
            resp = await c.post(URL)
        assert resp.status_code == 403, resp.text

    async def test_registry_jwt_agent_refused(self, world):
        priv, _ = world["app"].state.agent_registry_keypair
        tok = mint_registry_token(world["cid"], priv, user_id=world["uid"], framework="taosmd")
        async with _bearer(world, tok) as c:
            resp = await c.post(URL)
        assert resp.status_code in (401, 403), resp.text

    async def test_human_assertion_cannot_mint_another(self, world):
        async with _human(world) as c:
            tok = (await c.post(URL)).json()["assertion"]
        async with _bearer(world, tok) as c:
            resp = await c.post(URL)
        assert resp.status_code in (401, 403), resp.text

    async def test_device_bearer_refused(self, world):
        async with _bearer(world, "taosdev_notarealdevicetoken") as c:
            resp = await c.post(URL)
        assert resp.status_code in (401, 403), resp.text

    async def test_human_session_allowed(self, world):
        async with _human(world) as c:
            resp = await c.post(URL)
        assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
class TestClaims:
    async def _claims(self, world):
        async with _human(world) as c:
            tok = (await c.post(URL)).json()["assertion"]
        _, pub = world["app"].state.agent_registry_keypair
        return verify_registry_token(tok, pub)

    async def test_claim_shape(self, world):
        claims = await self._claims(world)
        assert claims["principal_type"] == "human"
        assert claims["sub"] == f"human:{world['uid']}"
        assert claims["aud"] == BUS_ID
        assert isinstance(claims["iat"], int) and isinstance(claims["exp"], int)
        assert not isinstance(claims["exp"], bool)

    async def test_lifetime_capped_at_900(self, world):
        claims = await self._claims(world)
        assert 0 < claims["exp"] - claims["iat"] <= 900
        assert claims["exp"] - claims["iat"] == 600
        assert abs(claims["iat"] - time.time()) < 5

    async def test_aud_from_config_when_env_unset(self, world, monkeypatch):
        monkeypatch.delenv("TAOS_A2A_BUS_ID")
        world["app"].state.config.a2a = {"bus_id": "from-config"}
        claims = await self._claims(world)
        assert claims["aud"] == "from-config"

    async def test_env_overrides_config(self, world):
        world["app"].state.config.a2a = {"bus_id": "from-config"}
        claims = await self._claims(world)
        assert claims["aud"] == BUS_ID

    @pytest.mark.parametrize("cfg", [{}, {"bus_id": ""}, {"bus_id": "   "}])
    async def test_unset_bus_id_is_503_and_mints_nothing(self, world, monkeypatch, cfg):
        monkeypatch.delenv("TAOS_A2A_BUS_ID")
        world["app"].state.config.a2a = cfg
        async with _human(world) as c:
            resp = await c.post(URL)
        assert resp.status_code == 503
        assert "bus id not configured" in resp.text
        assert "assertion" not in resp.json()


def _mock_bus_post(payload):
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json.return_value = payload
    client = AsyncMock()
    client.post.return_value = resp
    ctx = AsyncMock()
    ctx.__aenter__ = AsyncMock(return_value=client)
    ctx.__aexit__ = AsyncMock(return_value=False)
    return ctx, client


@pytest.mark.asyncio
class TestHumanSend:
    async def _send(self, world, token):
        ctx, client = _mock_bus_post({"id": 1, "from": "x", "thread": "general"})
        with patch(_BUS_PATCH, return_value=ctx):
            async with _bearer(world, token) as c:
                resp = await c.post(
                    "/api/a2a/bus/send",
                    json={"thread": "general", "body": "hi", "from": "@impostor"},
                )
        return resp, client

    async def test_from_equals_sub_and_assertion_forwarded(self, world):
        async with _human(world) as c:
            tok = (await c.post(URL)).json()["assertion"]
        resp, client = await self._send(world, tok)
        assert resp.status_code == 200, resp.text
        sent = client.post.call_args.kwargs
        assert sent["json"]["from"] == f"human:{world['uid']}"
        assert sent["headers"] == {"Authorization": f"Bearer {tok}"}

    async def test_legacy_never_expiring_assertion_refused(self, world):
        priv, _ = world["app"].state.agent_registry_keypair
        legacy = mint_registry_token(world["uid"], priv, principal_type="human")
        resp, client = await self._send(world, legacy)
        assert resp.status_code == 401
        assert not client.post.called

    async def test_wrong_audience_refused(self, world):
        priv, _ = world["app"].state.agent_registry_keypair
        now = int(time.time())
        tok = mint_registry_token(
            f"human:{world['uid']}", priv, principal_type="human",
            iat=now, exp=now + 600, aud="some-other-bus",
        )
        resp, _ = await self._send(world, tok)
        assert resp.status_code == 401

    async def test_over_cap_lifetime_refused(self, world):
        priv, _ = world["app"].state.agent_registry_keypair
        now = int(time.time())
        tok = mint_registry_token(
            f"human:{world['uid']}", priv, principal_type="human",
            iat=now, exp=now + 901, aud=BUS_ID,
        )
        resp, _ = await self._send(world, tok)
        assert resp.status_code == 401


@pytest.mark.asyncio
async def test_accepted_token_is_handed_over_once(app):
    """GET /api/agents/auth-requests/{id}: the token is returned on the first
    successful poll only."""
    store = app.state.auth_requests
    if store._db is None:
        await store.init()
    rec = await store.create(identity_claim="x", framework="f", requested_scopes=["a"])
    await store.set_decision(
        rec["id"], "accepted", canonical_id="cid-1", token="a.b.c", decided_by="admin"
    )
    app.state._startup_complete = True
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        first = (await c.get(f"/api/agents/auth-requests/{rec['id']}")).json()
        second = (await c.get(f"/api/agents/auth-requests/{rec['id']}")).json()
    assert first["token"] == "a.b.c"
    assert first["status"] == "accepted" and first["canonical_id"] == "cid-1"
    assert "token" not in second
    assert second["status"] == "accepted" and second["canonical_id"] == "cid-1"
    assert await store.claim_token(rec["id"]) is None
