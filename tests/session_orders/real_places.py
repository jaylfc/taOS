"""Real records, real worker keys and the real routes for places."""
from __future__ import annotations

import json
import uuid

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from .conftest import PIN, TLS
from tinyagentos.routes import session_places as routes
from tinyagentos.session_orders import places as places_mod
from tinyagentos.worker.pairing import sign_request_headers

_AS_RECORDED = places_mod._as_recorded  # the stand-in of conftest is undone here
NEXT, ANSWER = "/api/session-place/v1/next", "/api/session-place/v1/answer"
LIST, CRED = "/api/cluster/coding-collector/containers", "/api/cluster/session-place/credential"
UUID = "11111111-2222-3333-4444-555555555555"
GONE = (401, {"error": "place_dropped"})


class Real:
    """One worker "box" whose recorded containers are places."""

    def __init__(self, world):
        self.w, self.state, self.store = world, world.state, world.state.session_order_store
        self.keys = {}

    async def pair(self, name="box"):
        pairing = self.state.cluster_pairing
        await pairing.manual_authorize("http://box:1", f"code-{name}-{len(self.keys)}", self.w.uid)
        self.keys[name], _ = await pairing.manual_claim(name, f"code-{name}-{len(self.keys)}")

    async def container(self, name="leads", by=None):
        r = await (by or self.w.admin).post("/api/cluster/workers/box/containers", json={"name": name, "project": "default"})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    async def signed(self, path, base=TLS, name="box", **body):
        raw = json.dumps({"nonce": uuid.uuid4().hex, **body}).encode()
        async with AsyncClient(transport=ASGITransport(app=self.w.app), base_url=base) as c:
            return await c.post(path, content=raw, headers={
                **sign_request_headers(self.keys[name], name, "POST", path, raw), "Content-Type": "application/json"})

    async def fetch_file(self, rid, have="", instance=UUID, **kw):
        return await self.signed(CRED, id=rid, instance_uuid=instance, file_sha256=have, **kw)

    async def supply(self, rid, have=""):
        r = await self.fetch_file(rid, have)
        assert r.status_code == 200, r.text
        return r.json()["content"].splitlines()[0]

    async def files(self):
        return [f["id"] for f in json.loads((await self.signed(LIST)).json()["body"])["files"]]

    async def post(self, cred, path, body, base=TLS):
        async with AsyncClient(transport=ASGITransport(app=self.w.app, raise_app_exceptions=False), base_url=base) as c:
            return await c.post(path, json=body, headers={"Authorization": f"Bearer {cred}"})

    async def poll(self, cred, *running):
        """The order, None, or what it was refused with."""
        r = await self.post(cred, NEXT, {"running": list(running)})
        if r.status_code == 200:
            return json.loads(r.json()["order"])
        return None if r.status_code == 204 else (r.status_code, r.json())

    async def say(self, cred, order, **got):
        return (await self.post(cred, ANSWER, {"id": order["id"], "answer": got})).status_code

    async def ready(self, rid, **who):
        """A device that is ticked for the place, and a place that polls."""
        d = await self.w.device(places=(rid,), **who)
        cred = await self.supply(rid)
        assert await self.poll(cred) is None
        return d, cred

    async def run(self, d, cred, rid, **over):
        r = await self.w.start(d, place=rid, **over)
        assert r.status_code == 202, r.text
        o = await self.poll(cred)
        assert (o["kind"], o["id"]) == ("start", r.json()["id"])
        assert await self.say(cred, o, result="started", run=o["id"], pid=7) == 200
        return o["id"]

    async def risky(self, d, cred, rid):
        return await self.run(d, cred, rid, mode="no-checks", pin=PIN)


@pytest_asyncio.fixture(name="real")
async def _real(world, monkeypatch):
    monkeypatch.setattr(places_mod, "_as_recorded", _AS_RECORDED)
    monkeypatch.setattr(routes, "WAIT_S", 0.0)
    await world.state.app_containers.init()
    if world.state.cluster_pairing._db is None:
        await world.state.cluster_pairing.init()
    world.state.session_places = places_mod.Places(world.state)
    r = Real(world)
    await r.pair()
    yield r
    await world.state.app_containers.close()
