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
    assert await _avatar(app, "owner-2", "victim") == 200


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
