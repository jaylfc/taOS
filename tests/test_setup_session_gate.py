"""POST /setup/complete must never hand out a session on a set-up install,
and an empty-user-id session must not be read as the first (admin) user."""
from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks

ATTACK = {"password": "attackerpass123"}


@pytest_asyncio.fixture
async def anon(app):
    app.state._startup_complete = True
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def _marker(app):
    return app.state.config_path.parent / ".setup_complete"


def _legacy_pw(app):
    return app.state.auth._password_file


@pytest.mark.asyncio
async def test_anonymous_setup_complete_on_configured_install_is_refused(app, anon):
    auth = app.state.auth
    auth.setup_user("admin", "Admin", "", "adminpass123")
    marker = _marker(app)
    marker.unlink(missing_ok=True)
    r = await anon.post("/setup/complete", data=ATTACK, follow_redirects=False)
    assert r.status_code == 409, r.text
    assert "taos_session" not in r.headers.get("set-cookie", "")
    assert not marker.exists()
    assert not _legacy_pw(app).exists()
    assert (await anon.get("/auth/me")).status_code == 401
    assert (await anon.get("/api/agents")).status_code == 401


@pytest.mark.asyncio
async def test_empty_id_session_is_not_the_first_user_once_accounts_exist(app, anon):
    app.state.auth.setup_user("admin", "Admin", "", "adminpass123")
    token = app.state.auth.create_session()  # user_id ""
    anon.cookies.set("taos_session", token)
    assert (await anon.get("/auth/me")).status_code == 401
    assert (await anon.get("/api/agents")).status_code == 401


@pytest.mark.asyncio
async def test_first_run_setup_still_works_end_to_end(app, anon):
    assert not app.state.auth.is_configured()
    r = await anon.post("/setup/complete", data=ATTACK, follow_redirects=False)
    assert r.status_code == 303, r.text
    assert "taos_session" in r.headers.get("set-cookie", "")
    assert _marker(app).exists()
    assert (await anon.get("/auth/me")).status_code == 200      # the session it minted
    # the password it set signs in afterwards
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           event_hooks=csrf_event_hooks()) as c2:
        r = await c2.post("/auth/login", json={"password": ATTACK["password"]})
        assert r.status_code == 200, r.text


@pytest.mark.asyncio
async def test_existing_user_session_unaffected(app, anon):
    auth = app.state.auth
    auth.setup_user("admin", "Admin", "", "adminpass123")
    rec = auth.find_user("admin")
    anon.cookies.set("taos_session", auth.create_session(user_id=rec["id"], long_lived=True))
    r = await anon.get("/auth/me")
    assert r.status_code == 200 and r.json()["user"]["username"] == "admin"
    assert (await anon.get("/api/agents")).status_code == 200


@pytest.mark.asyncio
async def test_legacy_single_password_install_still_signs_in(app, anon):
    app.state.auth.set_password("legacypass123")
    assert app.state.auth.is_legacy_single_password()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           event_hooks=csrf_event_hooks()) as c:
        r = await c.post("/auth/login", json={"password": "legacypass123"})
        assert r.status_code == 200, r.text
        assert (await c.get("/auth/me")).status_code == 200
        assert (await c.get("/api/agents")).status_code == 200
    # and the anonymous setup call is still refused on it
    r = await anon.post("/setup/complete", data=ATTACK, follow_redirects=False)
    assert r.status_code == 409
