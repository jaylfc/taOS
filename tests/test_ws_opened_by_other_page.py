"""A page on another origin cannot open taOS's own sockets with the session.

SameSite does not look at the port, so a page on another port of the host has
the browser attach ``taos_session``. Programs (native desktop, phone, bridges)
may send no Origin; every browser sends one on a WebSocket handshake.
"""
from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tinyagentos.app import create_app

UA = "ws-origin-test"
PATHS = ["/ws/chat", "/ws/chat/helper", "/ws/canvas/c1"]
OPENS = {
    "own page": {"origin": "http://testserver"},
    "own page, default port written out": {"origin": "http://testserver:80"},
    "https in front, name kept": {"origin": "https://testserver"},
    "https or localhost": {"origin": "http://testserver", "sec-fetch-site": "same-origin"},
    "proxy rewrote Host": {"origin": "https://taos.example", "sec-fetch-site": "same-origin"},
    "proxy, old browser": {"origin": "https://taos.example", "x-forwarded-host": "taos.example"},
    "Tailscale name": {"origin": "http://box.tail0.ts.net:6969", "host": "box.tail0.ts.net:6969"},
    "Tailscale IPv6": {"origin": "http://[fd7a::1]:6969", "host": "[fd7a::1]:6969"},
    "program without Origin": {},
}
REFUSED = {
    "another port": {"origin": "http://testserver:30500"},
    "another port, Tailscale": {"origin": "http://box.tail0.ts.net:30500", "host": "box.tail0.ts.net:6969"},
    "another site": {"origin": "http://evil.example"},
    "sandboxed frame": {"origin": "null"},
    "empty Origin": {"origin": ""},
    "http page to https": {"origin": "http://testserver", "sec-fetch-site": "cross-site"},
    "same site, other origin": {"sec-fetch-site": "same-site"},
}


@pytest.fixture
def signed_in(tmp_data_dir):
    app = create_app(data_dir=tmp_data_dir)
    app.state.auth.setup_user("admin", "Admin", "", "testpass")
    rec = app.state.auth.find_user("admin")
    token = app.state.auth.create_session(user_id=rec["id"], long_lived=True, user_agent=UA)
    return TestClient(app), {"user-agent": UA, "cookie": f"taos_session={token}"}


def test_own_pages_and_programs_connect(signed_in):
    client, headers = signed_in
    for path in PATHS:
        for case, extra in OPENS.items():
            try:
                with client.websocket_connect(path, headers={**headers, **extra}):
                    pass
            except WebSocketDisconnect:
                pytest.fail(f"{path} refused: {case}")


@pytest.mark.parametrize("path", PATHS + ["/ws/terminal"])
def test_other_pages_are_refused_before_accept(signed_in, path):
    client, headers = signed_in
    opened = []
    for case, extra in REFUSED.items():
        try:
            with client.websocket_connect(path, headers={**headers, **extra}):
                opened.append(case)
        except WebSocketDisconnect as exc:
            assert exc.code == 1008
    assert opened == []


@pytest.mark.parametrize("path", PATHS)
def test_an_own_page_still_needs_a_session(signed_in, path):
    client, headers = signed_in
    for cookie in ("", "taos_session=wrong"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(path, headers={
                "user-agent": UA, "origin": "http://testserver", "cookie": cookie}):
                pass


# The agent shortcut sockets use a cookie of their own (taos_shortcut), which a
# page on another port gets sent just the same: one of them is a shell.
@pytest.mark.parametrize("path,scope", [
    ("/shortcut/terminal/helper/0", "container-terminal"),
    ("/shortcut/dashboard/helper/0/ws/live", "dashboard"),
])
def test_agent_shortcut_sockets_follow_the_same_rule(tmp_data_dir, monkeypatch, path, scope):
    import time

    from tinyagentos.routes import shortcut_proxy as mod

    monkeypatch.setattr(mod, "_get_shortcuts_for_agent", lambda conn, name: [{"kind": scope, "port": 1}])
    monkeypatch.setattr(mod, "_resolve_container_ip", lambda conn, name: "127.0.0.1")

    async def _no_auth(*_a, **_k):
        return None

    monkeypatch.setattr(mod, "_build_auth_header", _no_auth)
    monkeypatch.setitem(mod._sessions, "s1", {
        "agent_id": "helper", "shortcut_idx": 0, "scope": scope, "expires_at": time.monotonic() + 300})
    client = TestClient(create_app(data_dir=tmp_data_dir))

    def _opens(extra) -> bool:
        opened = False
        try:
            with client.websocket_connect(path, headers={"cookie": "taos_shortcut=s1", **extra}):
                opened = True
        except WebSocketDisconnect:  # refused, or the handler ending on our hang-up
            pass
        return opened

    assert [c for c, extra in OPENS.items() if not _opens(extra)] == []
    assert [c for c, extra in REFUSED.items() if _opens(extra)] == []
