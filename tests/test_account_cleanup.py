from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks

from tinyagentos.account_cleanup import remove_account_devices
from tinyagentos.cast_tokens import CastTokenStore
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

        # The phone's key opens this now, and nothing any more afterwards.
        async def phone_asks():
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                                   headers={"Authorization": f"Bearer {carol_token}"}) as phone:
                return (await phone.get("/api/device/v1/activity")).status_code

        assert await phone_asks() == 200

        resp = await auth_client.delete("/auth/users/carol", cookies=admin_cookies)
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"ok": True}

        assert await store.list_for_user(carol_id) == []
        assert await store.list_for_user(admin_id) == admin_devices

        push_store = app.state.notif_push_store
        assert await push_store.list_all_for_user(carol_id) == []
        assert len(await push_store.list_all_for_user(admin_id)) == 1

        assert await phone_asks() == 401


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


async def _open_pairing(client):
    pair = (await client.post(
        "/api/devices/pair-requests", json={"platform": "ios", "display_name": "Phone"})).json()
    pid = pair["pair_request_id"]
    decision = next(
        d for d in (await client.get("/api/decisions")).json()["items"]
        if (d.get("metadata") or {}).get("pair_request_id") == pid)
    return pid, decision


class TestAddedWhileTheAccountGoes:
    """A request that began before the removal and stores its row after it."""

    async def _carol(self, app, client):
        await app.state.notif_push_store.init()
        await client.post(
            "/auth/setup",
            json={"username": "admin", "full_name": "Admin", "email": "", "password": "adminpass", "auto_login": False},
        )
        admin = await client.post(
            "/auth/login",
            json={"username": "admin", "password": "adminpass", "auto_login": False},
        )
        member = await TestRouteDeleteUser()._make_user(client, admin.cookies, "carol")
        return admin.cookies, member.cookies, _user_id(app, "carol")

    def _remove_first(self, monkeypatch, client, admin_cookies, store, name):
        """The whole removal runs just before *store* writes the new row."""
        write = getattr(store, name)
        answers = []

        async def late(*args, **kwargs):
            gone = await client.delete("/auth/users/carol", cookies=admin_cookies)
            answers.append(gone.status_code)
            return await write(*args, **kwargs)

        monkeypatch.setattr(store, name, late)
        return answers

    @pytest.mark.asyncio
    async def test_a_late_device_is_refused_and_not_kept(self, app, auth_client, monkeypatch):
        admin, carol, carol_id = await self._carol(app, auth_client)
        store = app.state.device_store
        answers = self._remove_first(monkeypatch, auth_client, admin, store, "register")

        resp = await auth_client.post(
            "/api/devices/register", json={"platform": "ios"}, cookies=carol)

        assert answers == [200]
        assert resp.status_code == 401, resp.text
        assert "scoped_token" not in resp.text
        assert await store.list_for_user(carol_id) == []

    @pytest.mark.asyncio
    async def test_a_late_browser_alert_is_refused_and_not_kept(self, app, auth_client, monkeypatch):
        admin, carol, carol_id = await self._carol(app, auth_client)
        store = app.state.notif_push_store
        answers = self._remove_first(monkeypatch, auth_client, admin, store, "upsert")

        resp = await auth_client.post(
            "/api/notifications/push/subscribe",
            json={"subscription": {"endpoint": "https://push.example/late", "keys": {"p256dh": "p", "auth": "a"}}},
            cookies=carol,
        )

        assert answers == [200]
        assert resp.status_code == 401, resp.text
        assert await store.list_all_for_user(carol_id) == []

    @pytest.mark.asyncio
    async def test_a_late_approved_pairing_gives_no_key(self, app, client, monkeypatch):
        pid, decision = await _open_pairing(client)
        owner, store, auth = decision["user_id"], app.state.device_store, app.state.auth
        write, accounts = store.register, auth.list_users
        made = []

        async def late(**kwargs):
            made.append(await write(**kwargs))
            others = [a for a in accounts() if a["id"] != owner] + [{"id": "someone-else"}]
            monkeypatch.setattr(auth, "list_users", lambda: others)
            return made[-1]

        monkeypatch.setattr(store, "register", late)
        await client.post(f"/api/decisions/{decision['id']}/answer", json={"value": "approve"})

        assert len(made) == 1 and made[0]["user_id"] == owner
        assert await store.get_by_token(made[0]["scoped_token"]) is None
        assert (await app.state.device_pair_requests.get(pid))["status"] == "denied"

    @pytest.mark.asyncio
    async def test_a_pairing_with_an_unreadable_account_gives_no_key(self, app, client, monkeypatch):
        pid, decision = await _open_pairing(client)
        store, write = app.state.device_store, app.state.device_store.register
        older = await write(user_id=decision["user_id"], platform="android")
        made = []

        async def late(**kwargs):
            made.append(await write(**kwargs))
            monkeypatch.setattr("tinyagentos.account_cleanup.account_gone", lambda *_: 1 / 0)
            return made[-1]

        monkeypatch.setattr(store, "register", late)
        await client.post(f"/api/decisions/{decision['id']}/answer", json={"value": "approve"})

        assert len(made) == 1
        assert await store.get_by_token(made[0]["scoped_token"]) is None
        assert (await app.state.device_pair_requests.get(pid))["status"] == "denied"
        # Not knowing is no reason to throw out the devices the person has.
        assert await store.get_by_token(older["scoped_token"]) is not None

    @pytest.mark.asyncio
    async def test_a_missing_account_file_removes_nothing(self, app, client, monkeypatch):
        pid, decision = await _open_pairing(client)
        store, auth = app.state.device_store, app.state.auth
        write = store.register
        older = await write(user_id=decision["user_id"], platform="android")
        made = []

        async def late(**kwargs):
            made.append(await write(**kwargs))
            auth._user_file.unlink()
            return made[-1]

        monkeypatch.setattr(store, "register", late)
        await client.post(f"/api/decisions/{decision['id']}/answer", json={"value": "approve"})

        assert len(made) == 1
        assert await store.get_by_token(made[0]["scoped_token"]) is None
        assert (await app.state.device_pair_requests.get(pid))["status"] == "denied"
        assert await store.get_by_token(older["scoped_token"]) is not None

    @pytest.mark.asyncio
    async def test_a_pairing_that_cannot_be_saved_leaves_no_key(self, app, client, monkeypatch):
        _pid, decision = await _open_pairing(client)
        store, requests = app.state.device_store, app.state.device_pair_requests
        write, made, tried = store.register, [], []

        async def keep(**kwargs):
            made.append(await write(**kwargs))
            return made[-1]

        async def fail(*args, **kwargs):
            tried.append(args)
            raise RuntimeError("disk full")

        monkeypatch.setattr(store, "register", keep)
        monkeypatch.setattr(requests, "set_decision", fail)
        await client.post(f"/api/decisions/{decision['id']}/answer", json={"value": "approve"})

        assert len(made) == 1 and len(tried) == 1
        assert await store.get_by_token(made[0]["scoped_token"]) is None

    @pytest.mark.asyncio
    async def test_a_late_cast_is_refused_and_not_kept(self, app, auth_client, monkeypatch):
        admin, carol, carol_id = await self._carol(app, auth_client)
        looked = []

        async def view_exists(_app, kind, view_id):
            looked.append(view_id)
            gone = await auth_client.delete("/auth/users/carol", cookies=admin)
            assert gone.status_code == 200, gone.text
            return {"user_id": carol_id}

        monkeypatch.setattr("tinyagentos.routes.cast.view_exists", view_exists)
        casts, minted = app.state.cast_tokens, []
        mint = casts.mint
        monkeypatch.setattr(casts, "mint", lambda **kw: minted.append(mint(**kw)) or minted[-1])
        resp = await auth_client.post(
            "/api/cast/sessions", json={"view": "canvas:v1", "device_id": "tv"}, cookies=carol)

        assert looked == ["v1"] and len(minted) == 1
        assert resp.status_code == 401, resp.text
        assert "token" not in resp.json()
        assert casts.resolve(minted[0][0]) is None


