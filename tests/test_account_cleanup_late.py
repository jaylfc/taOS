"""Something is stored for a person at the very moment their account goes."""
from __future__ import annotations

import pytest
from account_cleanup_helper import make_user, signed_client, user_id_of  # noqa: F401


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
        member = await make_user(client, admin.cookies, "carol")
        return admin.cookies, member.cookies, user_id_of(app, "carol")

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
    @pytest.mark.parametrize("again", [False, True])
    async def test_a_late_browser_alert_goes_also_when_the_alerts_cannot_be_listed(
            self, app, auth_client, monkeypatch, again):
        """The sweep cannot see the late row, so the row itself is removed, also a renewed one."""
        admin, carol, carol_id = await self._carol(app, auth_client)
        store = app.state.notif_push_store
        endpoint = "https://push.example/late"
        if again:
            await store.upsert(user_id=carol_id, endpoint=endpoint, p256dh="old", auth="old")
        write, listed = store.upsert, store.list_all_for_user

        async def unlisted(_user_id):
            raise RuntimeError("disk gone")

        async def late(**kwargs):
            gone = await auth_client.delete("/auth/users/carol", cookies=admin)
            assert gone.status_code == 200
            await write(**kwargs)
            monkeypatch.setattr(store, "list_all_for_user", unlisted)

        monkeypatch.setattr(store, "upsert", late)
        resp = await auth_client.post(
            "/api/notifications/push/subscribe",
            json={"subscription": {"endpoint": endpoint, "keys": {"p256dh": "p", "auth": "a"}}},
            cookies=carol,
        )

        assert resp.status_code == 401, resp.text
        assert await listed(carol_id) == []

    @pytest.mark.asyncio
    async def test_the_answer_stays_the_same_when_the_late_alert_cannot_be_removed(
            self, app, auth_client, monkeypatch):
        admin, carol, _ = await self._carol(app, auth_client)
        store = app.state.notif_push_store
        self._remove_first(monkeypatch, auth_client, admin, store, "upsert")
        tried = []

        async def broken(_user_id, endpoint):
            tried.append(endpoint)
            raise RuntimeError("disk gone")

        monkeypatch.setattr(store, "delete_for_user", broken)
        resp = await auth_client.post(
            "/api/notifications/push/subscribe",
            json={"subscription": {"endpoint": "https://push.example/late", "keys": {"p256dh": "p", "auth": "a"}}},
            cookies=carol,
        )

        assert resp.status_code == 401, resp.text
        assert tried == ["https://push.example/late"] * 2  # by the sweep, then on its own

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

    @pytest.mark.asyncio
    async def test_a_pairing_saved_but_not_read_back_is_not_left_waiting(self, app, client, monkeypatch):
        """The approval is written, then the store breaks off: the phone is told no."""
        pid, decision = await _open_pairing(client)
        requests = app.state.device_pair_requests
        decide, saved = requests.set_decision, []

        async def broken(*args, **kwargs):
            saved.append((await decide(*args, **kwargs))["status"])
            raise RuntimeError("disk gone")

        monkeypatch.setattr(requests, "set_decision", broken)
        await client.post(f"/api/decisions/{decision['id']}/answer", json={"value": "approve"})
        assert saved == ["accepted"]

        poll = (await client.get(f"/api/devices/pair-requests/{pid}")).json()
        assert poll["status"] == "denied" and poll["reason"] == "denied"
        assert "device" not in poll and "scoped_token" not in poll

    @pytest.mark.asyncio
    async def test_an_account_removed_right_after_the_approval_ends_the_pairing(self, app, client):
        pid, decision = await _open_pairing(client)
        await client.post(f"/api/decisions/{decision['id']}/answer", json={"value": "approve"})
        assert (await app.state.device_pair_requests.get(pid))["status"] == "accepted"
        assert await app.state.device_store.remove_user(decision["user_id"]) == 1

        poll = (await client.get(f"/api/devices/pair-requests/{pid}")).json()
        assert poll["status"] == "denied" and "scoped_token" not in poll


class TestTheAccountCannotBeLookedUp:
    """Only the one new thing goes, and the answer says to try again."""

    @pytest.fixture
    def unreadable(self, monkeypatch):
        asked = []

        def broken(_state, user_id):
            asked.append(user_id)
            raise OSError("account file unreadable")

        monkeypatch.setattr("tinyagentos.account_cleanup.account_gone", broken)
        return asked

    @pytest.mark.asyncio
    async def test_a_device(self, app, client, unreadable):
        store = app.state.device_store
        owner = app.state.auth.list_users()[0]["id"]
        older = await store.register(user_id=owner, platform="android")

        resp = await client.post("/api/devices/register", json={"platform": "ios"})

        assert unreadable == [owner]
        assert resp.status_code == 503, resp.text
        assert "scoped_token" not in resp.text
        assert [d["device_id"] for d in await store.list_for_user(owner)] == [older["device_id"]]

    @pytest.mark.asyncio
    async def test_a_browser_alert(self, app, client, unreadable):
        store = app.state.notif_push_store
        await store.init()
        owner = app.state.auth.list_users()[0]["id"]
        await store.upsert(user_id=owner, endpoint="https://push.example/old", p256dh="p", auth="a")

        resp = await client.post(
            "/api/notifications/push/subscribe",
            json={"subscription": {"endpoint": "https://push.example/new", "keys": {"p256dh": "p", "auth": "a"}}})

        assert unreadable == [owner]
        assert resp.status_code == 503, resp.text
        assert [r["endpoint"] for r in await store.list_all_for_user(owner)] == ["https://push.example/old"]

    @pytest.mark.asyncio
    async def test_a_browser_alert_that_was_there_before_stays_as_it_was(self, app, client, unreadable):
        store = app.state.notif_push_store
        await store.init()
        owner = app.state.auth.list_users()[0]["id"]
        await store.upsert(user_id=owner, endpoint="https://push.example/old", p256dh="p", auth="a")
        before = await store.list_all_for_user(owner)

        resp = await client.post(
            "/api/notifications/push/subscribe",
            json={"subscription": {"endpoint": "https://push.example/old", "keys": {"p256dh": "p2", "auth": "a2"}}})

        assert unreadable == [owner]
        assert resp.status_code == 503, resp.text
        assert await store.list_all_for_user(owner) == before

    @pytest.mark.asyncio
    async def test_a_cast(self, app, client, unreadable, monkeypatch):
        owner = app.state.auth.list_users()[0]["id"]

        async def view_exists(_app, kind, view_id):
            return {"user_id": owner}

        monkeypatch.setattr("tinyagentos.routes.cast.view_exists", view_exists)
        casts, minted = app.state.cast_tokens, []
        mint = casts.mint
        older = mint(user_id=owner, view_kind="canvas", view_id="v0", device_id="tv")[0]
        monkeypatch.setattr(casts, "mint", lambda **kw: minted.append(mint(**kw)) or minted[-1])

        resp = await client.post("/api/cast/sessions", json={"view": "canvas:v1", "device_id": "tv"})

        assert unreadable == [owner] and len(minted) == 1
        assert resp.status_code == 503, resp.text
        assert "token" not in resp.json()
        assert casts.resolve(minted[0][0]) is None
        assert casts.resolve(older) is not None
