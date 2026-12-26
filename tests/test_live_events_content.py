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
    await asyncio.sleep(0.05)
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


def _make_app(*, bus: EventBus, secrets_store=None, channels_store=None, desktop_store=None, skills_store=None, library_store=None, agent_browsers=None, config=None, auth=None):
    from fastapi import FastAPI

    from tinyagentos.routes.secrets import router as secrets_router
    from tinyagentos.routes.channels import router as channels_router
    from tinyagentos.routes.desktop import router as desktop_router
    from tinyagentos.routes.skills import router as skills_router
    from tinyagentos.routes.memory import router as memory_router
    from tinyagentos.routes.library import router as library_router
    from tinyagentos.routes.images import router as images_router
    from tinyagentos.routes.agent_browsers import router as agent_browsers_router
    from tinyagentos.live_changes import publish_live_change

    app = FastAPI()
    app.state.event_bus = bus
    app.state.secrets = secrets_store
    app.state.channels = channels_store
    app.state.desktop_settings = desktop_store
    app.state.skills = skills_store
    app.state.library_store = library_store
    app.state.agent_browsers = agent_browsers
    app.state.auth = auth or _FakeAuth()
    app.state.config = config or type("C", (), {"agents": [], "memory_url": "http://127.0.0.1:1"})()
    app.state.agent_memory_dir = None
    app.state.qmd_client = type("Q", (), {"base_url": "http://127.0.0.1:1"})()
    app.state.http_client = None

    def _wire(store, default_include_admins=True):
        if store and hasattr(store, "set_change_notifier"):
            async def _notify(*, kind, user_ids=None, include_admins=default_include_admins, payload=None):
                await publish_live_change(app.state, kind=kind, user_ids=user_ids, include_admins=include_admins, payload=payload)
            store.set_change_notifier(_notify)

    _wire(secrets_store)
    _wire(channels_store)
    _wire(desktop_store)
    _wire(skills_store)
    _wire(library_store)
    _wire(agent_browsers)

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
    app.include_router(memory_router)
    app.include_router(library_router)
    app.include_router(images_router)
    app.include_router(agent_browsers_router)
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


@pytest.mark.asyncio
async def test_memory_change_publishes_to_person_only(bus):
    from tinyagentos.routes import memory as memory_route

    async def fake_require(_request, _agent):
        return None
    async def fake_qmd(_request):
        return None

    # monkeypatch the qmd call to avoid external service
    async def fake_post(*args, **kwargs):
        class R:
            def raise_for_status(self): return None
            def json(self): return {"stored": True}
        return R()

    class FakeHttp:
        post = staticmethod(fake_post)

    app = _make_app(bus=bus, config=type("C", (), {"agents": [{"name": "myagent"}], "memory_url": "http://127.0.0.1:1"})())
    app.state.http_client = FakeHttp()
    app.state.agent_memory_dir = __import__('pathlib').Path('/tmp/taos-mem-test')
    app.state.agent_memory_dir.mkdir(parents=True, exist_ok=True)
    app.state.qmd_client = type("Q", (), {"base_url": "http://127.0.0.1:1"})()

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(memory_route, "_require_session_agent_access", fake_require)
    monkeypatch.setattr(memory_route, "_require_qmd_dbpath", fake_qmd)
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.post("/api/memory/remember", json={"text": "hello", "agent": "myagent", "title": "t"})
            assert r.status_code == 200
        events = await _drain(bus, "user:admin-1")
        mem = [e for e in events if e.kind == "memory.changed"]
        assert len(mem) == 1
        assert mem[0].payload.get("agent") == "myagent"
        other = await _drain(bus, "user:someone-else")
        assert not any(e.kind == "memory.changed" for e in other)
    finally:
        monkeypatch.undo()


