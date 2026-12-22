"""A new device has no credential: creating a pair request and polling it must
pass the sign-in gate, and nothing next to them may."""
import base64
import hashlib

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient


@pytest_asyncio.fixture
async def stranger(client, app):
    # ``client`` initialises the stores and creates the admin.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
class TestPairingWithoutCredential:
    async def test_create_and_poll(self, stranger):
        made = await _ask(stranger)
        assert made.status_code == 200
        poll = await stranger.get(
            f"/api/devices/pair-requests/{made.json()['pair_request_id']}", headers=_proof())
        assert poll.status_code == 200
        assert poll.json()["status"] == "pending"

    @pytest.mark.parametrize("method,path", [
        ("GET", "/api/devices"),
        ("GET", "/api/devices/pair-requests"),
        ("GET", "/api/devices/pair-requests/"),
        ("GET", "/api/devices/pair-requests/x/approve"),
        ("POST", "/api/devices/pair-requests/x"),
        ("DELETE", "/api/devices/pair-requests/x"),
        ("GET", "/api/devices/pair-requests-other"),
    ])
    async def test_nothing_else_opens(self, stranger, method, path):
        assert (await stranger.request(method, path)).status_code == 401


_BASE = "/api/devices/pair-requests"


def _from(app, address):
    """An anonymous caller at *address*."""
    return AsyncClient(
        transport=ASGITransport(app=app, client=(address, 40000)), base_url="http://test"
    )


def _secret(n=0):
    return bytes([n]) * 32


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _proof(n=0):
    return {"X-Taos-Pair-Secret": _b64(_secret(n))}


async def _ask(c, n=0, **body):
    return await c.post(_BASE, json={
        "platform": "embedded", "display_name": "Slate",
        "poll_secret_sha256": hashlib.sha256(_secret(n)).hexdigest(), **body})


async def _waiting(app):
    return len(await app.state.device_pair_requests.list_pending())


@pytest.mark.asyncio
class TestOnlyTheTwoCallsOpen:
    @pytest.mark.parametrize("method,path", [
        ("POST", _BASE + "/"),
        ("GET", _BASE + "/x/"),
        ("GET", _BASE + "/x%2Fapprove"),
        ("GET", _BASE + "/%2E%2E%2Fpair-requests"),
        ("POST", _BASE + "/%2E%2E"),
        ("HEAD", _BASE),
        ("HEAD", _BASE + "/x"),
        ("PUT", _BASE),
        ("PATCH", _BASE + "/x"),
        ("DELETE", _BASE),
    ])
    async def test_closed(self, stranger, method, path):
        assert (await stranger.request(method, path)).status_code == 401

    @pytest.mark.parametrize("method,path", [
        ("OPTIONS", _BASE),
        ("OPTIONS", _BASE + "/x"),
        ("GET", _BASE + "/%2E%2E"),
        ("GET", _BASE + "/."),
    ])
    async def test_harmless(self, stranger, app, method, path):
        r = await stranger.request(method, path)
        assert r.status_code in (401, 404, 405), r.text
        assert await _waiting(app) == 0

    async def test_a_page_in_somebodys_browser_cannot_post_without_json(self, stranger, app):
        for headers in ({}, {"content-type": "text/plain"}):
            r = await stranger.post(_BASE, content=b'{"platform": "embedded"}', headers=headers)
            assert r.status_code == 422, r.text
        assert await _waiting(app) == 0


@pytest.mark.asyncio
class TestAStrangerFillingTheList:
    async def test_one_address_cannot_fill_the_cap(self, stranger, app):
        async with _from(app, "198.51.100.1") as one, _from(app, "198.51.100.2") as other:
            for _ in range(3):
                assert (await _ask(one)).status_code == 200
            r = await _ask(one)
            assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1, r.text
            assert (await _ask(other)).status_code == 200

    async def test_full_cap_then_expiry(self, stranger, client, app):
        made = []
        for i in range(5):
            async with _from(app, f"198.51.100.{i}") as c:
                made.append((await _ask(c)).json()["pair_request_id"])
        async with _from(app, "198.51.100.99") as real:
            r = await _ask(real)
            assert r.status_code == 429 and "pending" in r.json()["detail"], r.text
            db = app.state.device_pair_requests._db
            await db.execute(
                "UPDATE device_pair_requests SET expires_at_ts = '2000-01-01T00:00:00+00:00'")
            await db.commit()
            assert (await real.get(f"{_BASE}/{made[0]}", headers=_proof())).json()["status"] == "expired"
            assert (await _ask(real)).status_code == 200
        # The expired requests' Decisions stay in the owner's list; approving
        # one mints nothing.
        items = (await client.get("/api/decisions")).json()["items"]
        stale = [d for d in items if (d.get("metadata") or {}).get("pair_request_id") in made]
        assert len(stale) == 5 and all(d["status"] == "pending" for d in stale)
        r = await client.post(f"/api/decisions/{stale[0]['id']}/answer", json={"value": "approve"})
        assert r.status_code == 200, r.text
        admin = app.state.auth.find_user("admin")["id"]
        assert await app.state.device_store.list_for_user(admin) == []

    async def test_a_signed_in_person_is_not_counted_by_address(self, client):
        for _ in range(4):
            assert (await _ask(client)).status_code == 200


