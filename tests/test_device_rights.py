"""The owner's view and switches for a device's rights."""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks

PLAIN = "http://testserver:6969"
TLS = "https://testserver:6974"
DEFAULT = "agents:read decisions:answer"


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


class Rig:
    def __init__(self, app, admin):
        self.app, self.admin = app, admin
        self.admin_id = app.state.auth.find_user("admin")["id"]

    def client(self, base=PLAIN, **kw):
        return AsyncClient(transport=ASGITransport(app=self.app), base_url=base, **kw)

    def person(self, name):
        auth = self.app.state.auth
        code = auth.add_user_invite(name, "admin")
        auth.complete_invite(name, code, name.title(), "", "testpass123")
        uid = auth.find_user(name)["id"]
        token = auth.create_session(user_id=uid, long_lived=True)
        return uid, self.client(cookies={"taos_session": token}, event_hooks=csrf_event_hooks())

    async def device(self, platform="embedded", user_id=None):
        return await self.app.state.device_store.register(
            user_id=user_id or self.admin_id, platform=platform)

    async def asked(self, platform="embedded"):
        """A new device asks to pair; its request id and the owner's card."""
        r = await self.admin.post("/api/devices/pair-requests", json={"platform": platform, "poll_secret_sha256": "a" * 64})
        assert r.status_code == 200, r.text
        pid = r.json()["pair_request_id"]
        # Where a small device must scan before it can be approved (the QR
        # pairing), record that it has.
        db = self.app.state.device_pair_requests._db
        cursor = await db.execute("PRAGMA table_info(device_pair_requests)")
        if "scanned_ts" in {column[1] for column in await cursor.fetchall()}:
            await db.execute(
                "UPDATE device_pair_requests SET scanned_ts = 1 WHERE id = ?", (pid,))
            await db.commit()
        items = (await self.admin.get("/api/decisions")).json()["items"]
        card = next(d for d in items if (d.get("metadata") or {}).get("pair_request_id") == pid)
        return pid, card

    async def scopes(self, pid):
        record = await self.app.state.device_pair_requests.get(pid)
        device = await self.app.state.device_store.get(record["device_id"])
        return device["scopes"]


@pytest_asyncio.fixture
async def rig(app, client):
    await app.state.coding_live_store.init()
    yield Rig(app, client)
    await app.state.coding_live_store.close()


def _url(device):
    return f"/api/devices/{device['device_id']}/rights"


def _on(body):
    return {r["right"]: r["on"] for r in body["rights"]}


@pytest.mark.asyncio
async def test_the_owner_sees_and_switches_every_right(rig):
    device = await rig.device()
    r = await rig.admin.get(_url(device))
    assert r.status_code == 200, r.text
    assert r.json()["platform"] == "embedded" and "last_seen" in r.json()
    assert _on(r.json()) == {"agents:read": True, "decisions:answer": True,
                             "sessions:read": False, "sessions:content": False, "sessions:steps": False,
                             "tasks:read": False, "activity:read": False}
    for right in _on(r.json()):
        for enabled in (True, False):
            r = await rig.admin.put(_url(device), json={"right": right, "enabled": enabled})
            assert r.status_code == 200 and _on(r.json())[right] is enabled, r.text
    r = await rig.admin.put(_url(device), json={"right": "chat:send", "enabled": True})
    assert r.status_code == 422, r.text


@pytest.mark.asyncio
async def test_nobody_but_the_signed_in_owner(rig):
    device = await rig.device()
    sibling = await rig.device("ios")
    body = {"right": "tasks:read", "enabled": True}
    bob_id, bob = rig.person("bob")
    async with bob:
        assert (await bob.get(_url(device))).status_code == 404
        assert (await bob.put(_url(device), json=body)).status_code == 404
        bobs = await rig.device(user_id=bob_id)
    assert (await rig.admin.put(_url(bobs), json=body)).status_code == 404  # no admin bypass
    auth = rig.app.state.auth
    for token in (auth.get_local_token(), auth.mint_agent_local_token("helper"),
                  device["scoped_token"], sibling["scoped_token"]):
        for base in (PLAIN, TLS):
            async with rig.client(base) as c:
                for r in (await c.get(_url(device), headers=_bearer(token)),
                          await c.put(_url(device), json=body, headers=_bearer(token))):
                    assert r.status_code in (401, 403), r.text
    token = auth.create_session(user_id=rig.admin_id, long_lived=True)
    async with rig.client(cookies={"taos_session": token}) as forged:
        assert (await forged.put(_url(device), json=body)).status_code == 403  # no CSRF token
    stored = await rig.app.state.device_store.get(device["device_id"])
    assert stored["scopes"] == DEFAULT


