"""A device removes its own pairing: DELETE /api/device/v1/self."""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

_SELF = "/api/device/v1/self"
_TLS = "https://testserver:6974"


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _owner(app):
    return app.state.auth.find_user("admin")["id"]


@pytest_asyncio.fixture
async def tls(client, app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url=_TLS) as c:
        yield c


async def _make(app, platform="embedded", **kw):
    return await app.state.device_store.register(user_id=_owner(app), platform=platform, **kw)


async def _listed(client):
    return {d["device_id"] for d in (await client.get("/api/devices")).json()["items"]}


@pytest.mark.asyncio
async def test_a_device_removes_itself_only(client, app, tls):
    mine, other = await _make(app), await _make(app)
    r = await tls.delete(_SELF, headers=_bearer(mine["scoped_token"]))
    assert (r.status_code, r.content) == (204, b""), r.text
    assert await _listed(client) == {other["device_id"]}
    assert await app.state.device_store.get_by_token(mine["scoped_token"]) is None
    assert await app.state.device_store.get_by_token(other["scoped_token"]) is not None
    again = await tls.delete(_SELF, headers=_bearer(mine["scoped_token"]))
    assert again.status_code == 401 and again.json()["detail"], again.text


@pytest.mark.asyncio
async def test_no_id_is_taken_from_the_request(client, app, tls):
    mine, other = await _make(app), await _make(app)
    r = await tls.request(
        "DELETE", f"{_SELF}?device_id={other['device_id']}",
        json={"device_id": other["device_id"]}, headers=_bearer(mine["scoped_token"]))
    assert r.status_code == 204, r.text
    assert await _listed(client) == {other["device_id"]}


@pytest.mark.asyncio
async def test_a_device_with_no_scopes_left(client, app, tls):
    mine = await _make(app)
    await app.state.device_store._db.execute(
        "UPDATE devices SET scopes = '' WHERE device_id = ?", (mine["device_id"],))
    await app.state.device_store._db.commit()
    r = await tls.delete(_SELF, headers=_bearer(mine["scoped_token"]))
    assert r.status_code == 204, r.text
    assert await _listed(client) == set()


@pytest.mark.asyncio
async def test_nobody_else_can_use_it(client, app, tls):
    mine = await _make(app)
    r = await client.delete(_SELF)  # the signed-in owner
    assert r.status_code == 401, r.text
    for headers in ({}, _bearer(app.state.auth.get_local_token()),
                    _bearer("taosdev_" + "a" * 40), _bearer("not-a-device-token")):
        r = await tls.delete(_SELF, headers=headers)
        assert r.status_code == 401, (headers, r.text)
    assert await _listed(client) == {mine["device_id"]}


@pytest.mark.asyncio
async def test_an_embedded_key_stays_on_the_tls_listener(client, app):
    mine = await _make(app)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.delete(_SELF, headers=_bearer(mine["scoped_token"]))
    assert r.status_code == 403 and r.json()["detail"] == {"error": "device_tls_required"}
    assert await _listed(client) == {mine["device_id"]}


@pytest.mark.asyncio
async def test_an_open_stream_ends(client, app, tls, monkeypatch):
    from starlette.requests import Request

    from tinyagentos.routes import device_state

    mine = await _make(app)
    monkeypatch.setattr(device_state, "_POLL_INTERVAL_S", 0.05)

    async def receive():
        await asyncio.sleep(3600)

    request = Request({
        "type": "http", "method": "GET", "path": "/api/device/v1/events", "app": app,
        "query_string": b"", "state": {},
        "headers": [(b"authorization", f"Bearer {mine['scoped_token']}".encode())],
    }, receive)
    stream = device_state._events_stream(request, mine)

    async def read_to_the_end():
        async for _ in stream:
            pass

    reader = asyncio.create_task(read_to_the_end())
    await asyncio.sleep(0.5)
    assert not reader.done(), "the stream must be open before the key is removed"
    assert (await tls.delete(_SELF, headers=_bearer(mine["scoped_token"]))).status_code == 204
    await asyncio.wait_for(reader, timeout=15)