@pytest.mark.asyncio
class TestTextFromAStranger:
    @pytest.mark.parametrize("name", [
        "two\nlines", "tab\there", "nul\x00byte", "bell\x07", "esc\x1b[2J",
        "right\u202eto-left", "zero\u200bwidth", "line\u2028separator",
    ])
    async def test_control_characters_are_refused(self, stranger, app, name):
        r = await _ask(stranger, display_name=name)
        assert r.status_code == 400, r.text
        assert await _waiting(app) == 0

    async def test_ordinary_names_in_any_script_pass(self, stranger):
        assert (await _ask(stranger, display_name="Käte's Slate 端末 📟")).status_code == 200

    async def test_length(self, stranger):
        assert (await _ask(stranger, display_name="x" * 201)).status_code == 422
        assert (await _ask(stranger, display_name="x" * 200)).status_code == 200


@pytest.mark.asyncio
async def test_pairing_over_the_device_tls_listener(client, app):
    async with AsyncClient(
        transport=ASGITransport(app=app, client=("198.51.100.7", 40000)),
        base_url="https://testserver:6974",
    ) as device:
        made = await _ask(device)
        assert made.status_code == 200, made.text
        poll = await device.get(f"{_BASE}/{made.json()['pair_request_id']}", headers=_proof())
        assert poll.json()["status"] == "pending"
        row = await app.state.device_pair_requests.get(made.json()["pair_request_id"])
        assert row["requester_ip"] == "198.51.100.7"  # what the limit counts


@pytest.mark.asyncio
async def test_the_open_poll_shadows_no_device_route(stranger, app):
    """The open GET must reach only the poll: every word that ends a route under
    /api/devices/{id}/ is tried as a request id."""
    words = {"x", "lock-feed", "avatar", "approve", "deny"}
    for path in app.openapi()["paths"]:
        if path.startswith("/api/devices/{"):
            words.add(path.rsplit("/", 1)[1])
    for word in (w for w in words if not w.startswith("{")):
        r = await stranger.get(f"{_BASE}/{word}")
        assert (r.status_code, r.json()) == (404, {"detail": "pair request not found"}), word


_NOT_FOUND = (404, {"detail": "pair request not found"})


async def _approve(client, pid):
    items = (await client.get("/api/decisions")).json()["items"]
    card = next(d for d in items if (d.get("metadata") or {}).get("pair_request_id") == pid)
    r = await client.post(f"/api/decisions/{card['id']}/answer", json={"value": "approve"})
    assert r.status_code == 200, r.text


@pytest.mark.asyncio
class TestARequestBelongsToTheDeviceThatMadeIt:
    async def test_the_id_alone_collects_nothing(self, stranger, client, app):
        async with _from(app, "198.51.100.1") as mine, _from(app, "198.51.100.2") as other:
            # a platform with no code to send back, so it can be approved at once
            pid = (await _ask(mine, 1, platform="ios")).json()["pair_request_id"]
            await _ask(other, 2)
            await _approve(client, pid)
            url = f"{_BASE}/{pid}"
            for headers in ({}, _proof(2), _proof(3), {"X-Taos-Pair-Secret": "!" * 43},
                            {"X-Taos-Pair-Secret": _b64(_secret(1)) + "="},
                            {"X-Taos-Pair-Secret": _secret(1).hex()},
                            {"X-Taos-Pair-Secret": _b64(hashlib.sha256(_secret(1)).digest())}):
                r = await other.get(url, headers=headers)
                assert (r.status_code, r.json()) == _NOT_FOUND, headers
            r = await other.get(f"{url}?poll_secret={_b64(_secret(1))}")
            assert (r.status_code, r.json()) == _NOT_FOUND
            r = await client.get(url)  # a signed-in caller is not the device either
            assert (r.status_code, r.json()) == _NOT_FOUND
            first = (await mine.get(url, headers=_proof(1))).json()
            assert first["scoped_token"].startswith("taosdev_")
            second = (await mine.get(url, headers=_proof(1))).json()
            assert second["status"] == "accepted" and "scoped_token" not in second

    async def test_a_caller_without_the_hash_is_as_before(self, stranger, client):
        r = await stranger.post(_BASE, json={"platform": "ios"})
        assert r.status_code == 401, r.text
        made = await client.post(_BASE, json={"platform": "ios"})
        assert made.status_code == 200, made.text
        pid = made.json()["pair_request_id"]
        assert (await stranger.get(f"{_BASE}/{pid}")).status_code == 401
        assert (await stranger.get(f"{_BASE}/{pid}", headers=_proof())).status_code == 401
        assert (await client.get(f"{_BASE}/{pid}")).json()["status"] == "pending"

    async def test_a_signed_in_bearer_without_the_hash_is_as_before(self, stranger, app):
        headers = {"Authorization": f"Bearer {app.state.auth.get_local_token()}"}
        made = await stranger.post(_BASE, json={"platform": "ios"}, headers=headers)
        assert made.status_code == 200, made.text

    @pytest.mark.parametrize("bad", ["x" * 64, "ab" * 31, "ab" * 33])
    async def test_a_hash_that_is_not_one_is_refused(self, stranger, bad):
        r = await _ask(stranger, poll_secret_sha256=bad)
        assert r.status_code in (400, 422), r.text

    async def test_only_a_signed_in_screen_is_told_the_request_id(self, stranger, client, app):
        pid = (await _ask(stranger)).json()["pair_request_id"]
        items = (await client.get("/api/decisions")).json()["items"]
        card = next(d for d in items if (d.get("metadata") or {}).get("pair_request_id") == pid)
        auth = app.state.auth
        owner = auth.find_user("admin")["id"]
        device = await app.state.device_store.register(user_id=owner, platform="ios")
        for token in (auth.get_local_token(), device["scoped_token"]):
            headers = {"Authorization": f"Bearer {token}"}
            for url in ("/api/decisions", f"/api/decisions/{card['id']}",
                        f"/api/decisions/{card['id']}/history"):
                r = await stranger.get(url, headers=headers)
                assert r.status_code == 200, (url, r.text)
                assert pid not in r.text and "pair_request_id" not in r.text, url
            if token != device["scoped_token"]:  # no device route writes notes
                r = await stranger.post(f"/api/decisions/{card['id']}/note",
                                        json={"text": "seen"}, headers=headers)
                assert r.status_code == 200 and pid not in r.text, r.text
        notes = await app.state.notifications.list(limit=50)
        assert pid not in str(notes)