class _FakeLibraryStore:
    def __init__(self):
        self.items = {}
        self._jobs = {"j1": {"id": "j1", "item_id": "i1", "state": "error"}}
        self._on_change = None
    def set_change_notifier(self, notifier):
        self._on_change = notifier
    async def create_item(self, **kw):
        item_id = "item-1"
        self.items[item_id] = {"id": item_id, **kw}
        if self._on_change:
            await self._on_change(kind="library.changed", include_admins=True, payload={"id": item_id})
        return item_id
    async def get_item(self, item_id):
        return self.items.get(item_id)
    async def delete_item(self, item_id):
        self.items.pop(item_id, None)
    async def get_artifacts(self, item_id):
        return []
    async def get_item_jobs(self, item_id):
        return []
    async def list_jobs(self, state=None, limit=100):
        return list(self._jobs.values())
    async def get_job(self, job_id):
        return self._jobs.get(job_id)
    async def update_job(self, job_id, **kw):
        self._jobs[job_id].update(kw)
        if self._on_change:
            await self._on_change(kind="library.changed", include_admins=True, payload={"id": self._jobs[job_id].get("item_id")})
    async def list_items(self, **kw):
        return []
    async def update_item(self, *a, **kw):
        return None
    async def create_job(self, *a, **kw):
        return "j2"
    async def list_rules(self):
        return []
    async def create_rule(self, **kw):
        return "r1"
    async def delete_rule(self, rule_id):
        return None
    async def get_rule(self, rule_id):
        return None
    async def get_setting(self, *a, **kw):
        return None
    async def set_setting(self, *a, **kw):
        return None


@pytest.mark.asyncio
async def test_library_change_publishes_on_ingest(bus, tmp_path, monkeypatch):
    from tinyagentos.routes import library as library_route
    store = _FakeLibraryStore()
    async def fake_run_pipeline(*a, **kw):
        return None
    monkeypatch.setattr(library_route, "run_pipeline", fake_run_pipeline)
    app = _make_app(bus=bus, library_store=store)
    app.state.data_dir = str(tmp_path)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post("/api/library/ingest", data={"url": "https://example.com/doc", "title": "Doc"})
        assert r.status_code == 202
    await asyncio.sleep(0.05)
    events = await _drain(bus, "user:admin-1")
    lib = [e for e in events if e.kind == "library.changed"]
    assert len(lib) >= 1
    assert lib[0].payload.get("id") == "item-1"
    other = await _drain(bus, "user:someone-else")
    assert not any(e.kind == "library.changed" for e in other)


@pytest.mark.asyncio
async def test_images_change_publishes_on_delete(bus, tmp_path):
    # create a fake image file in the expected location
    img_dir = tmp_path / "workspace" / "users" / "admin-1" / "images" / "generated"
    img_dir.mkdir(parents=True)
    (img_dir / "pic.png").write_bytes(b"x")
    (img_dir / "pic.json").write_text("{}")
    app = _make_app(bus=bus)
    app.state.config_path = str(tmp_path / "config.yaml")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.delete("/api/images/pic.png")
        assert r.status_code == 200
    events = await _drain(bus, "user:admin-1")
    imgs = [e for e in events if e.kind == "images.changed"]
    assert len(imgs) == 1
    assert imgs[0].payload.get("id") == "pic.png"
    other = await _drain(bus, "user:someone-else")
    assert not any(e.kind == "images.changed" for e in other)


class _FakeAgentBrowsers:
    def __init__(self):
        self._on_change = None
    def set_change_notifier(self, notifier):
        self._on_change = notifier
    async def list_profiles(self, agent_name=None):
        return []
    async def create_profile(self, profile_name, agent_name=None, node="local"):
        profile = {"id": "p1", "profile_name": profile_name, "agent_name": agent_name, "node": node}
        if self._on_change:
            await self._on_change(kind="agent_browsers.changed", include_admins=True, payload={"id": "p1"})
        return profile
    async def delete_profile(self, profile_id):
        if self._on_change:
            await self._on_change(kind="agent_browsers.changed", include_admins=True, payload={"id": profile_id})
        return True


@pytest.mark.asyncio
async def test_agent_browsers_change_publishes_to_admin(bus):
    app = _make_app(bus=bus, agent_browsers=_FakeAgentBrowsers())
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.post("/api/agent-browsers/profiles", json={"profile_name": "p", "node": "local"})
        assert r.status_code == 200
    events = await _drain(bus, "user:admin-1")
    ev = [e for e in events if e.kind == "agent_browsers.changed"]
    assert len(ev) == 1
    assert ev[0].payload.get("id") == "p1"
    other = await _drain(bus, "user:someone-else")
    assert not any(e.kind == "agent_browsers.changed" for e in other)
