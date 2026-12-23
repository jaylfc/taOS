"""The credential of a place, who gets one, and a poll that waits."""
from __future__ import annotations

import asyncio
import hashlib
import json
import time

import pytest
from httpx import ASGITransport, AsyncClient

from .conftest import FOLDER, TLS
from .real_places import ANSWER, CRED, GONE, LIST, NEXT, UUID, _real  # noqa: F401 (the fixture "real")
from tinyagentos.coding_start import orders as place_orders
from tinyagentos.device_scopes import SESSIONS_START
from tinyagentos.routes import session_places as routes
from tinyagentos.session_orders import places as places_mod

pytestmark = pytest.mark.asyncio


# -- the credential ------------------------------------------------------------


async def test_a_ticked_container_gets_one_and_a_start_goes_all_the_way(real):
    w, rid = real.w, await real.container()
    d = await w.device(places=())
    assert (await real.fetch_file(rid)).status_code == 404 and await real.files() == []
    await w.admin.put(f"/api/devices/{d['device_id']}/session-places", json={"places": [rid]})
    assert await real.files() == [rid]
    got = (await real.fetch_file(rid, helper_version="3")).json()
    lines = got["content"].splitlines()
    assert lines[0].startswith("taosplc_") and lines[3:] == [rid, w.uid]
    order = json.loads(got["order"])
    assert order["purpose"] == "session-start" and order["content_sha256"] == hashlib.sha256(got["content"].encode()).hexdigest()
    assert w.verify(b"taos-collector-order-v1\n" + got["order"].encode(), got["signature"])
    assert lines[0] not in str(await real.store._read("SELECT * FROM session_place_keys"))
    assert await real.poll(lines[0]) is None
    r = await w.start(d, place=rid)
    raw = (await real.post(lines[0], NEXT, {"running": [], "version": "1"})).json()
    o = place_orders.read_order(raw["order"], raw["signature"], verify=w.verify, place=rid, owner=w.uid, now=time.time())
    assert o["id"] == r.json()["id"]
    assert await real.say(lines[0], o, result="started", pid=7) == 200
    assert await real.say(lines[0], o, result="started", pid=7) == 404
    assert (await real.store.get(o["id"]))["state"] == "started"


async def test_the_routes_answer_for_themselves(real):
    """Not the gate in front: its 401 must never look like a refusal."""
    async with AsyncClient(transport=ASGITransport(app=real.w.app), base_url=TLS) as c:
        for path in (NEXT, ANSWER):
            r = await c.post(path, json={})
            assert (r.status_code, r.json()) == (401, {"error": "invalid_place_credential"})
            assert (await c.get(path)).json() != r.json()
        r = await c.post(CRED, json={})
        assert "Authentication required" not in r.text and r.status_code in (400, 401, 403)
    r = await real.post("taosplc_x", NEXT, {"running": []}, base="http://testserver:6969")
    assert r.status_code == 403


async def test_kinds_of_credentials_are_not_mixed(real):
    rid = await real.container()
    _d, cred = await real.ready(rid)
    r = await real.signed("/api/cluster/coding-collector/credential", id=rid, instance_uuid=UUID, file_sha256="")
    collector = r.json()["content"].splitlines()[0]
    assert await real.poll(collector) == (401, {"error": "invalid_place_credential"})
    r = await real.post(cred, "/api/coding-sessions/collector/sync", {"full": True, "sessions": []})
    assert r.status_code == 401


async def test_a_place_speaks_only_for_itself(real):
    one, two = await real.container(), await real.container("other")
    d = await real.w.device(places=(one, two))
    a, b = await real.supply(one), await real.supply(two)
    assert await real.poll(a) is None and await real.poll(b) is None
    await real.w.start(d, place=one)
    assert await real.poll(b) is None
    o = await real.poll(a)
    assert await real.say(b, o, result="failed") == 404 and await real.say(a, o, result="started") == 200


@pytest.mark.parametrize("body", [{}, {"running": "x"}, {"running": ["../x"]}, {"running": [], "place": "p"}, {"running": ["0" * 32] * 501}])
async def test_a_body_that_is_not_as_expected(real, body):
    _d, cred = await real.ready(await real.container())
    assert (await real.post(cred, NEXT, body)).status_code == 400


async def test_a_body_that_never_ends(real):
    _d, cred = await real.ready(await real.container())
    assert (await real.post(cred, ANSWER, {"id": "a", "answer": {"x": "y" * 200_000}})).status_code == 400


async def test_renewed_and_the_old_one_works_until_the_new_one_arrives(real):
    rid = await real.container()
    await real.w.device(places=(rid,))
    first = (await real.fetch_file(rid)).json()["content"]
    have, old = hashlib.sha256(first.encode()).hexdigest(), first.splitlines()[0]
    assert (await real.fetch_file(rid, have)).json() == {"unchanged": True}
    real.w.clock.off = 21 * 3600
    new = await real.supply(rid, have)
    assert await real.poll(old) is None and await real.poll(new) is None
    assert await real.poll(old) == (401, {"error": "invalid_place_credential"})


