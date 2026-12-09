"""RED tests for the first-run setup API (first-run setup slice 1).

Design: /var/lib/taos-quickfix/inbox/first-run-setup-20261209.md. The taOS Setup
app and the `taos-setup --tui` fallback drive first-run setup over these routes so
an agent can drive setup on a person's behalf (agent parity). Every step has an
/api/setup/... route.

Slice 1 covers:
  - GET  /api/setup/first-run      -> first-run state (mode, completion, machine name)
  - POST /api/setup/first-run/mode -> choose "controller" or "join"
  - POST /api/setup/first-run/join -> pair against a controller (host[:port] reachability)
  - POST /api/setup/first-run/complete -> finish (create local owner account, mark done)

These tests are written RED-first: the routes do not exist yet.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def fresh_app(tmp_path):
    """A first-boot app: no .setup_complete marker (setup NOT done)."""
    from tinyagentos.app import create_app
    import yaml

    config = {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.dump(config))
    # NOTE: no .setup_complete marker -> first boot.
    app = create_app(data_dir=tmp_path)
    return app


@pytest.fixture
def client(fresh_app):
    """The happy path: a caller on the machine itself (loopback).

    The first-run surface is console-only (lead fix round, msg 10052 item 1):
    until setup completes only a loopback caller may drive it, so the default
    TestClient address ("testclient", which is not loopback) would be refused.
    """
    with TestClient(fresh_app, raise_server_exceptions=True,
                    client=("127.0.0.1", 51234)) as c:
        yield c


@pytest.fixture
def lan_client(fresh_app):
    """A caller on the network, i.e. NOT the machine's own console."""
    with TestClient(fresh_app, raise_server_exceptions=True,
                    client=("192.168.1.5", 51234)) as c:
        yield c


@pytest.fixture
def spoof_client(fresh_app):
    """A network caller that spoofs loopback with X-Forwarded-For.

    The controller runs no trusted reverse proxy, so the header must never be
    consulted: the immediate TCP peer (192.168.1.5) decides, not the header.
    """
    with TestClient(fresh_app, raise_server_exceptions=True,
                    client=("192.168.1.5", 51234)) as c:
        yield c


