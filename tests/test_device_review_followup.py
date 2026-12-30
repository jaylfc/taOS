"""An avatar belongs to its owner's agent, and a blocked or removed device
takes no right."""
from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos import agent_avatars as avatars


async def _outside(app, owner, name):
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    rec = await registry.register(
        framework="claude-code", display_name=name, handle="",
        user_id=owner, origin="external-selfjoin",
    )
    if rec["status"] != "active":
        await registry.set_status(rec["canonical_id"], "active")


async def _avatar(app, owner, name):
    d = await app.state.device_store.register(user_id=owner, platform="ios")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver:6969"
    ) as c:
        r = await c.get(
            f"/api/device/v1/agents/{name}/avatar?size=96",
            headers={"Authorization": f"Bearer {d['scoped_token']}"})
    return r.status_code


@pytest.fixture
def pictures(tmp_path, monkeypatch):
    from PIL import Image

    monkeypatch.setattr(avatars, "LOCK_AVATAR_DIR", str(tmp_path))
    for name in ("victim", "mine"):
        Image.new("RGB", (100, 100), (80, 80, 80)).save(tmp_path / f"{name}.jpg")


@pytest.mark.asyncio
@pytest.mark.parametrize("claimed", ["victim", "Victim"])
async def test_a_name_does_not_open_another_owners_picture(app, client, pictures, claimed):
    app.state.config.agents = [
        {"name": "victim", "framework": "openclaw", "user_id": "owner-2"}]
    await _outside(app, "owner-1", claimed)
    assert await _avatar(app, "owner-1", claimed) == 404
    # the picture is stored by name, so a name two owners use opens for neither
    assert await _avatar(app, "owner-2", "victim") == 404


@pytest.mark.asyncio
async def test_two_owners_outside_agents_of_one_name_share_no_picture(app, client, pictures):
    app.state.config.agents = []
    await _outside(app, "owner-2", "victim")
    await _outside(app, "owner-1", "Victim")
    assert await _avatar(app, "owner-1", "Victim") == 404
    await _outside(app, "owner-1", "mine")
    assert await _avatar(app, "owner-1", "mine") == 200


async def _device(app):
    return await app.state.device_store.register(user_id="owner-1", platform="embedded")


@pytest.mark.asyncio
async def test_a_block_between_read_and_write_wins(app, client, monkeypatch):
    store = app.state.device_store
    device = await _device(app)
    real = store.get

    async def get_then_block(device_id):
        found = await real(device_id)
        monkeypatch.setattr(store, "get", real)
        await store.block(device_id)
        return found

    monkeypatch.setattr(store, "get", get_then_block)
    assert await store.change_scope(device["device_id"], "tasks:read", True) is None
    assert (await store.get(device["device_id"]))["scopes"] == ""


@pytest.mark.asyncio
async def test_a_blocked_device_takes_no_right(app, client):
    store = app.state.device_store
    device = await _device(app)
    await store.block(device["device_id"])
    assert await store.change_scope(device["device_id"], "tasks:read", True) is None
    assert (await store.get(device["device_id"]))["scopes"] == ""


@pytest.mark.asyncio
async def test_the_listed_short_form_of_a_long_name_opens_its_picture(app, client, tmp_path, monkeypatch):
    from PIL import Image

    from tinyagentos.routes.device_state import _CAP_NAME, _cap

    monkeypatch.setattr(avatars, "LOCK_AVATAR_DIR", str(tmp_path))
    long = "a-seat-with-a-very-long-handle-that-a-device-list-cuts-short"
    Image.new("RGB", (100, 100), (80, 80, 80)).save(tmp_path / f"{long}.jpg")
    app.state.config.agents = []
    await _outside(app, "owner-1", long)
    listed = _cap(long, _CAP_NAME)
    assert listed != long
    assert await _avatar(app, "owner-1", listed) == 200
    assert await _avatar(app, "owner-2", listed) == 404


def _picture(folder, name):
    from PIL import Image

    Image.new("RGB", (100, 100), (80, 80, 80)).save(folder / f"{name}.jpg")


@pytest.mark.asyncio
async def test_an_exact_name_comes_before_a_cut_one(app, client, tmp_path, monkeypatch):
    """The older agent's whole name is what the newer one is cut to."""
    from tinyagentos.routes.device_state import _CAP_NAME, _cap

    monkeypatch.setattr(avatars, "LOCK_AVATAR_DIR", str(tmp_path))
    stem = "p" * (_CAP_NAME - 1)
    older, newer = stem + "\u2026", stem + "-long"
    assert _cap(newer, _CAP_NAME) == older
    app.state.config.agents = []
    await _outside(app, "owner-1", older)
    await _outside(app, "owner-1", newer)
    _picture(tmp_path, stem)  # the file name drops the ellipsis
    assert await _avatar(app, "owner-1", older) == 200


@pytest.mark.asyncio
async def test_a_cut_name_that_two_agents_share_opens_neither(app, client, tmp_path, monkeypatch):
    from tinyagentos.routes.device_state import _CAP_NAME, _cap

    monkeypatch.setattr(avatars, "LOCK_AVATAR_DIR", str(tmp_path))
    stem = "q" * _CAP_NAME
    app.state.config.agents = []
    for name in (stem + "-one", stem + "-two"):
        await _outside(app, "owner-1", name)
        _picture(tmp_path, name)
    assert await _avatar(app, "owner-1", _cap(stem + "-one", _CAP_NAME)) == 404


@pytest.mark.asyncio
async def test_a_revoked_device_takes_no_right(app, client):
    store = app.state.device_store
    device = await _device(app)
    await store._db.execute(
        "UPDATE devices SET revoked = 1, scopes = '' WHERE device_id = ?",
        (device["device_id"],))
    await store._db.commit()
    assert await store.change_scope(device["device_id"], "tasks:read", True) is None
    assert (await store.get(device["device_id"]))["scopes"] == ""


async def _configured(app, *agents):
    """Config agents as ``(name, owner)``; the registry is up, as in the app."""
    if app.state.agent_registry._db is None:
        await app.state.agent_registry.init()
    app.state.config.agents = [
        {"name": name, "framework": "openclaw", "user_id": owner} for name, owner in agents]


@pytest.mark.asyncio
async def test_a_configured_name_does_not_open_another_owners_picture(app, client, pictures):
    await _configured(app, ("victim", "owner-1"))
    await _outside(app, "owner-2", "Victim")
    assert await _avatar(app, "owner-1", "victim") == 404


@pytest.mark.asyncio
async def test_a_configured_agent_keeps_its_own_picture(app, client, pictures):
    await _configured(app, ("mine", "owner-1"))
    await _outside(app, "owner-1", "mine")  # its own registry row
    assert await _avatar(app, "owner-1", "mine") == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("unowned", [None, ""])
async def test_a_shared_agent_keeps_its_picture_whoever_registered_it(app, client, pictures, unowned):
    """An agent nobody owns shows on an administrator's device, as in the state list; nobody else's."""
    await _configured(app, ("victim", unowned))
    await _outside(app, "owner-2", "victim")
    admin = app.state.auth.find_user("admin")["id"]
    assert await _avatar(app, admin, "victim") == 200
    assert await _avatar(app, "owner-1", "victim") == 404


@pytest.mark.asyncio
async def test_a_shared_name_does_not_open_another_owners_configured_picture(app, client, pictures):
    await _configured(app, ("victim", None), ("Victim", "owner-2"))
    assert await _avatar(app, "owner-1", "victim") == 404
