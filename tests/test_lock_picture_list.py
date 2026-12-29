"""The lock screen's agent list ends above the taOS name, the phone keyboard
fits a narrow screen, and the settings the lock screen reads are the
controller's one set, whoever else has an account on it.
"""
# The fixtures are taken from test_lock_picture and used by name.
# ruff: noqa: F811
from __future__ import annotations

import re

import pytest
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import bound_csrf_token
from test_lock_picture import UA, _page, _save, app, owner  # noqa: F401
from tinyagentos.routes.onscreen_keyboard import OSK_STYLE

CAP = '.ls-head:has(> .ls-feed[data-view="agents"])'


@pytest.mark.asyncio
@pytest.mark.parametrize("wallpaper", [
    "dune-taos", "neural-taos", "graphite", "default", "flow", "mesh", "terrain",
])
async def test_the_list_ends_above_a_picture_with_the_name(app, owner, wallpaper):
    await _save(owner, wallpaper=wallpaper)
    assert CAP in await _page(app)


@pytest.mark.asyncio
@pytest.mark.parametrize("wallpaper", ["dune", "fjord", "mesh-plain", "midnight"])
async def test_the_list_is_free_over_a_picture_without_the_name(app, owner, wallpaper):
    await _save(owner, wallpaper=wallpaper)
    page = await _page(app)
    assert "--ls-picture" in page
    assert CAP not in page


@pytest.mark.asyncio
async def test_it_is_the_shown_picture_that_counts(app, owner):
    await _save(owner, wallpaper="dune-taos", lockOwn=True, lockWallpaper="mesh-plain")
    assert CAP not in await _page(app)
    await _save(owner, lockWallpaper="gone-for-good")
    assert CAP in await _page(app)


@pytest.mark.asyncio
async def test_a_second_person_reads_the_same_settings_and_cannot_write_them(app, owner):
    mgr = app.state.auth
    code = mgr.add_user_invite("guest", "owner")
    mgr.complete_invite("guest", code, "Second Person", "", "another made-up password")
    await _save(owner, wallpaper="dune-taos")
    token = mgr.create_session(user_id=mgr.find_user("guest")["id"])
    transport = ASGITransport(app=app, client=("192.0.2.8", 50000))
    async with AsyncClient(transport=transport, base_url="http://localhost:6969",
                           cookies={"taos_session": token},
                           headers={"User-Agent": UA}) as guest:
        csrf = bound_csrf_token(app, token)
        guest.cookies.set("csrf_token", csrf)
        guest.headers["X-CSRF-Token"] = csrf
        assert (await guest.get("/api/desktop/settings")).json()["wallpaper"] == "dune-taos"
        refused = await guest.put("/api/desktop/settings", json={"wallpaper": "midnight"})
    assert refused.status_code == 403
    assert list(await app.state.desktop_settings.export_all()) == ["user"]
    # Two accounts: there is no lock screen whose owner could be guessed.
    assert mgr.lock_screen_user() is None
    assert "--ls-picture" not in await _page(app)


def test_keys_may_narrow_on_a_phone_but_keep_their_height():
    narrow = re.search(r"@media \(max-width: (\d+)px\) \{(.*?)\n\}", OSK_STYLE, re.S)
    assert narrow, "nothing lets the ten keys of a row fit a narrow screen"
    # Ten 44px keys, nine 6px gaps and the panel's 20px of padding need 514px.
    assert int(narrow[1]) >= 513
    assert "min-width: 0" in narrow[2]
    assert "height" not in narrow[2]