@pytest.mark.asyncio
async def test_an_existing_database_gains_the_column(tmp_path):
    import sqlite3

    from tinyagentos.device_pair_requests_store import DevicePairRequestsStore

    path = tmp_path / "device_pair_requests.db"
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE device_pair_requests (id TEXT PRIMARY KEY, platform TEXT NOT NULL, "
        "display_name TEXT NOT NULL DEFAULT '', verify_code TEXT NOT NULL, "
        "requester_ip TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', "
        "device_id TEXT, token_claimed INTEGER NOT NULL DEFAULT 0, created_ts TEXT NOT NULL, "
        "expires_at_ts TEXT NOT NULL, decided_ts TEXT, decided_by TEXT)")
    db.execute(
        "INSERT INTO device_pair_requests (id, platform, verify_code, created_ts, expires_at_ts) "
        "VALUES ('old', 'ios', '1', '2026-01-01', '2999-01-01')")
    db.commit()
    db.close()
    store = DevicePairRequestsStore(path)
    await store.init()
    try:
        assert await store.poll_secret_hash("old") == ""
        made = await store.create(platform="ios", poll_secret_sha256="a" * 64)
        assert await store.poll_secret_hash(made["id"]) == "a" * 64
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_an_embedded_request_without_the_hash_is_refused(stranger, client, app):
    """Leaving the field out must not switch the protection off."""
    local = {"Authorization": f"Bearer {app.state.auth.get_local_token()}"}
    for caller, headers in ((stranger, {}), (client, {}), (stranger, local)):
        for body in ({"platform": "embedded"}, {"platform": "embedded", "poll_secret_sha256": ""}):
            r = await caller.post(_BASE, json=body, headers=headers)
            assert r.status_code == 400, r.text
            assert "poll_secret_sha256" in r.json()["detail"]
    assert await _waiting(app) == 0


@pytest.mark.asyncio
async def test_ipv6_callers_share_a_limit_per_64(stranger, app):
    async with (
        _from(app, "2001:db8:1:1::1") as one,
        _from(app, "2001:db8:1:1:ffff:ffff:ffff:2") as neighbour,
        _from(app, "2001:db8:1:2::1") as elsewhere,
        _from(app, "198.51.100.3") as four,
    ):
        for n, c in enumerate((one, neighbour, one)):
            assert (await _ask(c, n)).status_code == 200
        r = await _ask(neighbour, 3)
        assert r.status_code == 429 and "address" in r.json()["detail"], r.text
        assert (await _ask(elsewhere, 4)).status_code == 200
        assert (await _ask(four, 5)).status_code == 200


def test_the_limit_key_of_an_address():
    from tinyagentos.routes.device_pair_requests import _limit_key

    assert _limit_key("198.51.100.3") != _limit_key("198.51.100.4")
    assert _limit_key("::ffff:198.51.100.3") == _limit_key("198.51.100.3")
    assert _limit_key("fe80::1%eth0") == _limit_key("fe80::1")
    assert _limit_key("fe80::1") != _limit_key("fe80::2")
    assert _limit_key("") == "" and _limit_key("not-an-ip") == "not-an-ip"
