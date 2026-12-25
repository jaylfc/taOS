from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.account_cleanup import remove_account_devices
from tinyagentos.device_store import DeviceStore


def _device_token(device: dict) -> str:
    for key in ("scoped_token", "token"):
        if key in device:
            return device[key]
    raise AssertionError(f"no token in device row: {list(device)}")


def _user_id(app, username: str) -> str:
    for record in app.state.auth.list_users():
        if record["username"] == username:
            return record["id"]
    raise AssertionError(f"no such user: {username}")


@pytest_asyncio.fixture
async def auth_client(app):
    """A client with the stores a route needs initialised and CSRF hooking on."""
    store = app.state.metrics
    if store._db is not None:
        await store.close()
    await store.init()
    notif_store = app.state.notifications
    if notif_store._db is not None:
        await notif_store.close()
    await notif_store.init()
    await app.state.qmd_client.init()
    secrets_store = app.state.secrets
    if secrets_store._db is not None:
        await secrets_store.close()
    await secrets_store.init()
    scheduler = app.state.scheduler
    if scheduler._db is not None:
        await scheduler.close()
    await scheduler.init()
    channel_store = app.state.channels
    if channel_store._db is not None:
        await channel_store.close()
    await channel_store.init()
    relationship_mgr = app.state.relationships
    if relationship_mgr._db is not None:
        await relationship_mgr.close()
    await relationship_mgr.init()
    agent_registry = app.state.agent_registry
    if agent_registry._db is not None:
        await agent_registry.close()
    await agent_registry.init()
    agent_grants = app.state.agent_grants
    if agent_grants._db is not None:
        await agent_grants.close()
    await agent_grants.init()
    await app.state.coding_live_store.init()
    device_store = app.state.device_store
    if device_store._db is not None:
        await device_store.close()
    await device_store.init()
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        event_hooks=csrf_event_hooks(),
    ) as c:
        yield c
    await app.state.coding_live_store.close()
    await relationship_mgr.close()
    await channel_store.close()
    await scheduler.close()
    await secrets_store.close()
    await notif_store.close()
    await store.close()
    await app.state.qmd_client.close()
    await app.state.http_client.aclose()
    await agent_grants.close()
    await agent_registry.close()
    await device_store.close()


def _device_token(device: dict) -> str:
    for key in ("scoped_token", "token"):
        if key in device:
            return device[key]
    raise AssertionError(f"no token in device row: {list(device)}")


class TestRemoveUser:
    @pytest.mark.asyncio
    async def test_removes_all_devices_of_one_account(self, tmp_path):
        store = DeviceStore(tmp_path / "devices.db")
        await store.init()
        try:
            alice = await store.register(user_id="u1", platform="android", push_token="tok-a")
            alice2 = await store.register(user_id="u1", platform="ios", push_token="")
            await store.block(alice2["device_id"])
            bob = await store.register(user_id="u2", platform="android", push_token="tok-b")

            assert await store.remove_user("u1") == 2
            assert await store.get(alice["device_id"]) is None
            assert await store.get(bob["device_id"]) is not None
        finally:
            await store.close()

    @pytest.mark.asyncio
    async def test_empty_user_id_deletes_nothing(self, tmp_path):
        store = DeviceStore(tmp_path / "devices.db")
        await store.init()
        try:
            await store.register(user_id="u1", platform="android", push_token="tok-a")
            await store.register(user_id="", platform="android", push_token="tok-orphan")

            assert await store.remove_user("") == 0
            assert await store.remove_user("u1") == 1
            assert len(await store.list_for_user("")) == 1
        finally:
            await store.close()


