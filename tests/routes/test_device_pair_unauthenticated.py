"""A new device has no credential: creating a pair request and polling it must
pass the sign-in gate, and nothing next to them may."""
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
        made = await stranger.post(
            "/api/devices/pair-requests", json={"platform": "embedded", "display_name": "Slate"}
        )
        assert made.status_code == 200
        poll = await stranger.get(f"/api/devices/pair-requests/{made.json()['pair_request_id']}")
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


async def _ask(c, **body):
    return await c.post(_BASE, json={"platform": "embedded", "display_name": "Slate", **body})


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
            assert (await real.get(f"{_BASE}/{made[0]}")).json()["status"] == "expired"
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
        poll = await device.get(f"{_BASE}/{made.json()['pair_request_id']}")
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