class TestCastsEnd:
    @pytest.mark.asyncio
    async def test_casts_of_the_person_and_to_their_devices_end(self, tmp_path):
        store = DeviceStore(tmp_path / "devices.db")
        await store.init()
        try:
            screen = await store.register(user_id="u1", platform="android")
            casts = CastTokenStore()

            def cast(user_id, device_id):
                return casts.mint(
                    user_id=user_id, view_kind="canvas", view_id="v", device_id=device_id)[0]

            own = cast("u1", "tv-in-the-hall")
            to_their_screen = cast("u2", screen["device_id"])
            other = cast("u2", "tv-in-the-hall")
            state = type("State", (), {
                "device_store": store, "notif_push_store": None, "cast_tokens": casts})()

            await remove_account_devices(state, "u1")

            assert casts.resolve(own) is None
            assert casts.resolve(to_their_screen) is None
            assert casts.resolve(other) is not None
        finally:
            await store.close()

    @pytest.mark.asyncio
    async def test_a_failing_cast_store_does_not_keep_the_alerts(self, app):
        push = app.state.notif_push_store
        await push.init()
        try:
            await push.upsert(user_id="u1", endpoint="https://push.example/a", p256dh="p", auth="a")

            class Broken:
                def revoke_for_user(self, user_id):
                    raise RuntimeError("casts down")

            state = type("State", (), {
                "device_store": None, "notif_push_store": push, "cast_tokens": Broken()})()
            await remove_account_devices(state, "u1")
            assert await push.list_all_for_user("u1") == []
        finally:
            await push.close()
