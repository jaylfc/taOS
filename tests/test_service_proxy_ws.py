"""WebSockets pass through the /apps/<id>/ proxy with the same sign-in.

The HTTP auth middleware does not see WebSocket handshakes, so the proxy
route must check the session itself, before accepting and before it ever
dials the app. Driven through the real controller app (Starlette's
TestClient) against a real loopback upstream.
"""
from __future__ import annotations

import json

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.service_proxy_upstream import Upstream
from tinyagentos.app import create_app

_UA = "proxy-ws-test"


class _Apps:
    """Stand-in installed-apps store: one app at the upstream's port."""

    def __init__(self, port: int) -> None:
        self.port = port

    async def get_runtime_location(self, app_id):
        if app_id != "svc":
            return None
        return {"runtime_host": "127.0.0.1", "runtime_port": self.port,
                "backend": "docker", "ui_path": "/"}

    async def is_installed(self, app_id):
        return app_id == "svc"


@pytest.fixture
def upstream():
    up = Upstream().start()
    yield up
    up.stop()


@pytest.fixture
def ws_client(tmp_data_dir, upstream):
    app = create_app(data_dir=tmp_data_dir)
    app.state.installed_apps = _Apps(upstream.port)
    app.state.auth.setup_user("admin", "Admin", "", "testpass")
    rec = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True, user_agent=_UA)
    client = TestClient(app, base_url="http://testserver")
    yield client, token, upstream


def _headers(token=None, origin="http://testserver", **extra):
    h = {"user-agent": _UA}
    if origin:
        h["origin"] = origin
    if token:
        h["cookie"] = f"taos_session={token}; app_sid=keep; csrf_token=xyz"
    h.update(extra)
    return h


def test_signed_in_socket_reaches_the_app_both_ways(ws_client):
    client, token, upstream = ws_client
    with client.websocket_connect("/apps/svc/socket", headers=_headers(token),
                                  subprotocols=["chat.v1"]) as ws:
        assert ws.accepted_subprotocol == "chat.v1"
        ws.send_text("hi")
        assert ws.receive_text() == "echo:hi"
        ws.send_bytes(b"\x00\x01")
        assert ws.receive_bytes() == b"echo:\x00\x01"
    assert upstream.ws_hits == 1


def test_socket_at_any_depth_and_without_taos_credentials_upstream(ws_client):
    client, token, upstream = ws_client
    with client.websocket_connect("/apps/svc/deep/ws/path?x=1", headers=_headers(token)) as ws:
        seen = json.loads(ws.receive_text())
    cookie = seen.get("cookie", "")
    assert "app_sid=keep" in cookie
    assert "taos_session" not in cookie and "csrf_token" not in cookie
    assert "authorization" not in seen
    # The app sees a request from its own origin, as it would without taOS.
    assert seen["origin"] == f"http://127.0.0.1:{upstream.port}"


@pytest.mark.parametrize("case", ["no-cookie", "bad-cookie", "foreign-origin", "no-origin"])
def test_socket_is_refused_before_the_app_is_dialled(ws_client, case):
    client, token, upstream = ws_client
    headers = {
        "no-cookie": _headers(None),
        "bad-cookie": _headers("not-a-session"),
        "foreign-origin": _headers(token, origin="http://evil.example"),
        "no-origin": _headers(token, origin=None),
    }[case]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/apps/svc/socket", headers=headers) as ws:
            ws.receive_text()
    assert upstream.ws_hits == 0


def test_socket_for_an_unknown_app_is_refused(ws_client):
    client, token, upstream = ws_client
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/apps/nope/socket", headers=_headers(token)) as ws:
            ws.receive_text()
    assert upstream.ws_hits == 0
