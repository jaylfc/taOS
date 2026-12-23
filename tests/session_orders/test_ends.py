"""Ending what devices started: one, all, and after a device or a person is removed."""
from __future__ import annotations

import time

import pytest

from .conftest import PIN
from tinyagentos.device_removal import forget_removed_devices, remove_device
from tinyagentos.session_orders import desk as desk_mod

pytestmark = pytest.mark.asyncio


async def running_one(world, d, **over):
    oid = (await world.start(d, **over)).json()["id"]
    await world.say(await world.fetch(), result="started", run=oid, pid=7)
    return oid


async def test_end_is_asked_until_the_place_confirms_it(world):
    d = await world.device()
    run = await running_one(world, d)
    r = await world.call(d, "POST", "/api/device/v1/session-ends", json={"run": run})
    assert r.status_code == 202
    first = await world.fetch(running=[run])
    assert (first["kind"], first["run"]) == ("end", run)
    assert await world.fetch(running=[run]) is None  # just sent
    await world.say(first, result="still-running")
    [s] = (await world.call(d, "GET", "/api/device/v1/session-places")).json()["sessions"]
    assert s["ending"] == "still-running"
    world.clock.off = 3600
    second = await world.fetch(running=[run])
    assert second["run"] == run and second["id"] != first["id"]
    assert not await world.say(second, "p2", result="ended")
    assert await world.say(second, result="ended", others_may_run=True)
    world.clock.off = 7200
    assert await world.fetch() is None
    s = await world.state.session_order_store.get(run)
    assert s["state"] == "ended" and s["others_may_run"] is True


async def test_end_is_for_your_own_sessions_and_works_from_the_web(world):
    d = await world.device()
    run = await running_one(world, d)
    uid, bob = world.person("bob")
    world.places[uid] = [{"id": "p9", "name": "bobs"}]
    async with bob:
        theirs = await world.device(places=("p9",), owner=bob, uid=uid)
        assert (await world.call(theirs, "POST", "/api/device/v1/session-ends", json={"run": run})).status_code == 404
        assert (await bob.post(f"/api/session-starts/{run}/end")).status_code == 404
        await bob.post("/api/session-starts/stop-all")
    assert await world.fetch(running=[run]) is None
    assert (await world.admin.post(f"/api/session-starts/{run}/end")).status_code == 202
    assert (await world.fetch(running=[run]))["run"] == run


async def test_stop_all_takes_the_right_from_every_device(world):
    one, two = await world.device(places=("p1", "p2")), await world.device()
    run = await running_one(world, one)
    waiting = (await world.start(two)).json()["id"]
    assert (await world.admin.post("/api/session-starts/stop-all")).status_code == 202
    for d in (one, two):
        assert (await world.start(d)).status_code == 403
    o = await world.fetch(running=[run])
    assert o["kind"] == "end-all" and "run" not in o
    assert await world.fetch("p2") is None  # nothing ever ran there: that End would end a later session
    await world.say(o, result="ended", count=1)
    assert await world.fetch() is None
    store = world.state.session_order_store
    assert (await store.get(run))["state"] == "ended" and (await store.get(waiting))["state"] == "failed"


async def test_end_all_never_reaches_a_later_session(world):
    d = await world.device()
    old = await running_one(world, d)
    gone = await running_one(world, d)
    await world.call(d, "POST", "/api/device/v1/session-ends", json={})
    lost = await world.fetch(running=[old, gone])
    assert lost["kind"] == "end-all"  # and its answer never came
    new = (await world.start(d)).json()["id"]
    assert await world.fetch(running=[old, gone]) is None  # not before the machine has answered
    world.clock.off = 20
    again = await world.fetch(running=[old])
    assert again["kind"] == "end-all"
    await world.say(again, result="still-running", count=1)
    for _ in range(2):  # from now on only the ones it was meant for
        o = await world.fetch(running=[old])
        assert o["kind"] == "end" and o["run"] in (old, gone)
        await world.say(o, result="still-running")
    world.clock.off = 22
    assert (await world.fetch(running=[old]))["id"] == new
    seen = set()
    for off in range(40, 200, 20):
        world.clock.off = off
        o = await world.fetch(running=[old, new])
        seen.add((o["kind"], o["run"]))
        await world.say(o, result="unknown")
    assert (("end-all", "") not in seen) and {r for _, r in seen} <= {old, gone}


async def test_a_start_is_dated_after_the_last_end_all(world, monkeypatch):
    """For a machine, what was ordered in the same second was ordered before."""
    now = int(time.time())
    monkeypatch.setattr(desk_mod, "_wall", lambda: now)
    d = await world.device(places=("p1", "p2"))
    for p in ("p1", "p2"):
        await world.set_up(p)
    await world.call(d, "POST", "/api/device/v1/session-ends", json={})
    ends = [await world.fetch(place=p) for p in ("p1", "p2")]
    assert {o["kind"] for o in ends} == {"end-all"} and ends[0]["issued"] == now
    await world.say(ends[0], result="ended", count=0)
    new = (await world.start(d)).json()["id"]
    assert await world.fetch() is None
    now += 1
    got = await world.fetch()
    assert got["id"] == new and got["issued"] > ends[0]["issued"]


async def test_a_removed_device_ends_what_it_started_without_checks(world):
    d = await world.device()
    careful = await running_one(world, d)
    risky = await running_one(world, d, mode="no-checks", pin=PIN)
    await remove_device(world.state, d)
    o = await world.fetch(running=[careful, risky])
    assert (o["kind"], o["run"]) == ("end", risky)
    await world.say(o, result="ended")
    assert await world.fetch(running=[careful]) is None
    starts = (await world.admin.get("/api/session-starts")).json()["starts"]
    assert {s["id"]: s["state"] for s in starts} == {careful: "started", risky: "ended"}  # the log stays


async def test_removed_while_the_controller_stopped(world):
    d = await world.device()
    risky = await running_one(world, d, mode="no-checks", pin=PIN)
    await world.state.device_store.revoke(d["device_id"])  # and then the power went

    class Pairs:
        async def forget_devices_except(self, paired):
            pass

    await forget_removed_devices(world.state.device_store, Pairs(), world.state.session_order_store)
    assert (await world.fetch(running=[risky]))["run"] == risky
