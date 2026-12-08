"""Endpoint tests for tinyagentos/routes/terminal.py."""
from __future__ import annotations

import json
import os
import pytest
from fastapi.testclient import TestClient

from tinyagentos.app import create_app
from tinyagentos.routes.terminal import build_command
from tinyagentos.routes.desktop_browser.vapid import load_or_create_vapid_keypair
import yaml


@pytest.fixture
def app(tmp_path):
    config = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()
    _app = create_app(data_dir=tmp_path)
    _app.state.vapid_keypair = load_or_create_vapid_keypair(tmp_path)
    return _app


@pytest.fixture
def test_client(app):
    with TestClient(app, raise_server_exceptions=True) as client:
        yield client


class TestTerminalRouteExists:
    def test_ws_terminal_route_registered(self, app):
        routes = [r.path for r in app.routes if hasattr(r, "path")]
        assert "/ws/terminal" in routes, f"Terminal WS route not found. Routes: {routes}"


class TestTerminalUnauthenticated:
    def test_missing_session_cookie_closes_1008(self, test_client):
        with pytest.raises(Exception):
            with test_client.websocket_connect("/ws/terminal") as ws:
                ws.receive_text()


class _SpawnBlocked(Exception):
    """Raised by the PTY spy so no test ever forks a real shell."""


@pytest.fixture
def pty_spy(monkeypatch):
    """Record every attempt to open a PTY and stop it there.

    ``pty.openpty`` is the first step of spawning the shell, before
    ``os.fork``: refusing it here means no test reaches fork or exec.
    """
    import tinyagentos.routes.terminal as terminal_mod

    calls: list[tuple] = []

    def _spy(*args, **kwargs):
        calls.append(args)
        raise _SpawnBlocked("PTY spawn blocked in tests")

    monkeypatch.setattr(terminal_mod.pty, "openpty", _spy)
    return calls


@pytest.fixture
def gated_app(tmp_path):
    """An app with an admin (the install owner) and an invited member."""
    config = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    (tmp_path / "config.yaml").write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()
    _app = create_app(data_dir=tmp_path)
    _app.state.vapid_keypair = load_or_create_vapid_keypair(tmp_path)
    auth = _app.state.auth
    auth.setup_user("admin", "Admin", "", "adminpass123")
    code = auth.add_user_invite("member", "admin")
    auth.complete_invite("member", code, "Member", "", "memberpass123")
    return _app


@pytest.fixture
def gated_client(gated_app):
    with TestClient(gated_app, raise_server_exceptions=False) as client:
        yield client


# The TestClient targets host "testserver"; the desktop is served from there.
_DESKTOP_ORIGIN = "http://testserver"


def _session_cookie(app, username: str, origin: str | None = _DESKTOP_ORIGIN) -> dict:
    """Cookie headers as the desktop sends them (its own Origin by default)."""
    user = app.state.auth.find_user(username)
    token = app.state.auth.create_session(user_id=user["id"], long_lived=True)
    headers = {"cookie": f"taos_session={token}"}
    if origin is not None:
        headers["origin"] = origin
    return headers


def _open_terminal(client, headers: dict) -> int | None:
    """Open /ws/terminal, ask for a local shell, return the close code.

    Returns None when the server accepted the socket and did not close it
    with a code (the spawn reached the PTY step).
    """
    from starlette.websockets import WebSocketDisconnect

    try:
        with client.websocket_connect("/ws/terminal", headers=headers) as ws:
            ws.send_text(json.dumps({"type": "connect", "mode": "local"}))
            ws.receive_text()
    except WebSocketDisconnect as exc:
        return exc.code
    except Exception:  # noqa: BLE001 - server error after accept (spawn blocked)
        return None
    return None


