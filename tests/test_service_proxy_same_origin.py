"""Who may write to a Store app through /apps/<id>/, and what the app is told.

Sec-Fetch-Site decides when the browser sends it, otherwise Origin against
Host, and a write signed in by the session cookie that carries neither is
refused. The app is told "this came from yourself" only when it did. Every
test drives the real controller app against a real loopback upstream.
"""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.service_proxy_upstream import Upstream
from tinyagentos.app import create_app
from tinyagentos.routes import service_proxy

_UA = "same-origin-test"


@pytest.fixture
def upstream():
    up = Upstream().start()
    yield up
    up.stop()


@pytest_asyncio.fixture
async def proxied(tmp_data_dir, upstream, monkeypatch):
    app = create_app(data_dir=tmp_data_dir)
    store = app.state.installed_apps
    await store.init()
    await store.install("svc", "1.0")
    await store.update_runtime_location("svc", host="127.0.0.1", port=upstream.port)
    app.state.auth.setup_user("admin", "Admin", "", "testpass")
    rec = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True)
    real_client = service_proxy._new_http_client()
    monkeypatch.setattr(service_proxy, "_http_client", real_client)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test",
                           cookies={"taos_session": token}) as signed_in, \
            AsyncClient(transport=transport, base_url="http://test") as anonymous:
        yield signed_in, anonymous, upstream
    await real_client.aclose()
    await store.close()
    await app.state.http_client.aclose()


