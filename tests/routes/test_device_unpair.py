"""Unpairing removes the association: nothing of the device is left, every open
page hears of it, and the same device pairs again as a new one."""
from __future__ import annotations

import asyncio
import sqlite3

import pytest
import pytest_asyncio

from helpers.pair_qr import (
    _BASE,
    _at,
    _card,
    _decide,
    _owner,
    _proof,
    _record_events,
    _scan,
    _secret_of,
    _view,
    _ask,
)

_SELF = "/api/device/v1/self"
_EVENTS = "/api/device/v1/events"
_ADDRESS = "192.168.7.20"
_DEFAULTS = {"agents:read", "decisions:answer"}


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def device(client, app):
    async with _at(app, address=_ADDRESS) as c:
        yield c


async def _pair(app, client, device, n=0, rights=()):
    """The whole real flow: ask, scan, approve in the dialog, collect the key."""
    pid = await _ask(device, n)
    view = await _view(client, pid)
    assert (await _scan(device, pid, _secret_of(view), n)).status_code == 200
    r = await client.post(f"{_BASE}/{pid}/decision",
                          json={"approve": True, "device_rights": list(rights)})
    assert r.status_code == 200, r.text
    got = (await device.get(f"{_BASE}/{pid}", headers=_proof(n))).json()
    return pid, got["device"]["device_id"], got["scoped_token"]


async def _rows(store, sql, *params):
    cur = await store._db.execute(sql, params)
    return await cur.fetchall()


async def _left_behind(app, device_id):
    pairs = app.state.device_pair_requests
    return (
        len(await _rows(app.state.device_store,
                        "SELECT 1 FROM devices WHERE device_id = ?", device_id)),
        len(await _rows(pairs, "SELECT 1 FROM device_pair_requests WHERE device_id = ?",
                        device_id)),
    )


async def _listed(client):
    return [d["device_id"] for d in (await client.get("/api/devices")).json()["items"]]


async def _unpair(how, client, device, device_id, token):
    if how == "on the device":
        r = await device.delete(_SELF, headers=_bearer(token))
        assert r.status_code == 204, r.text
    else:
        r = await client.delete(f"/api/devices/{device_id}")
        assert r.status_code == 200, r.text


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["on the device", "in taOS"])
async def test_pair_unpair_pair_leaves_nothing_of_the_first(client, app, device, how):
    cast = app.state.cast_tokens
    seen = _record_events(app)
    pid, first, token = await _pair(app, client, device, rights=["tasks:read"])
    cast_key, _ = cast.mint(user_id=_owner(app), view_kind="app", view_id="v", device_id=first)
    await _unpair(how, client, device, first, token)

    assert await _left_behind(app, first) == (0, 0)
    assert app.state.device_pair_requests.code_of(pid) == ""
    assert cast.resolve(cast_key) is None
    assert await _listed(client) == []
    assert (await device.get(f"{_BASE}/{pid}", headers=_proof())).status_code == 404
    assert (await device.delete(_SELF, headers=_bearer(token))).status_code == 401

    _, second, new_token = await _pair(app, client, device)
    assert second != first and new_token != token
    assert await _listed(client) == [second]
    held = (await app.state.device_store.get(second))["scopes"]
    assert set(held.split()) == _DEFAULTS  # nothing inherited
    assert [(k, p) for _, k, p in seen if k.startswith("device.")] == [
        ("device.added", {"device_id": first}),
        ("device.removed", {"device_id": first}),
        ("device.added", {"device_id": second}),
    ]
    assert {c for c, k, _ in seen if k.startswith("device.")} == {f"user:{_owner(app)}"}
    # the answered card is history: it is still there to read
    assert (await _card_by_pid(client, pid))["status"] == "answered"


async def _card_by_pid(client, pid):
    for status in ("answered", "pending"):
        items = (await client.get(f"/api/decisions?status={status}")).json()["items"]
        for d in items:
            if (d.get("metadata") or {}).get("pair_request_id") == pid:
                return d
    return await _card(client, pid)


@pytest.mark.asyncio
async def test_ten_rounds_from_one_address(client, app, device):
    for round_ in range(10):
        _, device_id, token = await _pair(app, client, device, n=round_)
        how = "on the device" if round_ % 2 else "in taOS"
        await _unpair(how, client, device, device_id, token)
    assert await _listed(client) == []