@pytest.mark.asyncio
async def test_a_change_applies_to_the_open_stream_at_once(rig, monkeypatch):
    from tinyagentos.routes import device_state

    monkeypatch.setattr(device_state, "_POLL_INTERVAL_S", 0.05)
    monkeypatch.setattr(device_state, "_SLEEP_STEP_S", 0.01)
    device_state._owner_buffers.clear()
    device = await rig.device()

    async def listen():
        async with rig.client(TLS) as c:
            return await c.get("/api/device/v1/events", headers=_bearer(device["scoped_token"]))

    stream = asyncio.ensure_future(listen())
    await asyncio.sleep(0.5)
    assert not stream.done()
    r = await rig.admin.put(_url(device), json={"right": "agents:read", "enabled": False})
    assert r.status_code == 200, r.text
    await asyncio.wait_for(stream, timeout=10)  # the stream closes by itself
    async with rig.client(TLS) as c:
        r = await c.get("/api/device/v1/state", headers=_bearer(device["scoped_token"]))
    assert r.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("routes", ["rights", "older"])
async def test_two_changes_at_once_undo_neither(rig, monkeypatch, routes):
    device = await rig.device("ios")
    store = rig.app.state.device_store
    await rig.admin.put(_url(device), json={"right": "sessions:read", "enabled": True})
    real, arrived, together = store.get, [], asyncio.Event()

    async def both_read_first(device_id):
        row = await real(device_id)
        if len(arrived) < 2:
            arrived.append(1)
            if len(arrived) == 2:
                together.set()
            await asyncio.wait_for(together.wait(), 5)
        return row

    monkeypatch.setattr(store, "get", both_read_first)
    base = f"/api/devices/{device['device_id']}"
    if routes == "rights":
        calls = (rig.admin.put(_url(device), json={"right": "sessions:read", "enabled": False}),
                 rig.admin.put(_url(device), json={"right": "tasks:read", "enabled": True}))
    else:
        calls = (rig.admin.put(f"{base}/sessions-read", json={"enabled": False}),
                 rig.admin.put(f"{base}/tasks-read", json={"enabled": True}))
    assert [r.status_code for r in await asyncio.gather(*calls)] == [200, 200]
    held = set((await real(device["device_id"]))["scopes"].split())
    assert "sessions:read" not in held and "tasks:read" in held


@pytest.mark.asyncio
async def test_switching_everything_off_leaves_nothing(rig):
    device = await rig.device("ios")
    store = rig.app.state.device_store
    await store._db.execute("UPDATE devices SET scopes = NULL WHERE device_id = ?",
                            (device["device_id"],))
    await store._db.commit()
    for right in (await store.get(device["device_id"]) and
                  ("agents:read", "decisions:answer", "chat:send", "files:upload",
                   "library:ingest", "push:register")):
        await store.change_scope(device["device_id"], right, False)
    assert (await store.get(device["device_id"]))["scopes"] == ""


@pytest.mark.asyncio
async def test_approve_alone_grants_the_default_and_no_more(rig):
    pid, card = await rig.asked()
    r = await rig.admin.post(f"/api/decisions/{card['id']}/answer", json={"value": "approve"})
    assert r.status_code == 200, r.text
    assert await rig.scopes(pid) == DEFAULT


@pytest.mark.asyncio
async def test_rights_switched_on_at_approval_are_granted(rig):
    pid, card = await rig.asked()
    r = await rig.admin.post(f"/api/decisions/{card['id']}/answer", json={
        "value": "approve",
        "device_rights": ["sessions:read", "tasks:read", "chat:send", "files:upload", 7]})
    assert r.status_code == 200, r.text
    assert set((await rig.scopes(pid)).split()) == {
        "agents:read", "decisions:answer", "sessions:read", "tasks:read"}


@pytest.mark.asyncio
@pytest.mark.parametrize("who", ["device", "host token", "agent token"])
async def test_an_answer_from_anything_but_the_person_adds_nothing(rig, who):
    auth = rig.app.state.auth
    token = {
        "device": (await rig.device("ios"))["scoped_token"],
        "host token": auth.get_local_token(),
        "agent token": auth.mint_agent_local_token("helper"),
    }[who]
    pid, card = await rig.asked()
    async with rig.client() as c:
        r = await c.post(f"/api/decisions/{card['id']}/answer", headers=_bearer(token),
                         json={"value": "approve", "device_rights": ["tasks:read"]})
    if r.status_code == 200:
        assert await rig.scopes(pid) == DEFAULT
    else:
        assert r.status_code in (401, 403, 404, 409), r.text


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["rights", "sessions-read", "tasks-read"])
async def test_a_device_deleted_during_the_change_is_not_found(rig, monkeypatch, path):
    device = await rig.device("ios")

    async def gone(*args):
        return None

    monkeypatch.setattr(rig.app.state.device_store, "change_scope", gone)
    body = {"right": "tasks:read", "enabled": True} if path == "rights" else {"enabled": True}
    r = await rig.admin.put(f"/api/devices/{device['device_id']}/{path}", json=body)
    assert r.status_code == 404, r.text
