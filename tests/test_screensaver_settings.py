"""Screensaver settings: one shared list, stored per person on the controller.

Design test 17 for the API. A member can save a row kept for the person.
Another person cannot read it. An unknown key, or a value outside the choices,
is refused. Rows kept on the device are listed and are not written here.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.app import create_app

PATH = "/api/desktop/screensaver"
CATALOG = Path(__file__).resolve().parents[1] / "shared" / "scene" / "settings.json"
FIELDS = ("key", "words", "line", "group", "kind", "choices", "default", "kept", "note")

# key -> (line, kept, default). kept is P person, D device, L power.json, or None.
EXPECTED = {
    "preview": ("Preview", None, None),
    "screensaver": ("Screensaver", "L", "on"),
    "start_after": ("Start after", "L", 10),
    "require_password": ("Require password", "L", "15"),
    "display_off": ("Turn display off", "L", "180"),
    "at_night": ("At night", "D", "darker"),
    "night_hours": ("Night hours", "D", {"from": "23:00", "to": "07:00"}),
    "on_battery": ("On battery", "L", "off"),
    "scene": ("Scene", "P", "neurons"),
    "change_scene": ("Change scene", "P", "never"),
    "style": ("Style", "P", "full_cyber"),
    "colours": ("Colours", "P", "own"),
    "speed": ("Speed", "P", 100),
    "brightness": ("Brightness", "D", 70),
    "glow": ("Glow, trails, dust", "P", 70),
    "trails": ("Glow, trails, dust", "P", 60),
    "dust": ("Glow, trails, dust", "P", 50),
    "scene_options": ("Options of the scene", "P", {}),
    "show_agents": ("Show", "P", "on"),
    "show_sessions": ("Show", "P", "on"),
    "show_services": ("Show", "P", "on"),
    "show_models": ("Show", "P", "on"),
    "names": ("Names", "P", "on"),
    "news_cards": ("News cards", "P", "on"),
    "card_text": ("Text in news cards", "P", "off"),
    "hour_ring": ("Ring of the last hour", "P", "on"),
    "clock": ("Clock", "P", "off"),
    "private_view": ("Private view", "D", "off"),
    "while_locked": ("While locked", "D", "movement"),
    "agents_shown": ("Agents that may appear", "P", []),
    "mouse": ("Mouse", "D", "looks_around"),
    "hot_corner": ("Hot corner", "D", "none"),
    "keep_away_fullscreen": ("Keep away during full screen, calls", "D", "on"),
    "keep_away_calls": ("Keep away during full screen, calls", "D", "on"),
    "play_on": ("Play on", "D", "all"),
    "picture_per_monitor": ("Picture per monitor", "D", "each"),
    "scene_per_monitor": ("Scene per monitor", "D", "same"),
    "wallpaper": ("Moving wallpaper", "P", "off"),
    "wallpaper_activity": ("Real activity in the wallpaper", "P", "off"),
    "stop_when_covered": ("Stop when covered", "D", "on"),
    "quality": ("Quality", "D", "automatic"),
    "frames": ("Frames per second", "D", 30),
    "reduce_motion": ("Reduce motion", "D", "follow_system"),
    "in_step": ("In step with my other devices", "P", "on"),
    "same_look": ("Same look on all my devices", "D", "on"),
    "status": ("Back to defaults", None, None),
}


def _catalog():
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def _by_key(body):
    return {row["key"]: row for row in body["rows"]}


def _overrides(body):
    return {row["key"]: row["value"] for row in body["rows"] if row["value"] != row["default"]}


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.delenv("TAOS_DATA_DIR", raising=False)
    application = create_app(data_dir=tmp_path)
    application.state.auth.setup_user("admin", "Admin", "", "adminpass1")
    return application


def _member(app, username):
    auth = app.state.auth
    code = auth.add_user_invite(username, "admin")
    auth.complete_invite(username, code, username.title(), "", "memberpass1")
    record = auth.find_user(username)
    assert record["is_admin"] is False
    token = auth.create_session(user_id=record["id"], long_lived=True)
    return record, token


def _client(app, token=None, hooks=True):
    cookies = {"taos_session": token} if token else {}
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies=cookies,
        event_hooks=csrf_event_hooks() if hooks else None,
    )


def test_the_shared_list_is_every_row_of_section_6():
    data = _catalog()
    assert data["v"] == 1
    assert data["search_words"] == [
        "screensaver", "idle picture", "live wallpaper", "visualiser",
    ]
    rows = _by_key(data)
    assert list(rows) == list(EXPECTED)
    for key, (line, kept, default) in EXPECTED.items():
        row = rows[key]
        assert row["line"] == line
        assert row["kept"] == kept
        assert row["default"] == default
        assert row["words"]
    locked = rows["while_locked"]["choices"]
    assert [c["value"] for c in locked] == ["movement", "decoration", "dark"]
    assert [c["words"] for c in locked] == [
        "Movement without names", "Decoration only", "Still dark lock screen",
    ]
    mouse = rows["mouse"]["choices"]
    assert [c["value"] for c in mouse] == ["looks_around", "ends_it"]
    assert [c["words"] for c in mouse] == ["Looks around", "Ends it"]
    password = rows["require_password"]
    assert "15" in [c["value"] for c in password["choices"]]
    assert password["note"].startswith("15 minutes")
    assert "new desktop" in rows["screensaver"]["note"]
    assert "existing" in rows["screensaver"]["note"]
    assert rows["card_text"]["note"] == "Shows what agents say or ask"
    assert "activity_shown" in rows["agents_shown"]["note"]


@pytest.mark.asyncio
async def test_the_api_serves_the_same_list_and_defaults(app):
    _record, token = _member(app, "ada")
    async with _client(app, token) as client:
        response = await client.get(PATH)
    assert response.status_code == 200, response.text
    body = response.json()
    catalog = _catalog()
    assert body["v"] == catalog["v"]
    assert body["search_words"] == catalog["search_words"]
    assert [row["key"] for row in body["rows"]] == [row["key"] for row in catalog["rows"]]
    for got, src in zip(body["rows"], catalog["rows"]):
        for field in FIELDS:
            assert got.get(field) == src.get(field)
        assert got["value"] == src["default"]
        assert got["writable"] is (src.get("kept") == "P" and src["kind"] in {"choice", "percent", "object"})
    assert _overrides(body) == {}


@pytest.mark.asyncio
async def test_a_member_can_save_and_another_person_cannot_read(app):
    ada, ada_token = _member(app, "ada")
    bob, bob_token = _member(app, "bob")
    admin = app.state.auth.find_user("admin")
    admin_token = app.state.auth.create_session(user_id=admin["id"], long_lived=True)
    async with _client(app, ada_token) as ada_client, _client(app, bob_token) as bob_client:
        saved = await ada_client.put(PATH, json={"key": "style", "value": "calm"})
        assert saved.status_code == 200, saved.text
        assert _overrides(saved.json()) == {"style": "calm"}
        again = await ada_client.put(PATH, json={"key": "speed", "value": 80})
        assert again.status_code == 200, again.text
        assert _overrides(again.json()) == {"style": "calm", "speed": 80}
        ada_view = await ada_client.get(PATH)
        bob_view = await bob_client.get(PATH)
        bob_query = await bob_client.get(PATH, params={"user_id": ada["id"]})
    assert _overrides(ada_view.json()) == {"style": "calm", "speed": 80}
    assert _overrides(bob_view.json()) == {}
    assert _overrides(bob_query.json()) == {}
    async with _client(app, admin_token) as admin_client:
        admin_view = await admin_client.get(PATH)
        sneaky = await admin_client.put(
            PATH, json={"key": "style", "value": "minimal", "user_id": ada["id"]},
        )
    assert _overrides(admin_view.json()) == {}
    assert sneaky.status_code == 422
    async with _client(app, ada_token) as ada_client:
        assert _overrides((await ada_client.get(PATH)).json()) == {"style": "calm", "speed": 80}


@pytest.mark.asyncio
async def test_unknown_keys_and_values_outside_the_choices_are_refused(app):
    _ada, token = _member(app, "ada")
    async with _client(app, token) as client:
        first = await client.put(PATH, json={"key": "style", "value": "calm"})
        assert first.status_code == 200, first.text
        refused = []
        for body in (
            {"key": "not_a_setting", "value": "calm"},
            {"key": "style", "value": "neon"},
            {"key": "style", "value": True},
            {"key": "speed", "value": 19},
            {"key": "speed", "value": 201},
            {"key": "speed", "value": True},
            {"key": "speed", "value": "100"},
            {"key": "names", "value": "yes"},
            {"key": "scene_options", "value": {"speed": 2}},
            {"key": "mouse", "value": "ends_it"},
            {"key": "require_password", "value": "5"},
            {"key": "screensaver", "value": "off"},
            {"key": "while_locked", "value": "dark"},
            {"key": "agents_shown", "value": ["ada"]},
        ):
            response = await client.put(PATH, json=body)
            refused.append((body["key"], body["value"], response.status_code))
            assert response.status_code == 422, (body, response.text)
        view = await client.get(PATH)
    assert refused
    assert _overrides(view.json()) == {"style": "calm"}


@pytest.mark.asyncio
async def test_bounds_of_a_percent_row_are_kept(app):
    _ada, token = _member(app, "ada")
    async with _client(app, token) as client:
        low = await client.put(PATH, json={"key": "speed", "value": 20})
        high = await client.put(PATH, json={"key": "glow", "value": 0})
        top = await client.put(PATH, json={"key": "dust", "value": 100})
        assert low.status_code == high.status_code == top.status_code == 200
        assert _overrides((await client.get(PATH)).json()) == {
            "speed": 20, "glow": 0, "dust": 100,
        }


@pytest.mark.asyncio
async def test_no_session_and_the_host_token_are_refused(app):
    _ada, token = _member(app, "ada")
    async with _client(app, token) as client:
        assert (await client.put(PATH, json={"key": "style", "value": "minimal"})).status_code == 200
    async with _client(app, token=None) as stranger:
        assert (await stranger.get(PATH)).status_code == 401
        assert (await stranger.put(PATH, json={"key": "style", "value": "calm"})).status_code == 401
    host = app.state.auth.get_local_token()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {host}"},
    ) as script:
        assert (await script.get(PATH)).status_code == 403
        assert (await script.put(PATH, json={"key": "style", "value": "calm"})).status_code in (401, 403)
    async with _client(app, token) as client:
        assert _overrides((await client.get(PATH)).json()) == {"style": "minimal"}


@pytest.mark.asyncio
async def test_a_save_without_the_csrf_token_does_not_write(app):
    _ada, token = _member(app, "ada")
    async with _client(app, token, hooks=False) as bare:
        refused = await bare.put(PATH, json={"key": "style", "value": "calm"})
    assert refused.status_code == 403
    async with _client(app, token) as client:
        assert _overrides((await client.get(PATH)).json()) == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("saved", ["{not json", "[1, 2]", '"x"', '{"v": 1, "values": []}', None])
async def test_a_corrupt_file_is_not_reported_as_the_defaults(app, saved):
    ada, token = _member(app, "ada")
    folder = Path(app.state.data_dir) / "screensaver"
    folder.mkdir(mode=0o700)
    if saved is None:  # something else stands where the file should be
        (folder / f"{ada['id']}.json").mkdir()
    else:
        (folder / f"{ada['id']}.json").write_text(saved, encoding="utf-8")
    async with _client(app, token) as client:
        response = await client.get(PATH)
    assert response.status_code == 500, response.text
    assert response.json().get("rows") is None
    assert "default" not in response.text