@pytest.mark.asyncio
async def test_a_refused_start_still_counts(client, app, device):
    _, device_id, token = await _pair(app, client, device)
    await _unpair("on the device", client, device, device_id, token)
    # the approved start was forgotten; three refused ones use up the allowance
    for n in range(3):
        pid = await _ask(device, n + 1)
        assert (await _decide(client, pid, False)).status_code == 200
    r = await device.post(_BASE, json={
        "platform": "embedded", "poll_secret_sha256": "a" * 64})
    assert r.status_code == 429, r.text


@pytest.mark.asyncio
async def test_every_open_page_hears_of_it(client, app, device):
    from tinyagentos.events.bus import EventBus

    if getattr(app.state, "event_bus", None) is None:
        app.state.event_bus = EventBus()
    bus, channel = app.state.event_bus, f"user:{_owner(app)}"
    pages = [await bus.subscribe(channel), await bus.subscribe(channel)]
    _, device_id, token = await _pair(app, client, device)
    await _unpair("in taOS", client, device, device_id, token)
    for page in pages:
        kinds = []
        while not page.empty():
            kinds.append(page.get_nowait().kind)
        assert [k for k in kinds if k.startswith("device.")] == ["device.added", "device.removed"]


@pytest.mark.asyncio
async def test_an_open_event_stream_ends_at_once(client, app, device, monkeypatch):
    from tinyagentos.routes import device_state

    monkeypatch.setattr(device_state, "_SLEEP_STEP_S", 0.05)
    _, device_id, token = await _pair(app, client, device)
    stream = asyncio.ensure_future(device.get(_EVENTS, headers=_bearer(token)))
    await asyncio.sleep(1.0)
    assert not stream.done()
    await _unpair("in taOS", client, device, device_id, token)
    assert (await asyncio.wait_for(stream, timeout=10)).status_code == 200


@pytest.mark.asyncio
async def test_a_request_already_running_creates_nothing(client, app, device, monkeypatch):
    store = app.state.device_store
    phone = await store.register(user_id=_owner(app), platform="ios", push_token="old")
    real = store.update_push_token

    async def removed_meanwhile(device_id, push_token):
        await store.revoke(device_id)
        return await real(device_id, push_token)

    monkeypatch.setattr(store, "update_push_token", removed_meanwhile)
    r = await device.patch(f"/api/devices/{phone['device_id']}/push-token",
                           json={"push_token": "new"}, headers=_bearer(phone["scoped_token"]))
    assert r.status_code == 401, r.text
    await store.touch(phone["device_id"])
    assert await _left_behind(app, phone["device_id"]) == (0, 0)


@pytest.mark.asyncio
async def test_a_blocked_device_keeps_only_what_the_block_needs(client, app, device):
    seen = _record_events(app)
    store = app.state.device_store
    phone = await store.register(user_id=_owner(app), platform="ios", push_token="apns",
                                 display_name="Phone")
    did = phone["device_id"]
    assert (await client.post(f"/api/devices/{did}/block")).status_code == 200
    row = await store.get(did)
    assert (row["push_token"], row["display_name"], row["scopes"]) == ("apns", "Phone", "")
    assert row["scoped_token"] != phone["scoped_token"]
    assert await store.find_blocked_by_push_token(_owner(app), "apns") is not None
    assert (await client.post(f"/api/devices/{did}/unblock")).status_code == 200
    assert await store.get(did) is None
    assert [k for _, k, _ in seen if k.startswith("device.")] == [
        "device.changed", "device.removed"]


@pytest.mark.asyncio
async def test_switching_a_right_tells_the_open_pages(client, app, device):
    seen = _record_events(app)
    phone = await app.state.device_store.register(user_id=_owner(app), platform="ios")
    base = f"/api/devices/{phone['device_id']}"
    for path, body in (("rights", {"right": "tasks:read", "enabled": True}),
                       ("sessions-read", {"enabled": True}), ("tasks-read", {"enabled": False})):
        assert (await client.put(f"{base}/{path}", json=body)).status_code == 200
    assert [k for _, k, _ in seen] == ["device.changed"] * 3