class TestRouteDeleteUser:
    async def _make_user(self, client, admin_cookies, username):
        add = await client.post("/auth/users", json={"username": username}, cookies=admin_cookies)
        assert add.status_code == 200, add.text
        invite = add.json()["invite_code"]
        done = await client.post(
            "/auth/complete",
            json={
                "username": username,
                "invite_code": invite,
                "full_name": username.title(),
                "email": "",
                "password": f"{username}pass",
                "auto_login": False,
            },
        )
        assert done.status_code == 200, done.text
        return await client.post(
            "/auth/login",
            json={"username": username, "password": f"{username}pass", "auto_login": False},
        )

    @pytest.mark.asyncio
    async def test_delete_user_removes_devices_and_browser_alerts(self, app, auth_client, tmp_path):
        await app.state.notif_push_store.init()
        setup = await auth_client.post(
            "/auth/setup",
            json={"username": "admin", "full_name": "Admin", "email": "", "password": "adminpass", "auto_login": False},
        )
        assert setup.status_code == 200
        admin = await auth_client.post(
            "/auth/login",
            json={"username": "admin", "password": "adminpass", "auto_login": False},
        )
        admin_cookies = admin.cookies

        member = await self._make_user(auth_client, admin_cookies, "carol")
        member_cookies = member.cookies

        device = await auth_client.post(
            "/api/devices/register",
            json={"platform": "android", "push_token": "https://fcm.googleapis.com/fcm/send/abc", "display_name": "carol-phone"},
            cookies=member_cookies,
        )
        assert device.status_code == 200, device.text
        carol_token = _device_token(device.json())

        endpoint = "https://updates.push.services.example/xyz"
        sub = await auth_client.post(
            "/api/notifications/push/subscribe",
            json={
                "subscription": {
                    "endpoint": endpoint,
                    "keys": {"p256dh": "pub", "auth": "auth"},
                }
            },
            cookies=member_cookies,
        )
        assert sub.status_code == 200, sub.text

        admin_sub = await auth_client.post(
            "/api/notifications/push/subscribe",
            json={
                "subscription": {
                    "endpoint": "https://updates.push.services.example/admin-xyz",
                    "keys": {"p256dh": "pub", "auth": "auth"},
                }
            },
            cookies=admin_cookies,
        )
        assert admin_sub.status_code == 200, admin_sub.text

        admin_device = await auth_client.post(
            "/api/devices/register",
            json={"platform": "ios", "push_token": "", "display_name": "admin-ipad"},
            cookies=admin_cookies,
        )
        assert admin_device.status_code == 200, admin_device.text

        carol_id = _user_id(app, "carol")
        admin_id = _user_id(app, "admin")
        store = app.state.device_store
        carol_devices = await store.list_for_user(carol_id)
        assert len(carol_devices) == 1
        admin_devices = await store.list_for_user(admin_id)
        assert len(admin_devices) == 1

        resp = await auth_client.delete("/auth/users/carol", cookies=admin_cookies)
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"ok": True}

        assert await store.list_for_user(carol_id) == []
        assert await store.list_for_user(admin_id) == admin_devices

        push_store = app.state.notif_push_store
        assert await push_store.list_all_for_user(carol_id) == []
        assert len(await push_store.list_all_for_user(admin_id)) == 1

        # The phone's key opens nothing any more.
        authed = AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {carol_token}"},
        )
        try:
            reply = await authed.get("/api/devices")
            assert reply.status_code == 401
        finally:
            await authed.aclose()


class TestCleanupGuarded:
    @pytest.mark.asyncio
    async def test_store_failure_still_returns_ok_and_removes_alerts(self, app, auth_client):
        await app.state.notif_push_store.init()
        await auth_client.post(
            "/auth/setup",
            json={"username": "admin", "full_name": "Admin", "email": "", "password": "adminpass", "auto_login": False},
        )
        admin = await auth_client.post(
            "/auth/login",
            json={"username": "admin", "password": "adminpass", "auto_login": False},
        )
        cookies = admin.cookies

        add = await auth_client.post("/auth/users", json={"username": "dave"}, cookies=cookies)
        invite = add.json()["invite_code"]
        done = await auth_client.post(
            "/auth/complete",
            json={"username": "dave", "invite_code": invite, "full_name": "Dave", "email": "", "password": "davepass", "auto_login": False},
        )
        assert done.status_code == 200
        dave = await auth_client.post(
            "/auth/login",
            json={"username": "dave", "password": "davepass", "auto_login": False},
        )
        dave_cookies = dave.cookies

        await auth_client.post(
            "/api/notifications/push/subscribe",
            json={"subscription": {"endpoint": "https://push.example/xyz", "keys": {"p256dh": "p", "auth": "a"}}},
            cookies=dave_cookies,
        )
        dave_id = _user_id(app, "dave")

        original = app.state.device_store.remove_user

        async def boom(_user_id: str) -> int:
            raise RuntimeError("store down")

        app.state.device_store.remove_user = boom
        try:
            resp = await auth_client.delete("/auth/users/dave", cookies=cookies)
        finally:
            app.state.device_store.remove_user = original

        assert resp.status_code == 200
        assert resp.json() == {"ok": True}
        assert await app.state.notif_push_store.list_all_for_user(dave_id) == []


class TestRemoveAccountDevices:
    @pytest.mark.asyncio
    async def test_empty_user_id_does_nothing(self, tmp_path):
        store = DeviceStore(tmp_path / "devices.db")
        await store.init()
        try:
            await store.register(user_id="u1", platform="android", push_token="tok-a")
            state = type("State", (), {"device_store": store, "notif_push_store": None})()
            await remove_account_devices(state, "")
            assert len(await store.list_for_user("u1")) == 1
        finally:
            await store.close()

    @pytest.mark.asyncio
    async def test_missing_stores_are_skipped(self, tmp_path):
        store = DeviceStore(tmp_path / "devices.db")
        await store.init()
        try:
            await store.register(user_id="u1", platform="android", push_token="tok-a")
            state = type("State", (), {"device_store": store, "notif_push_store": None})()
            await remove_account_devices(state, "u1")
            assert store.list_for_user is not None
            assert await store.list_for_user("u1") == []
        finally:
            await store.close()


class TestDeviceStoreRemovesBlocked:
    @pytest.mark.asyncio
    async def test_blocked_rows_go_too(self, tmp_path):
        store = DeviceStore(tmp_path / "devices.db")
        await store.init()
        try:
            blocked = await store.register(user_id="u1", platform="android", push_token="tok-a")
            await store.block(blocked["device_id"])
            assert await store.remove_user("u1") == 1
            assert await store.get(blocked["device_id"]) is None
        finally:
            await store.close()