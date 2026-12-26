"""Live-change events for Settings/Secrets/Channels/Memory/Library/Images/skills/agent browsers.

One event per change, right people only, secrets.changed carries no name or value.
"""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos.auth import AuthManager
from tinyagentos.channels import ChannelStore
from tinyagentos.desktop_settings import DesktopSettingsStore
from tinyagentos.events.bus import EventBus
from tinyagentos.secrets import SecretsStore
from tinyagentos.skills import SkillStore


async def _drain(bus: EventBus, channel: str) -> list:
    q = await bus.subscribe(channel)
    # give any pending publish tasks a moment
    await asyncio.sleep(0)
    items = []
    while not q.empty():
        items.append(q.get_nowait())
    await bus.unsubscribe(channel, q)
    return items


@pytest_asyncio.fixture
async def bus():
    return EventBus()


@pytest_asyncio.fixture
async def secrets_store(tmp_path):
    s = SecretsStore(tmp_path / "secrets.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def channels_store(tmp_path):
    s = ChannelStore(tmp_path / "channels.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def desktop_store(tmp_path):
    s = DesktopSettingsStore(tmp_path / "desktop.db")
    await s.init()
    yield s
    await s.close()


@pytest_asyncio.fixture
async def skills_store(tmp_path):
    s = SkillStore(tmp_path / "skills.db")
    await s.init()
    yield s
    await s.close()


class _FakeAuth:
    def list_users(self):
        return [{"id": "admin-1", "is_admin": True, "username": "admin"}]


def _make_app(*, bus: EventBus, secrets_store=None, channels_store=None, desktop_store=None, skills_store=None, auth=None):
    from fastapi import FastAPI

    from tinyagentos.routes.secrets import router as secrets_router
    from tinyagentos.routes.channels import router as channels_router
    from tinyagentos.routes.desktop import router as desktop_router
    from tinyagentos.routes.skills import router as skills_router

    app = FastAPI()
    app.state.event_bus = bus
    app.state.secrets = secrets_store
    app.state.channels = channels_store
    app.state.desktop_settings = desktop_store
    app.state.skills = skills_store
    app.state.auth = auth or _FakeAuth()
    app.state.config = type("C", (), {"agents": []})()

    @app.middleware("http")
    async def _auth(request, call_next):
        request.state.user_id = "admin-1"
        request.state.is_admin = True
        request.state.via = "cookie"
        return await call_next(request)

    app.include_router(secrets_router)
    app.include_router(channels_router)
    app.include_router(desktop_router)
    app.include_router(skills_router)
    return app


@pytest.mark.asyncio
async def test_secrets_change_publishes_id_only_to_admin(bus, secrets_store):
    app = _make_app(bus=bus, secrets_store=secrets_store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post("/api/secrets", json={"name": "MY_KEY", "value": "supersecret", "category": "api-key"})
        assert r.status_code == 200
        sid = r.json()["id"]

    # drain admin channel
    events = await _drain(bus, "user:admin-1")
    sec = [e for e in events if e.kind == "secrets.changed"]
    assert len(sec) == 1
    sec = sec[0]
    # must carry id only, never name or value
    assert sec.payload.get("id") == sid
    assert "name" not in sec.payload
    assert "value" not in sec.payload
    assert "MY_KEY" not in str(sec.payload)
    assert "supersecret" not in str(sec.payload)

    # non-admin must not receive
    other = await _drain(bus, "user:someone-else")
    assert not any(e.kind == "secrets.changed" for e in other)


@pytest.mark.asyncio
async def test_channels_change_publishes_to_admin(bus, channels_store):
    app = _make_app(bus=bus, channels_store=channels_store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post("/api/channels", json={"agent_name": "a1", "type": "telegram", "config": {"botToken": "x"}})
        assert r.status_code == 200
    events = await _drain(bus, "user:admin-1")
    assert any(e.kind == "channels.changed" for e in events)
    other = await _drain(bus, "user:someone-else")
    assert not any(e.kind == "channels.changed" for e in other)


@pytest.mark.asyncio
async def test_settings_change_publishes_to_admin(bus, desktop_store):
    app = _make_app(bus=bus, desktop_store=desktop_store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.put("/api/desktop/settings", json={"mode": "light"})
        assert r.status_code == 200
    events = await _drain(bus, "user:admin-1")
    assert any(e.kind == "settings.changed" for e in events)
    other = await _drain(bus, "user:someone-else")
    assert not any(e.kind == "settings.changed" for e in other)


@pytest.mark.asyncio
async def test_agent_skills_change_publishes_to_admin(bus, skills_store):
    # need an agent id that passes require_agent_access in this minimal app context;
    # we bypass by making the request admin via middleware.
    app = _make_app(bus=bus, skills_store=skills_store)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # pick a seeded skill
        skills = (await client.get("/api/skills")).json()["skills"]
        sid = skills[0]["id"]
        r = await client.post("/api/agents/myagent/skills", json={"skill_id": sid})
        assert r.status_code == 200
    events = await _drain(bus, "user:admin-1")
    assert any(e.kind == "agents.skills.changed" for e in events)
    other = await _drain(bus, "user:someone-else")
    assert not any(e.kind == "agents.skills.changed" for e in other)
