"""First-run setup cross-site checks (JSON and proxy) and the empty-id cleanup marker."""
import json

import pytest
import yaml
from httpx import ASGITransport, AsyncClient

from tinyagentos.app import create_app
from tinyagentos.auth import AuthManager

PUBLIC = "taos.example.com"
UPSTREAM = "127.0.0.1:6969"


def _app(tmp_path, server_extra=None):
    server = {"host": "0.0.0.0", "port": 6969}
    server.update(server_extra or {})
    (tmp_path / "config.yaml").write_text(yaml.dump({
        "server": server, "backends": [], "qmd": {"url": "http://localhost:7832"},
        "agents": [], "metrics": {"poll_interval": 30, "retention_days": 30},
    }))
    app = create_app(data_dir=tmp_path)
    app.state._startup_complete = True
    return app


def _client(app):
    # Host is what a Host-rewriting proxy sends upstream.
    return AsyncClient(transport=ASGITransport(app=app), base_url=f"http://{UPSTREAM}")


BODY = {"username": "owner", "password": "owner-pass-123"}


@pytest.mark.asyncio
async def test_json_setup_from_another_site_is_refused(tmp_path):
    app = _app(tmp_path)
    async with _client(app) as c:
        r = await c.post("/auth/setup", json=BODY, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert not app.state.auth.is_configured()


@pytest.mark.asyncio
async def test_json_setup_same_origin_still_works(tmp_path):
    app = _app(tmp_path)
    async with _client(app) as c:
        r = await c.post("/auth/setup", json=BODY, headers={"Origin": f"http://{UPSTREAM}"})
    assert r.status_code == 200, r.text
    assert app.state.auth.is_configured()


@pytest.mark.asyncio
async def test_setup_through_proxy_untrusted_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("TAOS_TRUSTED_FORWARDED_HOSTS", raising=False)
    app = _app(tmp_path)
    async with _client(app) as c:
        r = await c.post("/auth/setup", json=BODY, headers={
            "Origin": f"https://{PUBLIC}", "X-Forwarded-Host": PUBLIC,
        })
    assert r.status_code == 403
    assert not app.state.auth.is_configured()


@pytest.mark.asyncio
async def test_setup_through_trusted_proxy_via_config(tmp_path, monkeypatch):
    monkeypatch.delenv("TAOS_TRUSTED_FORWARDED_HOSTS", raising=False)
    app = _app(tmp_path, {"trusted_forwarded_hosts": [PUBLIC]})
    async with _client(app) as c:
        r = await c.post("/auth/setup", json=BODY, headers={
            "Origin": f"https://{PUBLIC}", "X-Forwarded-Host": PUBLIC,
        })
    assert r.status_code == 200, r.text
    assert app.state.auth.is_configured()


@pytest.mark.asyncio
async def test_setup_through_trusted_proxy_via_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_TRUSTED_FORWARDED_HOSTS", f"other.example, {PUBLIC}")
    app = _app(tmp_path)
    async with _client(app) as c:
        r = await c.post("/setup/complete", data={"password": "owner-pass-123"}, headers={
            "Origin": f"https://{PUBLIC}", "X-Forwarded-Host": PUBLIC,
        })
    assert r.status_code != 403, r.text


@pytest.mark.asyncio
async def test_trusted_list_does_not_admit_a_different_forwarded_host(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_TRUSTED_FORWARDED_HOSTS", PUBLIC)
    app = _app(tmp_path)
    async with _client(app) as c:
        r = await c.post("/auth/setup", json=BODY, headers={
            "Origin": "https://evil.example", "X-Forwarded-Host": "evil.example",
        })
    assert r.status_code == 403
    assert not app.state.auth.is_configured()


def test_unreadable_session_store_leaves_marker_unwritten(tmp_path):
    (tmp_path / ".auth_sessions").write_text("{not json")
    AuthManager(tmp_path)
    assert not (tmp_path / ".sessions_emptyid_dropped").exists()

    (tmp_path / ".auth_sessions").write_text(json.dumps({
        "legacy": {"user_id": "", "expires_at": 9999999999},
        "real": {"user_id": "u1", "expires_at": 9999999999},
    }))
    AuthManager(tmp_path)
    assert (tmp_path / ".sessions_emptyid_dropped").exists()
    kept = json.loads((tmp_path / ".auth_sessions").read_text())
    assert "legacy" not in kept