_OLD_DEVICES = """CREATE TABLE devices (
    device_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, platform TEXT NOT NULL,
    push_token TEXT NOT NULL DEFAULT '', scoped_token TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL DEFAULT '', registered_at INTEGER NOT NULL DEFAULT 0,
    last_seen INTEGER NOT NULL DEFAULT 0, revoked INTEGER NOT NULL DEFAULT 0{blocked})"""


@pytest.mark.asyncio
@pytest.mark.parametrize("has_blocked", [False, True])
async def test_an_old_database_is_cleaned_at_start(app, tmp_data_dir, monkeypatch, has_blocked):
    """A database of an earlier release, opened by the real start-up."""
    from tinyagentos import memory_store_guard
    from tinyagentos.device_pair_requests_store import DevicePairRequestsStore

    async def current(data_dir):
        return memory_store_guard.StoreStatus(
            state="current", exit_code=0, can_serve=True, message="", next_step="")

    monkeypatch.setattr(memory_store_guard, "check_at_startup", current)

    db = sqlite3.connect(tmp_data_dir / "devices.db")
    db.execute(_OLD_DEVICES.format(
        blocked=", blocked INTEGER NOT NULL DEFAULT 0" if has_blocked else ""))
    names = ["live", "gone"] + (["blocked"] if has_blocked else [])
    for name in names:
        db.execute("INSERT INTO devices (device_id, user_id, platform, push_token, scoped_token,"
                   " revoked) VALUES (?, 'u', 'ios', ?, ?, ?)",
                   (name, name, f"taosdev_{name}", int(name != "live")))
    if has_blocked:
        db.execute("UPDATE devices SET blocked = 1 WHERE device_id = 'blocked'")
    db.commit()
    db.close()
    pairs = DevicePairRequestsStore(tmp_data_dir / "device_pair_requests.db")
    await pairs.init()
    for name in names:
        record = await pairs.create(platform="ios", display_name=name)
        assert await pairs.set_decision(
            record["id"], "accepted", device_id=name, decided_by="u")
    await pairs.close()

    async with app.router.lifespan_context(app):
        store = app.state.device_store
        rows = await _rows(store, "SELECT device_id, scoped_token, push_token FROM devices")
        left = {r[0]: (r[1], r[2]) for r in rows}
        assert set(left) == set(names) - {"gone"}
        assert left["live"] == ("taosdev_live", "live")
        if has_blocked:
            assert left["blocked"] == ("removed:blocked", "blocked")
        kept = await _rows(app.state.device_pair_requests,
                           "SELECT device_id FROM device_pair_requests")
        assert [r[0] for r in kept] == ["live"]


@pytest.mark.asyncio
async def test_history_keeps_its_words_after_the_device_is_gone(client, app, device):
    """Guard: an answer holds its own text, nothing is looked up from the device."""
    _, device_id, token = await _pair(app, client, device)
    card = await app.state.decision_store.create(
        from_agent="@a", question="Water the plants?", type="approve_deny",
        options=[], user_id=_owner(app))
    r = await device.post(f"/api/decisions/{card['id']}/answer",
                          json={"value": "approve", "answered_by": "Slate"},
                          headers=_bearer(token))
    assert r.status_code == 200, r.text
    before = (await client.get(f"/api/decisions/{card['id']}")).json()
    await _unpair("in taOS", client, device, device_id, token)
    after = (await client.get(f"/api/decisions/{card['id']}")).json()
    assert after == before and after["answer"]["answered_by"] == "Slate"


@pytest.mark.asyncio
async def test_a_phone_blocked_after_its_address_was_cleared_stays_blocked(client, app):
    """The push service reports the address as gone (410), then the owner blocks
    the phone: the same address is refused like that of any blocked phone."""
    store = app.state.device_store
    phone = await store.register(
        user_id=_owner(app), platform="ios", push_token="apns", display_name="Phone")
    assert await store.clear_push_token(phone["device_id"], "apns") is True
    assert (await client.post(f"/api/devices/{phone['device_id']}/block")).status_code == 200
    r = await client.post("/api/devices/register", json={"platform": "ios", "push_token": "apns"})
    assert r.status_code == 403, r.text
    assert r.json()["error"] == "device is blocked; unblock it before re-pairing"
