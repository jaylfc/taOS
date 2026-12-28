"""Startup drop of empty-id sessions, setup race re-check, cross-site refusal,
password minimum on /setup/complete."""
from __future__ import annotations

import json
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos.app import create_app
from tinyagentos.auth import AuthManager


def _seed(data_dir, entries):
    (data_dir / ".auth_sessions").write_text(json.dumps(entries))


def _live(uid, long=False):
    return {"user_id": uid, "expires_at": time.time() + 86400 * 7, "long_lived": long}


def test_startup_drops_empty_id_sessions_once(tmp_path):
    _seed(tmp_path, {"legacyA": _live(""), "legacyB": _live("", True),
                     "floaty": time.time() + 9999, "person": _live("u123")})
    mgr = AuthManager(tmp_path)
    assert mgr.validate_session("legacyA") is None
    assert mgr.validate_session("legacyB") is None
    assert mgr.validate_session("floaty") is None
    assert (tmp_path / ".auth_sessions").read_text().count("legacyA") == 0
    assert mgr._sessions.get("person") is not None
    # a legacy session minted AFTER the drop survives later restarts
    mgr.set_password("legacypass123")
    tok = mgr.create_session()
    mgr2 = AuthManager(tmp_path)
    assert mgr2.validate_session(tok) == ""


@pytest.mark.asyncio
async def test_legacy_cookie_from_before_the_upgrade_needs_a_new_sign_in(tmp_path):
    import yaml
    (tmp_path / "config.yaml").write_text(yaml.dump({
        "server": {"host": "0.0.0.0", "port": 6969}, "backends": [], "qmd": {"url": "http://localhost:7832"},
        "agents": [], "metrics": {"poll_interval": 30, "retention_days": 30}}))
    _seed(tmp_path, {"oldcookie": _live("")})
    app = create_app(data_dir=tmp_path)
    app.state._startup_complete = True
    app.state.auth.set_password("legacypass123")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           cookies={"taos_session": "oldcookie"}) as c:
        assert (await c.get("/auth/me")).status_code == 401


@pytest_asyncio.fixture
async def anon(app):
    app.state._startup_complete = True
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_setup_complete_rechecks_after_the_form_is_read(app, anon, monkeypatch):
    """/auth/setup wins the race while the form body is being read."""
    import starlette.requests as sr
    orig = sr.Request.form

    async def racing_form(self, *a, **k):
        out = await orig(self, *a, **k)
        app.state.auth.setup_user("admin", "Admin", "", "adminpass123")
        return out

    monkeypatch.setattr(sr.Request, "form", racing_form)
    r = await anon.post("/setup/complete", data={"password": "attackerpass123"}, follow_redirects=False)
    assert r.status_code == 409
    assert not app.state.auth._password_file.exists()
    assert "taos_session" not in r.headers.get("set-cookie", "")


@pytest.mark.asyncio
@pytest.mark.parametrize("path,data", [
    ("/setup/complete", {"password": "firstpass123"}),
    ("/auth/setup", {"username": "owner", "password": "firstpass123"}),
])
@pytest.mark.parametrize("hdrs", [
    {"Sec-Fetch-Site": "cross-site"},
    {"Origin": "https://evil.example"},
])
async def test_setup_forms_refuse_cross_site(app, anon, path, data, hdrs):
    r = await anon.post(path, data=data, headers=hdrs, follow_redirects=False)
    assert r.status_code == 403, r.text
    assert not app.state.auth.is_configured()
    assert "taos_session" not in r.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_setup_forms_accept_same_origin_and_plain_posts(app, anon):
    r = await anon.post("/setup/complete", data={"password": "firstpass123"},
                        headers={"Sec-Fetch-Site": "same-origin", "Origin": "http://test"},
                        follow_redirects=False)
    assert r.status_code == 303 and "taos_session" in r.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_setup_form_accepts_null_origin_when_browser_says_same_origin(app, anon):
    """Firefox/Chromium send Origin: null on a form POST under no-referrer;
    Sec-Fetch-Site: same-origin still proves this is our own page."""
    r = await anon.post("/auth/setup", data={"username": "owner", "password": "firstpass123"},
                        headers={"Origin": "null", "Sec-Fetch-Site": "same-origin"},
                        follow_redirects=False)
    assert r.status_code == 303, r.text
    assert "taos_session" in r.headers.get("set-cookie", "")
    assert app.state.auth.is_configured()


@pytest.mark.asyncio
async def test_setup_form_refuses_null_origin_without_same_origin_signal(app, anon):
    r = await anon.post("/auth/setup", data={"username": "owner", "password": "firstpass123"},
                        headers={"Origin": "null"}, follow_redirects=False)
    assert r.status_code == 403, r.text
    assert not app.state.auth.is_configured()
    assert "taos_session" not in r.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_setup_complete_has_a_minimum_password_length(app, anon):
    r = await anon.post("/setup/complete", data={"password": "short"}, follow_redirects=False)
    assert r.status_code == 400
    assert not app.state.auth._password_file.exists()
    assert not app.state.auth.is_configured()