class TestTerminalAccess:
    """Only an admin, the host local token or the native taOS agent may
    open a host terminal; it runs as the controller user."""

    def test_member_session_refused_1008_and_no_pty(self, gated_app, gated_client, pty_spy):
        code = _open_terminal(gated_client, _session_cookie(gated_app, "member"))
        assert code == 1008
        assert pty_spy == []

    def test_member_session_refused_for_ssh_mode(self, gated_app, gated_client, pty_spy):
        from starlette.websockets import WebSocketDisconnect

        with pytest.raises(WebSocketDisconnect) as exc:
            with gated_client.websocket_connect(
                "/ws/terminal", headers=_session_cookie(gated_app, "member")
            ) as ws:
                ws.send_text(json.dumps({
                    "type": "connect", "mode": "ssh",
                    "host": "127.0.0.1", "username": "root",
                }))
                ws.receive_text()
        assert exc.value.code == 1008
        assert pty_spy == []

    def test_admin_session_reaches_spawn(self, gated_app, gated_client, pty_spy):
        code = _open_terminal(gated_client, _session_cookie(gated_app, "admin"))
        assert code != 1008
        assert len(pty_spy) == 1

    def test_no_credential_refused_1008(self, gated_client, pty_spy):
        assert _open_terminal(gated_client, {}) == 1008
        assert pty_spy == []

    def test_unknown_session_refused_1008(self, gated_client, pty_spy):
        assert _open_terminal(gated_client, {"cookie": "taos_session=not-a-session"}) == 1008
        assert pty_spy == []

    def test_host_local_token_reaches_spawn(self, gated_app, gated_client, pty_spy):
        token = gated_app.state.auth.get_local_token()
        code = _open_terminal(gated_client, {"authorization": f"Bearer {token}"})
        assert code != 1008
        assert len(pty_spy) == 1

    def test_agent_bound_local_token_refused(self, gated_app, gated_client, pty_spy):
        token = gated_app.state.auth.mint_agent_local_token("helper")
        assert _open_terminal(gated_client, {"authorization": f"Bearer {token}"}) == 1008
        assert pty_spy == []

    def test_member_session_with_bogus_bearer_refused(self, gated_app, gated_client, pty_spy):
        headers = _session_cookie(gated_app, "member")
        headers["authorization"] = "Bearer not-a-token"
        assert _open_terminal(gated_client, headers) == 1008
        assert pty_spy == []

    def test_native_agent_token_reaches_spawn(self, gated_app, gated_client, pty_spy):
        token = _native_agent_token(gated_app, gated_client)
        code = _open_terminal(gated_client, {"authorization": f"Bearer {token}"})
        assert code != 1008
        assert len(pty_spy) == 1

    def test_other_agent_registry_token_refused(self, gated_app, gated_client, pty_spy):
        from tinyagentos.agent_registry_store import mint_registry_token

        app = gated_app
        owner = app.state.auth.find_user("member")["id"]

        async def _register():
            return await app.state.agent_registry.register(
                framework="none", display_name="Helper", user_id=owner
            )

        rec = gated_client.portal.call(_register)
        token = mint_registry_token(
            rec["canonical_id"], app.state.agent_registry_keypair[0], user_id=owner
        )
        assert _open_terminal(gated_client, {"authorization": f"Bearer {token}"}) == 1008
        assert pty_spy == []

    def test_admin_cookie_from_foreign_origin_refused(self, gated_app, gated_client, pty_spy):
        headers = _session_cookie(gated_app, "admin", origin="http://evil.example")
        assert _open_terminal(gated_client, headers) == 1008
        assert pty_spy == []

    def test_admin_cookie_from_other_port_on_same_host_refused(self, gated_app, gated_client, pty_spy):
        # An app served from another port of this host is same-site, so the
        # browser sends the session cookie; its Origin still differs.
        headers = _session_cookie(gated_app, "admin", origin="http://testserver:8080")
        assert _open_terminal(gated_client, headers) == 1008
        assert pty_spy == []

    def test_admin_cookie_without_origin_refused(self, gated_app, gated_client, pty_spy):
        headers = _session_cookie(gated_app, "admin", origin=None)
        assert _open_terminal(gated_client, headers) == 1008
        assert pty_spy == []

    def test_admin_cookie_from_desktop_origin_reaches_spawn(self, gated_app, gated_client, pty_spy):
        headers = _session_cookie(gated_app, "admin", origin=_DESKTOP_ORIGIN)
        assert _open_terminal(gated_client, headers) != 1008
        assert len(pty_spy) == 1

    def test_admin_cookie_behind_forwarding_proxy_reaches_spawn(self, gated_app, gated_client, pty_spy):
        # A reverse proxy in front of the controller forwards the public host.
        headers = _session_cookie(gated_app, "admin", origin="https://taos.example")
        headers["x-forwarded-host"] = "taos.example"
        assert _open_terminal(gated_client, headers) != 1008
        assert len(pty_spy) == 1

    def test_lookup_error_refuses(self, gated_app, gated_client, pty_spy, monkeypatch):
        def _boom(*a, **k):
            raise RuntimeError("store down")

        monkeypatch.setattr(gated_app.state.auth, "get_user_by_id", _boom)
        assert _open_terminal(gated_client, _session_cookie(gated_app, "admin")) == 1008
        assert pty_spy == []


