"""An odd cookie name never makes a proxy hand the taOS session to an app.

``SimpleCookie`` raises on a name such as ``a/b``. The proxies used to answer
that by forwarding the whole Cookie header, session included, and an app can
set such a cookie itself. Every test sends a real session through the real
controller app to a real loopback upstream and reads what the app received.
"""
from __future__ import annotations

import json
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from starlette.testclient import TestClient

from tests.service_proxy_upstream import Upstream
from tinyagentos.app import create_app
from tinyagentos.routes import account_proxy, service_proxy, shortcut_proxy, userspace_apps

# Names http.cookies refuses, and headers its parser stops half way through.
ODD = ["a/b=1", "a,b=1", "a@b=1", "a b=1", "=1", "a[0]=1", '"q=1', "\u00e9=1"]
_UA = "session-leak-test"


@pytest.fixture
def upstream():
    up = Upstream().start()
    yield up
    up.stop()


@pytest_asyncio.fixture
async def controller(tmp_data_dir, upstream, monkeypatch):
    app = create_app(data_dir=tmp_data_dir)
    store = app.state.installed_apps
    await store.init()
    await store.install("svc", "1.0")
    await store.update_runtime_location("svc", host="127.0.0.1", port=upstream.port)
    app.state.auth.setup_user("admin", "Admin", "", "testpass")
    rec = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True, user_agent=_UA)
    clients = [service_proxy._new_http_client(), service_proxy._new_http_client()]
    monkeypatch.setattr(service_proxy, "_http_client", clients[0])
    monkeypatch.setattr(shortcut_proxy, "_proxy_client", clients[1])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           headers={"User-Agent": _UA}) as client:
        yield client, token, upstream
    for c in clients:
        await c.aclose()
    await store.close()
    await app.state.http_client.aclose()


def _header(odd: str, token: str) -> bytes:
    return f"{odd}; taos_session={token}; csrf_token=c1; app_sid=keep".encode("latin-1")


def _assert_clean(seen: dict, token: str) -> None:
    cookie = seen.get("cookie", "")
    assert token not in json.dumps(seen), f"the session reached the app: {cookie!r}"
    assert "taos_session" not in cookie and "csrf_token" not in cookie
    assert "app_sid=keep" in cookie, "the app's own cookie was lost"


@pytest.mark.asyncio
@pytest.mark.parametrize("odd", ODD)
async def test_app_proxy_keeps_the_session_back(controller, odd):
    client, token, upstream = controller
    resp = await client.get("/apps/svc/search", headers={b"cookie": _header(odd, token)})
    assert resp.status_code == 200
    _assert_clean(upstream.seen["/search"], token)


@pytest.mark.asyncio
@pytest.mark.parametrize("odd", ODD)
async def test_agent_dashboard_proxy_keeps_the_session_back(controller, odd, monkeypatch):
    client, token, upstream = controller
    monkeypatch.setattr(shortcut_proxy, "_resolve_container_ip", lambda *a: "127.0.0.1")
    monkeypatch.setattr(shortcut_proxy, "_get_shortcuts_for_agent",
                        lambda *a: [{"kind": "dashboard", "port": upstream.port, "path": "/"}])
    sid = shortcut_proxy._new_session("helper", 0, "dashboard")
    try:
        resp = await client.get(
            "/shortcut/dashboard/helper/0/search",
            headers={b"cookie": _header(odd, token) + f"; taos_shortcut={sid}".encode()},
        )
    finally:
        shortcut_proxy._sessions.pop(sid, None)
    assert resp.status_code == 200, resp.text
    seen = upstream.seen["/search"]
    _assert_clean(seen, token)
    assert sid not in seen["cookie"]


@pytest.mark.parametrize("odd", ODD)
def test_app_socket_keeps_the_session_back(tmp_data_dir, upstream, odd):
    class _Apps:
        async def get_runtime_location(self, app_id):
            return {"runtime_host": "127.0.0.1", "runtime_port": upstream.port,
                    "backend": "docker", "ui_path": "/"}

    app = create_app(data_dir=tmp_data_dir)
    app.state.installed_apps = _Apps()
    app.state.auth.setup_user("admin", "Admin", "", "testpass")
    rec = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True, user_agent=_UA)
    client = TestClient(app, base_url="http://testserver")
    headers = {"user-agent": _UA, "origin": "http://testserver", "cookie": _header(odd, token)}
    with client.websocket_connect("/apps/svc/deep/ws/path", headers=headers) as ws:
        _assert_clean(json.loads(ws.receive_text()), token)


@pytest.mark.parametrize("strip", [
    pytest.param(service_proxy._strip_taos_cookies, id="service_proxy"),
    pytest.param(userspace_apps._strip_taos_session_cookie, id="userspace_apps"),
    pytest.param(account_proxy._strip_local_session_cookie, id="account_proxy"),
    pytest.param(lambda h: shortcut_proxy._filter_proxy_headers({"Cookie": h}).get("Cookie"),
                 id="shortcut_proxy"),
])
def test_every_proxy_scrubs_by_text(strip):
    started = time.monotonic()
    for header in ("a/b=1; taos_session=T; keep=1", "taos_session=T;;keep=1",
                   "TAOS_SESSION=T; keep=1", " taos_session = T ;keep=1",
                   'keep=1; x="y; taos_session=T"'):
        out = strip(header)
        assert "=T" not in out.replace(" ", "") and "keep=1" in out, header
    assert strip('keep="a b"') == 'keep="a b"'  # an app's quoting is left as sent
    assert time.monotonic() - started < 1
