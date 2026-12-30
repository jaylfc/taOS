"""The lock screen's picture: the desktop's own, or one the owner chose.

Driven through the real routes: PUT /api/desktop/settings stores the choice,
GET /auth/login on the console draws the lock screen with it.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import bound_csrf_token
from tinyagentos.auth import AuthManager
from tinyagentos.console_secret import cookie_value

ROOT = Path(__file__).resolve().parents[1]
UA = "Mozilla/5.0 (Linux; taOS kiosk) Chromium/131"
LOOKS = ("neural", "flow", "mesh", "terrain", "fjord", "dune")
# Without the name, Fjord and Dune are the pictures the web already had.
NAMED = {look: f"{look}-taos" for look in LOOKS}
PLAIN = {look: (look if look in ("fjord", "dune") else f"{look}-plain") for look in LOOKS}


@pytest.fixture()
def app(tmp_path, monkeypatch):
    from tinyagentos.app import create_app

    monkeypatch.delenv("TAOS_DATA_DIR", raising=False)
    application = create_app(data_dir=tmp_path)
    mgr = AuthManager(tmp_path)
    mgr.setup_user("owner", "Device Owner", "", "correct horse battery staple")
    application.state.auth = mgr
    return application


@pytest_asyncio.fixture()
async def owner(app):
    """The owner signed in from another device (saves settings)."""
    store = app.state.desktop_settings
    await store.init()
    token = app.state.auth.create_session(user_id=app.state.auth.find_user("owner")["id"])
    transport = ASGITransport(app=app, client=("192.0.2.7", 50000))
    async with AsyncClient(transport=transport, base_url="http://localhost:6969",
                           cookies={"taos_session": token},
                           headers={"User-Agent": UA}) as c:
        csrf = bound_csrf_token(app, token)
        c.cookies.set("csrf_token", csrf)
        c.headers["X-CSRF-Token"] = csrf
        yield c
    await store.close()


async def _page(app, host="127.0.0.1"):
    cookies = {"taos_console": cookie_value("1")} if host == "127.0.0.1" else {}
    transport = ASGITransport(app=app, client=(host, 51234))
    async with AsyncClient(transport=transport, base_url="http://localhost:6969",
                           cookies=cookies, headers={"User-Agent": UA}) as c:
        res = await c.get("/auth/login")
    assert res.status_code == 200
    return res.text


def _pictures(page):
    return set(re.findall(r"/static/(wallpapers/[a-z-]+/[a-z]+-\d+x\d+\.jpg|wallpaper[a-z-]*\.png)", page))


def _ids(page):
    return {p.split("/")[1] for p in _pictures(page) if p.startswith("wallpapers/")}


async def _save(owner, **body):
    res = await owner.put("/api/desktop/settings", json=body)
    assert res.status_code == 200, res.text


@pytest.mark.asyncio
async def test_choice_is_saved_and_read_back(app, owner):
    await _save(owner, wallpaper="dune-taos", lockOwn=True, lockWallpaper="mesh-plain")
    saved = (await owner.get("/api/desktop/settings")).json()
    assert (saved["lockOwn"], saved["lockWallpaper"]) == (True, "mesh-plain")


@pytest.mark.asyncio
async def test_a_present_choice_is_unchanged(app, owner):
    await _save(owner, wallpaper="dune")
    saved = (await owner.get("/api/desktop/settings")).json()
    assert saved["wallpaper"] == "dune"
    assert saved["lockOwn"] is False  # the standard is "same as the desktop"
    await _save(owner, lockOwn=True, lockWallpaper="flow-taos")
    assert (await owner.get("/api/desktop/settings")).json()["wallpaper"] == "dune"


@pytest.mark.asyncio
async def test_lock_screen_shows_the_desktop_picture_name_included(app, owner):
    await _save(owner, wallpaper="dune-taos")
    page = await _page(app)
    assert _ids(page) == {"dune-taos"}
    # one file per screen class: phone, desktop, ultrawide, super-ultrawide
    assert {p.split("-", 2)[-1] for p in _pictures(page)} == {
        "1080x2400.jpg", "2560x1440.jpg", "3440x1440.jpg", "3840x1200.jpg"}


@pytest.mark.asyncio
async def test_light_desktop_gives_the_light_picture(app, owner):
    await _save(owner, wallpaper="dune-taos", wallpaperScheme="light")
    pictures = _pictures(await _page(app))
    assert pictures and all("/light-" in p for p in pictures)


@pytest.mark.asyncio
async def test_own_picture_and_back_to_the_desktop_s(app, owner):
    await _save(owner, wallpaper="dune-taos", lockOwn=True, lockWallpaper="fjord-taos")
    assert _ids(await _page(app)) == {"fjord-taos"}
    await _save(owner, lockOwn=False)
    assert _ids(await _page(app)) == {"dune-taos"}


@pytest.mark.asyncio
@pytest.mark.parametrize("gone", ["not-installed", "../../etc", "", None, 7])
async def test_a_missing_own_picture_falls_back_to_the_desktop_s(app, owner, gone):
    await _save(owner, wallpaper="flow-taos", lockOwn=True, lockWallpaper=gone)
    assert _ids(await _page(app)) == {"flow-taos"}


@pytest.mark.asyncio
async def test_an_unsaved_desktop_is_the_standard_graphite(app, owner):
    assert "wallpaper-graphite.png" in _pictures(await _page(app))


@pytest.mark.asyncio
async def test_a_wallpaper_the_server_cannot_draw_leaves_the_screen_plain(app, owner):
    await _save(owner, wallpaper="wallhaven-123")
    assert _pictures(await _page(app)) == set()


@pytest.mark.asyncio
async def test_the_picture_is_not_told_to_other_screens(app, owner):
    await _save(owner, wallpaper="dune-taos")
    assert _pictures(await _page(app, host="192.0.2.9")) == set()


@pytest.mark.parametrize("wid", [*NAMED.values(), *PLAIN.values()])
def test_every_look_ships_its_files(wid):
    folder = ROOT / "static" / "wallpapers" / wid
    for scheme in ("dark", "light"):
        for size in ("1080x2400", "3440x1440", "3840x1200"):
            assert (folder / f"{scheme}-{size}.jpg").is_file()
        assert any((folder / f"{scheme}-{s}.jpg").is_file() for s in ("2560x1440", "3840x2160"))
    assert (folder / "thumb.jpg").is_file() and (folder / "thumb-light.jpg").is_file()


def test_every_gradient_of_the_desktop_has_its_twin_on_the_server():
    from tinyagentos.lock_picture import GRADIENTS

    store = (ROOT / "desktop/src/stores/theme-store.ts").read_text()
    web = dict(re.findall(r'id: "([a-z-]+)",\s*label: "[^"]+",\s*image: "(linear-gradient\([^"]+\))"', store))
    assert web and web == GRADIENTS


def _luminance(rgb):
    def linear(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_text_keeps_4_5_contrast_over_every_look(scheme):
    """The clock and password bands are veiled; measure the worst pixel of those
    bands in every look, then veil it and set the text on it as the page does."""
    from PIL import Image

    from tinyagentos.lock_picture import DARK, LIGHT, SCRIM, TEXT_ALPHA

    veil, ink = LIGHT if scheme == "light" else DARK
    hardest = min if scheme == "light" else max
    worst = 99.0
    for wid in [*NAMED.values(), *PLAIN.values()]:
        for path in (ROOT / "static" / "wallpapers" / wid).glob(f"{scheme}-*x*.jpg"):
            with Image.open(path) as img:
                small = img.convert("RGB").resize((img.width // 8, img.height // 8))
            w, h = small.size
            for top, bottom in ((0.0, 0.31), (0.78, 1.0)):
                band = small.crop((0, int(h * top), w, int(h * bottom)))
                pixel = hardest(band.getdata(), key=_luminance)
                under = [p * (1 - SCRIM) + v * SCRIM for p, v in zip(pixel, veil)]
                text = [i * TEXT_ALPHA + u * (1 - TEXT_ALPHA) for i, u in zip(ink, under)]
                high, low = sorted((_luminance(text), _luminance(under)), reverse=True)
                worst = min(worst, (high + 0.05) / (low + 0.05))
    assert worst >= 4.5, worst


@pytest.mark.parametrize("wallpaper, ink", [("dune-taos", "rgba(16,16,20"), ("default", "rgba(255,255,255")])
def test_the_text_follows_the_picture_s_lightness(wallpaper, ink):
    from tinyagentos.lock_picture import style_for

    style = style_for({"wallpaper": wallpaper, "wallpaperScheme": "light"})
    assert f"body.lockscreen-on .ls-empty b {{ color: {ink}" in style
