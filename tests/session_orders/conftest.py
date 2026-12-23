"""Real sign-in, real device tokens, real signatures, and at the end the real
service of a place. Only the source of places and tuiui are stand-ins."""
from __future__ import annotations

import time

import pytest_asyncio
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.coding_start import orders as place_orders
from tinyagentos.hub import identity
from tinyagentos.routes.session_orders import desk
from tinyagentos.session_orders import desk as desk_mod, lines as lines_mod, places as places_mod, store as store_mod

TLS = "https://testserver:6974"
ORDERS = "/api/device/v1/session-orders"
PIN = "4071"
FOLDER = {"root": "home", "path": "code/app"}
START = {"kind": "start", "tool": "claude-code", "mode": "ask", "trust": False, "trusts": "", **FOLDER}


class Clock:
    def __init__(self):
        self.off = 0.0

    def wall(self):
        return time.time() + self.off

    def mono(self):
        return time.monotonic() + self.off


class World:
    def __init__(self, app, admin):
        self.app, self.admin, self.state = app, admin, app.state
        self.uid = app.state.auth.find_user("admin")["id"]
        self.places = {self.uid: [{"id": "p1", "name": "workbench"}, {"id": "p2", "name": "attic"}]}
        self.keys = iter(range(1, 10_000))

    async def for_owner(self, user_id):
        return self.places.get(user_id, [])

    def person(self, name):
        auth = self.state.auth
        auth.complete_invite(name, auth.add_user_invite(name, "admin"), name.title(), "", "testpass123")
        uid = auth.find_user(name)["id"]
        return uid, AsyncClient(transport=ASGITransport(app=self.app), base_url="http://testserver:6969",
                                cookies={"taos_session": auth.create_session(user_id=uid, long_lived=True)}, event_hooks=csrf_event_hooks())

    async def device(self, places=("p1",), owner=None, uid=None, name="Slate"):
        d = await self.state.device_store.register(user_id=uid or self.uid, platform="embedded", display_name=name)
        if places:
            r = await (owner or self.admin).put(f"/api/devices/{d['device_id']}/session-places", json={"places": list(places)})
            assert r.status_code == 200, r.text
        return d

    async def call(self, device, method, path, base=TLS, **kw):
        async with AsyncClient(transport=ASGITransport(app=self.app), base_url=base) as c:
            return await c.request(method, path, headers={"Authorization": f"Bearer {device['scoped_token']}"}, **kw)

    async def order(self, device, place="p1", key=True, **body):
        if body.get("kind") == "start" and key is True:
            key = f"{next(self.keys):032x}"
        return await self.call(device, "POST", ORDERS, json={"place": place, **({"request_key": key} if isinstance(key, str) else {}), **body})

    async def start(self, device, **over):
        return await self.order(device, **{**START, **over})

    def verify(self, raw, sig):
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(identity.public_identity()["signing_pubkey"])).verify(bytes.fromhex(sig), raw)
        except Exception:
            return False
        return True

    async def fetch(self, place="p1", owner=None, running=()):
        """What the place would see, read by the place's own code."""
        got = await desk(self.state).next_order(place, owner or self.uid, list(running))
        if got is None:
            return None
        order = place_orders.read_order(got["order"], got["signature"], verify=self.verify, place=place, owner=owner or self.uid, now=self.clock.wall())
        order["text"] = got["order"]
        return order

    async def say(self, order, place="p1", owner=None, **got):
        return await desk(self.state).answered(place, owner or self.uid, order["id"], got)

    async def set_up(self, place="p1", uid=None):
        """The place has fetched its credential."""
        async def yes(_devices):
            return True
        cred = lines_mod.new_credential()
        assert await self.state.session_order_store.issue_place(
            place, uid or self.uid, worker="box", key_fp="f", credential=cred, file_sha="s", pin="p", allowed=yes) == "issued"
        return cred

    async def told(self, uid=None):
        return [(n["title"], n["level"], n["message"]) for n in await self.state.notifications.list(limit=50, user_id=uid or self.uid)]


@pytest_asyncio.fixture
async def world(app, client, monkeypatch, tmp_path):
    clock = Clock()
    monkeypatch.setattr(store_mod, "_clock", clock.wall)
    monkeypatch.setattr(lines_mod, "_clock", clock.wall)
    monkeypatch.setattr(places_mod, "_now", clock.mono)

    async def recorded(_state, line):  # the records themselves: test_places.py
        return {"owner_id": line["user_id"], "created_by": "user", "collector_off": False}
    monkeypatch.setattr(places_mod, "_as_recorded", recorded)
    monkeypatch.setattr(desk_mod, "_now", clock.mono)
    monkeypatch.setattr(desk_mod, "_wall", clock.wall)
    monkeypatch.setattr(identity, "_data_dir", lambda: tmp_path / "id")
    stores = (app.state.order_pin_store, app.state.coding_live_store)
    for s in stores:
        await s.init()
    app.state.device_tls_running = lambda: True
    w = World(app, client)
    w.clock = clock
    app.state.session_places = w
    await app.state.order_pin_store.set_pin(w.uid, PIN)
    yield w
    for s in stores:
        await s.close()
