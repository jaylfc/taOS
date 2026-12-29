# ruff: noqa: F811  (pytest fixtures imported from guard_support)
"""On a single-password install the one signed-in person is the administrator."""
from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from guard_support import _bearer, init_stores
from test_guard_archive import _archive
from test_guard_system_agent import _stub_agent, _turn
from test_guard_userspace_apps import _install, _pkg

pytestmark = pytest.mark.asyncio


async def test_single_password_owner_keeps_the_administrator_routes(app, monkeypatch):
    app.state.auth.set_password("legacypass123")
    app.state._startup_complete = True
    await init_stores(app, "userspace_apps")
    await _stub_agent(app, monkeypatch)
    _archive(app)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           event_hooks=csrf_event_hooks()) as c:
        login = await c.post("/auth/login", json={"password": "legacypass123"})
        assert login.status_code == 200, login.text

        r = await c.post("/api/channel-hub/disconnect",
                         json={"platform": "matrix", "agent_name": "nobody"})
        assert r.status_code not in (401, 403), r.text
        assert (await _install(c, _pkg("mine"))).status_code == 200
        assert (await c.post("/api/userspace-apps/mine/disable")).status_code == 200
        assert (await c.delete("/api/userspace-apps/mine")).status_code == 200
        r = await c.post("/api/taos-agent/chat", json=_turn("hi"))
        assert r.status_code == 200 and "ran" in r.text, r.text
        r = await c.post("/api/taos-agent/attachments/upload", files={"file": ("a.txt", b"a")})
        assert r.status_code == 200, r.text
        assert (await c.get("/api/archive/events")).status_code == 200

    # An agent token on the same install is still refused.
    agent = _bearer(app, app.state.auth.mint_agent_local_token("some-agent"))
    assert (await agent.get("/api/archive/events")).status_code in (401, 403)
    assert (await _install(agent, _pkg("theirs"))).status_code in (401, 403)


async def test_single_password_owner_keeps_their_notifications(app):
    app.state.auth.set_password("legacypass123")
    app.state._startup_complete = True
    await init_stores(app, "notifications")
    await app.state.notifications.add(title="BROADCAST-NOTE", message="m")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           event_hooks=csrf_event_hooks()) as c:
        assert (await c.get("/api/notifications")).status_code == 401
        login = await c.post("/auth/login", json={"password": "legacypass123"})
        assert login.status_code == 200, login.text
        for url in ("/api/notifications", "/api/dashboard/activity"):
            r = await c.get(url)
            assert r.status_code == 200 and "BROADCAST-NOTE" in r.text, f"{url}: {r.text}"
        assert (await c.post("/api/notifications/read-all")).status_code == 200
        assert all(n["read"] for n in (await c.get("/api/notifications")).json())