async def test_an_old_credential_gets_ends_but_no_starts(real):
    """A copy of the container, or one whose worker is gone."""
    rid = await real.container()
    d, cred = await real.ready(rid)
    run = await real.run(d, cred, rid)
    real.w.clock.off = 24 * 3600 - 30
    assert await real.poll(cred, run) is None
    assert (await real.w.start(d, place=rid)).status_code == 202
    real.w.clock.off = 24 * 3600 + 5
    assert await real.poll(cred, run) is None
    await real.w.admin.post(f"/api/session-starts/{run}/end")
    assert (await real.poll(cred, run))["kind"] == "end"


# -- who gets a new one: asked inside the write (5) --------------------------------


@pytest.mark.parametrize("change", ["untick", "block", "unpair", "right", "off", "suspend", "admin"])
async def test_a_new_line_is_refused_when_that_changed_meanwhile(real, monkeypatch, change):
    w, rid = real.w, await real.container()
    d = await w.device(places=(rid,))
    issue = real.store.issue_place

    async def just_before(*a, **kw):
        if change == "untick":
            await real.store.set_places(d["device_id"], w.uid, set())
        elif change == "block":
            await w.state.device_store.block(d["device_id"])
        elif change == "unpair":
            await w.state.device_store.revoke(d["device_id"])
        elif change == "right":
            await w.state.device_store.change_scope(d["device_id"], SESSIONS_START, False)
        elif change == "off":
            await w.state.app_containers.set_collector_off(rid, True)
        elif change == "suspend":
            await w.state.app_containers.suspend(rid, "test")
        else:
            monkeypatch.setattr(places_mod, "owner_of", lambda *_: "")
        return await issue(*a, **kw)

    monkeypatch.setattr(real.store, "issue_place", just_before)
    assert (await real.fetch_file(rid)).status_code == 404
    assert await real.store.lines() == []


async def test_a_line_that_ends_is_renewed_but_never_replaced(real):
    rid = await real.container()
    d = await real.w.device(places=(rid,))
    content = (await real.fetch_file(rid)).json()["content"]
    have, cred = hashlib.sha256(content.encode()).hexdigest(), content.splitlines()[0]
    await real.poll(cred)
    run = await real.risky(d, cred, rid)
    assert (await real.w.admin.delete(f"/api/coding-sessions/collector/credentials/{rid}?ending=1")).status_code == 200
    assert await real.files() == [rid]
    assert (await real.fetch_file(rid, "0" * 64)).status_code == 404  # a new one looks at the switch
    real.w.clock.off = 21 * 3600
    new = await real.supply(rid, have)
    o = await real.poll(new, run)
    assert (o["kind"], o["run"]) == ("end", run)


async def test_the_list_for_older_workers_is_as_it_was(real):
    rid = await real.container()
    await real.state.app_containers.pin_uuid(rid, UUID)
    before = json.loads((await real.signed(LIST)).json()["body"])
    await real.ready(rid)
    after = json.loads((await real.signed(LIST)).json()["body"])
    assert before["containers"] == after["containers"] and [c["id"] for c in after["containers"]] == [rid]
    assert after["files"] == [{**after["containers"][0], "purposes": ["session-start"]}]


# -- a poll that waits -----------------------------------------------------------------


async def waiting(real, cred, monkeypatch, *running):
    monkeypatch.setattr(routes, "WAIT_S", 8.0)
    monkeypatch.setattr(routes, "LOOK_S", 8.0)  # woken, not found by looking again
    task = asyncio.create_task(real.poll(cred, *running))
    await asyncio.sleep(0.3)
    assert not task.done()
    return task


async def test_a_waiting_poll_gets_an_order_at_once(real, monkeypatch):
    rid = await real.container()
    d, cred = await real.ready(rid)
    task = await waiting(real, cred, monkeypatch)
    await real.w.order(d, rid, kind="folders", **FOLDER)
    assert (await asyncio.wait_for(task, 3))["kind"] == "folders"


@pytest.mark.parametrize("change", ["untick", "give back"])
async def test_a_change_reaches_a_waiting_poll(real, monkeypatch, change):
    rid = await real.container()
    d, cred = await real.ready(rid)
    run = await real.risky(d, cred, rid)
    task = await waiting(real, cred, monkeypatch, run)
    if change == "untick":
        await real.w.admin.put(f"/api/devices/{d['device_id']}/session-places", json={"places": []})
        assert (await asyncio.wait_for(task, 3))["run"] == run
    else:
        await real.w.admin.delete(f"/api/cluster/workers/box/containers/{rid}")
        assert await asyncio.wait_for(task, 3) == GONE


async def test_a_newer_poll_ends_the_older(real, monkeypatch):
    rid = await real.container()
    d, cred = await real.ready(rid)
    old = await waiting(real, cred, monkeypatch)
    new = asyncio.create_task(real.poll(cred))
    assert (await asyncio.wait_for(old, 3))[0] == 409
    await real.w.order(d, rid, kind="folders", **FOLDER)
    assert (await asyncio.wait_for(new, 3))["kind"] == "folders"