# (headers a browser on the session cookie sends, does the write reach the app)
WRITES = {
    "own form": ({"Origin": "http://test"}, True),
    "own form, https or localhost": ({"Origin": "http://test", "Sec-Fetch-Site": "same-origin"}, True),
    "own fetch with no-referrer": ({"Origin": "null", "Sec-Fetch-Site": "same-origin"}, True),
    "proxy rewrote Host": ({"Origin": "https://taos.example", "Sec-Fetch-Site": "same-origin"}, True),
    "proxy rewrote Host, old browser": (
        {"Origin": "https://taos.example", "X-Forwarded-Host": "taos.example"}, True),
    "started by the person": ({"Sec-Fetch-Site": "none"}, True),
    "neither header": ({}, False),
    "neither header, own Referer": ({"Referer": "http://test/apps/svc/"}, False),
    "http page to https": ({"Origin": "http://test", "Sec-Fetch-Site": "cross-site"}, False),
    "another port, same site": ({"Origin": "http://test:7000", "Sec-Fetch-Site": "same-site"}, False),
    "cross-site without Origin": ({"Sec-Fetch-Site": "cross-site"}, False),
    "same-site without Origin": ({"Sec-Fetch-Site": "same-site"}, False),
    "empty Sec-Fetch-Site": ({"Origin": "http://test", "Sec-Fetch-Site": ""}, False),
    "unknown Sec-Fetch-Site": ({"Origin": "http://test", "Sec-Fetch-Site": "other"}, False),
    "foreign origin": ({"Origin": "http://evil.example"}, False),
    "suffix host": ({"Origin": "http://test.evil.example"}, False),
    "userinfo trick": ({"Origin": "http://test@evil.example"}, False),
    "another port": ({"Origin": "http://test:7000"}, False),
    "sandboxed frame": ({"Origin": "null"}, False),
    "empty Origin": ({"Origin": ""}, False),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("case", WRITES)
async def test_cookie_writes(proxied, case):
    client, _, upstream = proxied
    headers, reaches = WRITES[case]
    resp = await client.post("/apps/svc/search", content=b"q=x", headers=headers)
    assert resp.status_code == (200 if reaches else 403), resp.text
    assert ("/search" in upstream.hits) is reaches


@pytest.mark.asyncio
async def test_a_basic_or_stale_bearer_header_does_not_lift_the_check(proxied):
    # Basic is the app's own sign-in; a dead Bearer falls back to the cookie.
    client, _, upstream = proxied
    for value in ("Basic dXNlcjpwYXNz", "Bearer not-a-taos-token"):
        resp = await client.post("/apps/svc/search", content=b"q=x", headers={"Authorization": value})
        assert resp.status_code == 403, value
    assert upstream.hits == []


@pytest.mark.asyncio
async def test_token_clients_write_without_browser_headers(proxied):
    # The host token (desktop shell, scripts, phone bridge) and an agent's own
    # token: nothing a web page could borrow, so there is nothing to check.
    client, anonymous, upstream = proxied
    auth = client._transport.app.state.auth
    for token in (auth.get_local_token(), auth.mint_agent_local_token("helper")):
        for extra in ({}, {"Origin": "app://phone", "Sec-Fetch-Site": "cross-site"}):
            resp = await anonymous.post("/apps/svc/search", content=b"q=t",
                                        headers={"Authorization": f"Bearer {token}", **extra})
            assert resp.status_code == 200, resp.text
            assert token not in str(upstream.seen["/search"])


@pytest.mark.asyncio
async def test_an_upload_reaches_the_app_whole(proxied):
    client, _, _ = proxied
    blob = "x" * 300_000
    resp = await client.post("/apps/svc/search", files={"file": ("a.bin", blob)},
                             headers={"Origin": "http://test"})
    assert resp.status_code == 200
    assert blob in resp.json()["body"]

    async def _chunks():
        for _ in range(3):
            yield b"part-"

    resp = await client.post("/apps/svc/search", content=_chunks(), headers={"Origin": "http://test"})
    assert resp.json()["body"] == "part-part-part-"


FOREIGN = {
    "another site": {"Origin": "http://evil.example", "Referer": "http://evil.example/p"},
    "another port": {"Origin": "http://test:7000", "Referer": "http://test:7000/apps/svc/x"},
    "http page to https": {"Origin": "http://test", "Referer": "http://test/apps/svc/",
                           "Sec-Fetch-Site": "cross-site"},
    "sandboxed frame": {"Origin": "null"},
    "lookalike path": {"Referer": "http://evil.example/?http://test/apps/svc/"},
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
@pytest.mark.parametrize("case", FOREIGN)
async def test_a_foreign_read_is_shown_to_the_app_as_foreign(proxied, method, case):
    client, _, upstream = proxied
    await client.request(method, "/apps/svc/search", headers=FOREIGN[case])
    seen = upstream.seen["/search"]
    for name in ("Origin", "Referer"):
        assert seen.get(name.lower()) == FOREIGN[case].get(name)


@pytest.mark.asyncio
@pytest.mark.parametrize("extra, base", [
    ({}, "http://test"),
    ({"Sec-Fetch-Site": "same-origin"}, "https://taos.example"),
    ({"X-Forwarded-Host": "taos.example"}, "https://taos.example"),
])
@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS", "POST"])
async def test_our_own_request_looks_to_the_app_like_its_own(proxied, method, extra, base):
    client, _, upstream = proxied
    await client.request(method, "/apps/svc/search",
                         headers={"Origin": base, "Referer": f"{base}/apps/svc/list?a=1", **extra})
    seen, own = upstream.seen["/search"], f"http://127.0.0.1:{upstream.port}"
    assert seen["origin"] == own
    assert seen["referer"] == f"{own}/list?a=1"


@pytest.mark.asyncio
async def test_a_desktop_page_address_is_not_passed_to_the_app(proxied):
    # Opened from the desktop: ours, but not a page of this app.
    client, _, upstream = proxied
    await client.get("/apps/svc/search", headers={"Referer": "http://test/desktop"})
    assert "referer" not in upstream.seen["/search"]


@pytest.fixture
def ws_client(tmp_data_dir, upstream):
    class _Apps:
        async def get_runtime_location(self, app_id):
            return {"runtime_host": "127.0.0.1", "runtime_port": upstream.port,
                    "backend": "docker", "ui_path": "/"}

    app = create_app(data_dir=tmp_data_dir)
    app.state.installed_apps = _Apps()
    app.state.auth.setup_user("admin", "Admin", "", "testpass")
    rec = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True, user_agent=_UA)
    headers = {"user-agent": _UA, "cookie": f"taos_session={token}"}
    return TestClient(app, base_url="http://testserver"), headers, upstream


@pytest.mark.parametrize("extra, opens", [
    ({"origin": "http://testserver"}, True),
    ({"origin": "http://testserver", "sec-fetch-site": "same-origin"}, True),
    ({"origin": "https://taos.example", "sec-fetch-site": "same-origin"}, True),
    ({"origin": "https://taos.example", "x-forwarded-host": "taos.example"}, True),
    ({"origin": "http://testserver", "sec-fetch-site": "cross-site"}, False),
    ({"origin": "http://testserver:7000", "sec-fetch-site": "same-site"}, False),
    ({"origin": "http://evil.example"}, False),
    ({"origin": "null"}, False),
    ({}, False),
])
def test_sockets_follow_the_same_rule(ws_client, extra, opens):
    client, headers, upstream = ws_client
    if opens:
        with client.websocket_connect("/apps/svc/socket", headers={**headers, **extra}) as ws:
            ws.send_text("hi")
            assert ws.receive_text() == "echo:hi"
        assert upstream.seen["ws"]["origin"] == f"http://127.0.0.1:{upstream.port}"
        return
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/apps/svc/socket", headers={**headers, **extra}):
            pass  # reading here would hang, not fail, if the socket opened
    assert upstream.ws_hits == 0