def _native_agent_token(app, client) -> str:
    from tinyagentos.agent_registry_store import mint_registry_token
    from tinyagentos.native_agent_identity import ensure_native_agent_identity

    owner = app.state.auth.find_user("admin")["id"]
    priv = app.state.agent_registry_keypair[0]

    async def _ensure():
        return await ensure_native_agent_identity(
            registry=app.state.agent_registry,
            grants=app.state.agent_grants,
            data_dir=app.state.data_dir,
            signing_key_pem=priv,
            user_id=owner,
        )

    native = client.portal.call(_ensure)
    assert native and native.get("canonical_id")
    return mint_registry_token(
        native["canonical_id"], priv, user_id=owner, framework="taos-native"
    )


class TestBuildCommand:
    def test_local_mode_returns_shell(self):
        result = build_command({})
        assert result == [os.environ.get("SHELL", "/bin/bash"), "-l"]

    def test_local_mode_explicit(self):
        result = build_command({"mode": "local"})
        assert result == [os.environ.get("SHELL", "/bin/bash"), "-l"]

    def test_ssh_valid_config(self):
        result = build_command({
            "mode": "ssh",
            "host": "example.com",
            "username": "user",
            "port": 22,
        })
        assert result == [
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-p", "22",
            "user@example.com",
        ]

    def test_ssh_with_password(self):
        result = build_command({
            "mode": "ssh",
            "host": "example.com",
            "username": "user",
            "password": "secret",
        })
        assert result == [
            "sshpass", "-p", "secret",
            "ssh",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-p", "22",
            "user@example.com",
        ]

    def test_ssh_missing_host_raises(self):
        with pytest.raises(ValueError, match="SSH requires host and username"):
            build_command({"mode": "ssh", "username": "user"})

    def test_ssh_missing_username_raises(self):
        with pytest.raises(ValueError, match="SSH requires host and username"):
            build_command({"mode": "ssh", "host": "example.com"})

    def test_ssh_empty_host_raises(self):
        with pytest.raises(ValueError, match="SSH requires host and username"):
            build_command({"mode": "ssh", "host": "", "username": "user"})

    def test_ssh_default_port(self):
        result = build_command({"mode": "ssh", "host": "example.com", "username": "user"})
        assert "-p" in result
        p_idx = result.index("-p")
        assert result[p_idx + 1] == "22"

    def test_ssh_custom_port(self):
        result = build_command({
            "mode": "ssh",
            "host": "example.com",
            "username": "user",
            "port": 2222,
        })
        p_idx = result.index("-p")
        assert result[p_idx + 1] == "2222"

    def test_ssh_none_password_treated_as_empty(self):
        result = build_command({
            "mode": "ssh",
            "host": "example.com",
            "username": "user",
            "password": None,
        })
        assert "sshpass" not in result
        assert result[0] == "ssh"