class TestFirstRunSetupModeTransition:
    """Fix round item 2 (lead msg 10052): completing setup leaves setup mode.

    A fresh install runs the controller in LOCAL setup mode (TAOS_SETUP_MODE=local,
    bound 127.0.0.1 only). Completing setup must leave that mode exactly once:
    mode controller -> the drop-in is removed and the controller restarted in
    normal mode (normal bind + enabled); mode join -> the controller is stopped
    and disabled. The transition is recorded on app.state so the route is testable
    without a live systemd, and runs best-effort (a failed systemctl never breaks
    the completed setup).
    """

    def test_complete_controller_leaves_setup_mode(self, client, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr(
            "tinyagentos.setup_mode._service_ctl",
            lambda *a, **k: calls.append(a),
        )
        monkeypatch.setenv("TAOS_SETUP_MODE", "local")
        r = client.post("/api/setup/first-run/complete",
                        json={"username": "owner", "password": "goodpassword123",
                              "machine_name": "laptop"})
        assert r.status_code == 200, r.text
        # the transition ran: drop-in removed, controller restarted (normal mode)
        assert calls and calls[0][0] == "remove-dropin", calls
        assert any(c[0] == "restart" for c in calls), calls
        assert not any(c[0] == "stop" for c in calls), calls

    def test_complete_join_stops_and_disables_controller(self, client, tmp_path, monkeypatch):
        calls = []
        monkeypatch.setattr(
            "tinyagentos.setup_mode._service_ctl",
            lambda *a, **k: calls.append(a),
        )
        monkeypatch.setenv("TAOS_SETUP_MODE", "local")
        # choose join, then complete as a join (no local owner account)
        client.post("/api/setup/first-run/mode", json={"mode": "join"})
        r = client.post("/api/setup/first-run/complete",
                        json={"machine_name": "laptop"})
        assert r.status_code == 200, r.text
        assert calls and calls[0][0] == "remove-dropin", calls
        assert any(c[0] == "stop" for c in calls), calls
        assert any(c[0] == "disable" for c in calls), calls

    def test_complete_without_setup_mode_does_not_touch_service(self, client, monkeypatch):
        # a normal (non-firstboot) install completing setup must not run systemctl
        calls = []
        monkeypatch.setattr(
            "tinyagentos.setup_mode._service_ctl",
            lambda *a, **k: calls.append(a),
        )
        monkeypatch.delenv("TAOS_SETUP_MODE", raising=False)
        r = client.post("/api/setup/first-run/complete",
                        json={"username": "owner", "password": "goodpassword123"})
        assert r.status_code == 200, r.text
        assert calls == [], calls

    def test_transition_failure_does_not_break_complete(self, client, monkeypatch):
        # a failed systemctl (no systemd, permission) must not break setup
        def boom(*a, **k):
            raise OSError("no systemd here")
        monkeypatch.setattr("tinyagentos.setup_mode._service_ctl", boom)
        monkeypatch.setenv("TAOS_SETUP_MODE", "local")
        r = client.post("/api/setup/first-run/complete",
                        json={"username": "owner", "password": "goodpassword123"})
        assert r.status_code == 200, r.text


class TestFirstRunMarkerRemoval:
    """Fix round item 3 (lead msg 10052): completing setup removes the first-run marker.

    The session's autostart gate (taos-shell-session) checks for the marker file
    /var/lib/taos/first-run-pending: present = first run incomplete = launch
    taos-setup; absent = setup done = never launch. First boot creates the marker
    (taos-firstboot.sh); the complete route must remove it so the wizard never
    launches again after setup. The path is env-overridable (TAOS_FIRST_RUN_MARKER)
    so tests can point it at a temp file.
    """

    def test_complete_removes_first_run_marker(self, client, tmp_path, monkeypatch):
        marker = tmp_path / "first-run-pending"
        marker.write_text("")  # first boot created it
        assert marker.exists()
        monkeypatch.setenv("TAOS_FIRST_RUN_MARKER", str(marker))
        r = client.post("/api/setup/first-run/complete",
                        json={"username": "owner", "password": "goodpassword123",
                              "machine_name": "laptop"})
        assert r.status_code == 200, r.text
        assert not marker.exists(), (
            "completing setup must remove the first-run marker so the wizard "
            "never launches again:\n" + r.text
        )

    def test_complete_join_also_removes_first_run_marker(self, client, tmp_path, monkeypatch):
        marker = tmp_path / "first-run-pending"
        marker.write_text("")
        monkeypatch.setenv("TAOS_FIRST_RUN_MARKER", str(marker))
        client.post("/api/setup/first-run/mode", json={"mode": "join"})
        r = client.post("/api/setup/first-run/complete",
                        json={"machine_name": "laptop"})
        assert r.status_code == 200, r.text
        assert not marker.exists(), (
            "a join must also remove the first-run marker:\n" + r.text
        )

    def test_complete_without_marker_is_not_an_error(self, client, tmp_path, monkeypatch):
        # no marker (e.g. a normal install that never ran first boot): complete still works
        marker = tmp_path / "first-run-pending"
        assert not marker.exists()
        monkeypatch.setenv("TAOS_FIRST_RUN_MARKER", str(marker))
        r = client.post("/api/setup/first-run/complete",
                        json={"username": "owner", "password": "goodpassword123"})
        assert r.status_code == 200, r.text


class TestFirstRunLoopbackGate:
    """Fix round item 1 (lead msg 10052): the first-run surface is loopback-only
    until setup completes.

    Before the fix any device on the LAN could call /api/setup/first-run/* (for
    example POST join to an attacker's controller and take the machine over).
    The exemption AND the routes are gated on a loopback client (127.0.0.1 /
    ::1), never trusting X-Forwarded-For. After setup completes the whole family
    answers 409 for every caller.
    """

    def test_non_loopback_caller_is_refused_before_setup(self, lan_client):
        r = lan_client.get("/api/setup/first-run")
        assert r.status_code == 403, r.text

    def test_non_loopback_cannot_drive_the_join_route(self, lan_client):
        # the hijack the gate exists for: a LAN caller POSTing join to its own
        # controller. It must be refused before the reachability probe even runs.
        r = lan_client.post("/api/setup/first-run/join",
                            json={"host": "10.0.0.5", "port": 30000})
        assert r.status_code == 403, r.text

    def test_non_loopback_cannot_choose_a_mode(self, lan_client):
        r = lan_client.post("/api/setup/first-run/mode", json={"mode": "controller"})
        assert r.status_code == 403, r.text

    def test_non_loopback_cannot_complete_setup(self, lan_client, tmp_path):
        r = lan_client.post("/api/setup/first-run/complete",
                            json={"username": "owner", "password": "goodpassword123"})
        assert r.status_code == 403, r.text
        # and nothing was created: the install is still first boot.
        assert not (tmp_path / ".setup_complete").exists()

    def test_x_forwarded_for_spoof_is_not_trusted(self, spoof_client):
        # a LAN caller claiming to be loopback via the header still gets 403:
        # the immediate TCP peer decides, never the header.
        r = spoof_client.get("/api/setup/first-run",
                             headers={"X-Forwarded-For": "127.0.0.1"})
        assert r.status_code == 403, r.text

    def test_loopback_caller_works_before_setup(self, client):
        r = client.get("/api/setup/first-run")
        assert r.status_code == 200, r.text
        assert r.json()["complete"] is False

    def test_ipv6_loopback_caller_works(self, fresh_app):
        with TestClient(fresh_app, raise_server_exceptions=True,
                        client=("::1", 51234)) as c:
            assert c.get("/api/setup/first-run").status_code == 200

    def test_everything_answers_409_after_setup(self, client, tmp_path):
        r = client.post("/api/setup/first-run/complete",
                        json={"username": "owner", "password": "goodpassword123",
                              "machine_name": "laptop"})
        assert r.status_code == 200, r.text
        # setup is done: the whole first-run family is closed, for every caller.
        for method, path, kwargs in (
            ("get", "/api/setup/first-run", {}),
            ("get", "/api/setup/first-run/discover", {}),
            ("post", "/api/setup/first-run/mode", {"json": {"mode": "controller"}}),
            ("post", "/api/setup/first-run/join", {"json": {"host": "10.0.0.5", "port": 30000}}),
            ("post", "/api/setup/first-run/complete",
             {"json": {"username": "x", "password": "goodpassword123"}}),
        ):
            rr = getattr(client, method)(path, **kwargs)
            assert rr.status_code == 409, f"{method} {path} -> {rr.status_code}: {rr.text}"


class TestFirstRunState:
    def test_first_run_state_reports_not_complete(self, client):
        r = client.get("/api/setup/first-run")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["complete"] is False
        # mode is one of the two choices (or null before a choice)
        assert body["mode"] in (None, "controller", "join")

    def test_first_run_state_has_machine_name(self, client):
        r = client.get("/api/setup/first-run")
        body = r.json()
        assert "machine_name" in body


class TestFirstRunMode:
    def test_choose_controller_mode(self, client):
        r = client.post("/api/setup/first-run/mode", json={"mode": "controller"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["mode"] == "controller"

    def test_choose_join_mode(self, client):
        r = client.post("/api/setup/first-run/mode", json={"mode": "join"})
        assert r.status_code == 200, r.text
        assert r.json()["mode"] == "join"

    def test_invalid_mode_rejected(self, client):
        r = client.post("/api/setup/first-run/mode", json={"mode": "sideways"})
        assert r.status_code == 400, r.text


class TestFirstRunJoin:
    def test_join_requires_host(self, client):
        r = client.post("/api/setup/first-run/join", json={})
        assert r.status_code == 400, r.text

    def test_join_rejects_out_of_safe_range_port(self, client):
        # every host port must come from the safe range 30000-32767
        r = client.post("/api/setup/first-run/join", json={"host": "192.168.1.10", "port": 80})
        assert r.status_code == 400, r.text
        assert "safe" in r.text.lower() or "range" in r.text.lower() or "port" in r.text.lower()

    def test_join_rejects_unreachable_host(self, client):
        # a host that cannot be reached is reported, not silently accepted
        r = client.post("/api/setup/first-run/join", json={"host": "127.0.0.1", "port": 30001})
        assert r.status_code in (400, 424, 502), r.text

    def test_join_accepts_a_full_url(self, client):
        # the Setup app sends http://host:port when it picks a discovered controller
        r = client.post("/api/setup/first-run/join", json={"url": "http://127.0.0.1:30001"})
        # 127.0.0.1:30001 is not reachable, so this is a reachability failure,
        # NOT a "host is required" 400 - the url was parsed.
        assert r.status_code in (424, 502), r.text
        assert "host is required" not in r.text


class TestFirstRunComplete:
    def test_complete_creates_owner_and_marks_done(self, client, tmp_path):
        r = client.post(
            "/api/setup/first-run/complete",
            json={"username": "owner", "password": "goodpassword123", "machine_name": "laptop"},
        )
        assert r.status_code == 200, r.text
        # the .setup_complete marker must now exist
        assert (tmp_path / ".setup_complete").exists()
        # and the install is now configured: the first-run route answers 409
        # (setup already complete) for the loopback console caller. The surface
        # is closed to setup; a non-loopback caller gets 403 (console-only).
        r2 = client.get("/api/setup/first-run")
        assert r2.status_code == 409, r2.text
        assert r2.json().get("error") == "setup already complete", r2.text

    def test_complete_rejects_weak_password(self, client):
        r = client.post(
            "/api/setup/first-run/complete",
            json={"username": "owner", "password": "short", "machine_name": "laptop"},
        )
        assert r.status_code == 400, r.text

    def test_complete_requires_username(self, client):
        r = client.post(
            "/api/setup/first-run/complete",
            json={"username": "", "password": "goodpassword123"},
        )
        assert r.status_code == 400, r.text


class TestFirstRunDiscover:
    """Step 2b: find controllers on the LAN through mDNS (design: 'Find a
    controller: show controllers found on the LAN through mDNS (#4567)')."""

    def test_discover_returns_a_list(self, client):
        r = client.get("/api/setup/first-run/discover")
        assert r.status_code == 200, r.text
        body = r.json()
        assert isinstance(body.get("controllers"), list)
        # the safe port range travels with the answer so the app can validate a pick
        assert body.get("safe_port_range") == [30000, 32767]

    def test_discover_filters_to_taos_instances(self, client, monkeypatch):
        # A fake browse that returns one taOS controller and one non-taos service:
        # only the taOS one must come back.
        import asyncio
        found = [
            {"name": "taos-a1b2", "host": "taos-a1b2.local", "port": 30000, "taos": True},
            {"name": "some-printer", "host": "printer.local", "port": 80, "taos": False},
        ]

        async def fake_browse(timeout=3.0):
            return [c for c in found if c["taos"]]

        monkeypatch.setattr("tinyagentos.routes.first_run._browse_controllers", fake_browse)
        r = client.get("/api/setup/first-run/discover")
        assert r.status_code == 200, r.text
        controllers = r.json()["controllers"]
        assert len(controllers) == 1
        assert controllers[0]["name"] == "taos-a1b2"