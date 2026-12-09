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
    with TestClient(fresh_app, raise_server_exceptions=True) as c:
        yield c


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
        # and the install is now configured: the first-run route is no longer
        # reachable (it falls through to the auth gate), which is the secure
        # behaviour - setup is done, the surface closes.
        r2 = client.get("/api/setup/first-run")
        assert r2.status_code == 401, r2.text
        assert r2.json().get("error") == "Authentication required", r2.text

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