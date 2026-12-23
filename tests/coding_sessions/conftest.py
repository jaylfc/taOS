"""Fixtures for the coding sessions live list: real app, real middleware,
real credentials (session cookie, collector credential, device bearer)."""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks

PLAIN = "http://testserver:6969"
TLS = "https://testserver:6974"
SYNC = "/api/coding-sessions/collector/sync"
LIST = "/api/device/v1/coding-sessions"


class Clock:
    def __init__(self) -> None:
        self.t = 1_800_000_000.0

    def __call__(self) -> float:
        return self.t


class Live:
    """One install with an admin (from the `client` fixture) and a second person."""

    def __init__(self, app, admin):
        self.app = app
        self.admin = admin
        self.admin_id = app.state.auth.find_user("admin")["id"]

    def anon(self, base=PLAIN) -> AsyncClient:
        return AsyncClient(transport=ASGITransport(app=self.app), base_url=base)

    def person(self, username: str) -> tuple[str, AsyncClient]:
        auth = self.app.state.auth
        code = auth.add_user_invite(username, "admin")
        auth.complete_invite(username, code, username.title(), "", "testpass123")
        uid = auth.find_user(username)["id"]
        token = auth.create_session(user_id=uid, long_lived=True)
        return uid, AsyncClient(
            transport=ASGITransport(app=self.app), base_url=PLAIN,
            cookies={"taos_session": token}, event_hooks=csrf_event_hooks(),
        )

    async def collector(self, owner: AsyncClient, machine: str = "workbench", approve: bool = True) -> dict:
        r = await owner.post("/api/coding-sessions/collector/credentials", json={"machine": machine})
        assert r.status_code == 201, r.text
        made = r.json()
        if approve:
            r = await owner.post(
                f"/api/coding-sessions/collector/credentials/{made['collector_id']}/approve")
            assert r.status_code == 200, r.text
        return made

    async def sync(self, cred: str, body: dict):
        async with self.anon() as c:
            return await c.post(SYNC, json=body, headers=bearer(cred))

    async def device(self, user_id: str, *, right: bool = True, platform: str = "embedded") -> dict:
        from tinyagentos.device_scopes import default_scopes

        scopes = set(default_scopes(platform))
        if right:
            scopes.add("sessions:read")
        return await self.app.state.device_store.register(
            user_id=user_id, platform=platform, scopes=scopes)

    async def get_list(self, device: dict, base=TLS):
        async with self.anon(base) as c:
            return await c.get(LIST, headers=bearer(device["scoped_token"]))


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def row(tid="1", **over) -> dict:
    base = {
        "instance": "main", "run": "run-a", "id": tid, "tool": "claude",
        "project": "myproject", "state": "working", "state_since": "2026-12-22T10:00:00Z",
    }
    base.update(over)
    return base


def full(*rows) -> dict:
    return {"full": True, "sessions": list(rows)}


def delta(*rows, gone=()) -> dict:
    return {"full": False, "sessions": list(rows), "gone": list(gone)}


@pytest.fixture
def clock(monkeypatch):
    import tinyagentos.coding_live.store as live_store

    c = Clock()
    monkeypatch.setattr(live_store, "_clock", c)
    return c


@pytest_asyncio.fixture
async def live(app, client):
    # Lifespan-owned; the client fixture bypasses the lifespan.
    await app.state.coding_live_store.init()
    await app.state.app_containers.init()
    if app.state.cluster_pairing._db is None:
        await app.state.cluster_pairing.init()
    await app.state.order_pin_store.init()  # removing a person clears their PIN too
    app.state.device_tls_running = lambda: True  # set by the server runner
    yield Live(app, client)
    await app.state.order_pin_store.close()
    await app.state.app_containers.close()
    await app.state.coding_live_store.close()
