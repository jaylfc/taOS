"""Whose sessions they are: a machine that changes its owner, a person who was
removed, a device that is ticked for some machines only."""
from __future__ import annotations

import asyncio

import pytest

from .conftest import PIN, START
from .test_ends import running_one
from tinyagentos.device_removal import finish_removed_people, remove_device
from tinyagentos.session_orders import store as store_mod

pytestmark = pytest.mark.asyncio
ENDS = "/api/device/v1/session-ends"


async def seen(world, d):
    return {s["id"]: s for s in (await world.call(d, "GET", "/api/device/v1/session-places")).json()["sessions"]}


async def test_a_machine_that_changes_its_owner_keeps_them_apart(world):
    """The same id of the machine, first the admin's and then bob's."""
    d = await world.device()
    old = await running_one(world, d)
    unanswered = (await world.start(d)).json()["id"]
    late = await world.fetch(running=[old])
    assert late["id"] == unanswered
    uid, bob = world.person("bob")
    world.places = {world.uid: [], uid: [{"id": "p1", "name": "workbench"}]}
    async with bob:
        theirs = await world.device(owner=bob, uid=uid)
        run = (await world.start(theirs)).json()["id"]
        assert (await world.admin.post("/api/session-starts/stop-all")).status_code == 202
        o = await world.fetch(owner=uid)  # held back by nobody else's End all
        assert (o["kind"], o["id"]) == ("start", run)
        assert not await world.say(o, result="started", run=run, pid=8)  # not said by the admin's machine
        assert await world.say(o, owner=uid, result="started", run=run, pid=8)
        store = world.state.session_order_store
        assert not await world.say(late, owner=uid, result="started", run=unanswered, pid=9)
        world.clock.off = 300
        await world.fetch(owner=uid, running=[run])
        assert (await store.get(old))["state"] == "started"  # bob's machine knows nothing of it
        await bob.post("/api/session-starts/stop-all")
        end = await world.fetch(owner=uid, running=[run])
        mine = await world.fetch(running=[old])
        assert end["kind"] == mine["kind"] == "end-all" and end["id"] != mine["id"]
        assert not await world.say(mine, owner=uid, result="ended")
        assert await world.say(end, owner=uid, result="ended")
    assert (await store.get(run))["state"] == "ended" and (await store.get(old))["state"] == "started"
    assert await world.say(mine, result="ended") and (await store.get(old))["state"] == "ended"


async def test_an_old_session_that_runs_stays_on_the_list(world, monkeypatch):
    monkeypatch.setattr(store_mod, "STARTS_PER_HOUR", 1000)
    d = await world.device()
    old = await running_one(world, d)
    for n in range(100):
        await world.state.session_order_store.claim(
            request_key=f"k{n}", device_id=d["device_id"], device_name="Slate", user_id=world.uid, place_id="p1",
            place_name="workbench", tool="claude-code", mode="ask", risky=False)
    world.clock.off = 200
    assert list(await seen(world, d)) == [old]
    starts = (await world.admin.get("/api/session-starts")).json()["starts"]
    assert len(starts) == 101 and starts[-1]["id"] == old


@pytest.mark.parametrize("said", ["failed", "ended"])
async def test_one_that_was_called_over_and_runs_is_there_again(world, said):
    d = await world.device()
    oid = (await world.start(d)).json()["id"]
    await world.say(await world.fetch(), result="failed" if said == "failed" else "started", error="the tool ended at once", run=oid)
    if said == "ended":
        await world.call(d, "POST", ENDS, json={"run": oid})
        await world.say(await world.fetch(running=[oid]), result="ended")
    await world.fetch(running=[oid])
    assert await seen(world, d) == {}  # it may have been listed a moment before
    world.clock.off = 70
    await world.fetch(running=[oid])
    assert {i: (s["state"], s["error"]) for i, s in (await seen(world, d)).items()} == {oid: ("started", "")}


async def test_one_without_checks_does_not_come_back_after_its_device_went(world):
    d = await world.device()
    oid = (await world.start(d, mode="no-checks", pin=PIN)).json()["id"]
    await world.say(await world.fetch(), result="failed", error="the tool ended at once")
    await remove_device(world.state, d)
    world.clock.off = 70
    o = await world.fetch(running=[oid])
    assert (o["kind"], o["run"]) == ("end", oid)


async def test_a_device_sees_and_ends_only_on_its_own_machines(world):
    one, both = await world.device(), await world.device(places=("p1", "p2"))
    here = await running_one(world, both)
    there = (await world.start(both, place="p2")).json()["id"]
    await world.say(await world.fetch("p2"), "p2", result="started", run=there, pid=8)
    assert set(await seen(world, one)) == {here} and set(await seen(world, both)) == {here, there}
    gone = await world.call(one, "POST", ENDS, json={"run": there})
    none = await world.call(one, "POST", ENDS, json={"run": "0" * 32})
    assert gone.status_code == none.status_code == 404 and gone.json() == none.json()
    assert (await world.call(one, "POST", ENDS, json={})).status_code == 202
    assert await world.fetch("p2", running=[there]) is None
    assert (await world.fetch(running=[here]))["kind"] == "end-all"


async def test_taking_a_tick_away_ends_only_what_runs_without_checks(world):
    d = await world.device(places=("p1", "p2"))
    careful, risky = await running_one(world, d), await running_one(world, d, mode="no-checks", pin=PIN)
    asked = "/api/device/v1/session-orders/" + careful
    assert (await world.call(d, "GET", asked)).status_code == 200
    r = await world.admin.put(f"/api/devices/{d['device_id']}/session-places", json={"places": ["p2"]})
    assert r.status_code == 200 and await seen(world, d) == {}
    assert (await world.call(d, "GET", asked)).status_code == 404
    o = await world.fetch(running=[careful, risky])
    assert (o["kind"], o["run"]) == ("end", risky)
    await world.say(o, result="ended")
    assert await world.fetch(running=[careful]) is None


async def test_the_last_end_all_outlives_a_removed_person(world):
    uid, bob = world.person("bob")
    world.places[uid] = [{"id": "p7", "name": "never set up"}, {"id": "p8", "name": "attic"}, {"id": "p9", "name": "bobs"}]
    await world.set_up("p8", uid)
    store = world.state.session_order_store
    async with bob:
        d = await world.device(places=("p8", "p9"), owner=bob, uid=uid)
        run = (await world.start(d, place="p9")).json()["id"]
        await world.say(await world.fetch("p9", owner=uid), "p9", uid, result="started", run=run, pid=7)
        waiting = await world.start(d, place="p9")
        assert waiting.status_code == 202
    assert (await world.admin.delete("/auth/users/bob")).status_code == 200
    del world.places[uid]
    for table in ("session_starts", "session_start_places"):
        assert await store._read(f"SELECT * FROM {table}") == []
    assert (await world.start(d, place="p9")).status_code in (401, 403, 404)
    assert [p["place_id"] for p in await store.left_behind()] == ["p8", "p9"]
    first = await world.fetch("p9", owner=uid, running=[run])
    assert first["kind"] == "end-all" and first["owner"] == uid
    await world.say(first, "p9", uid, result="still-running")  # and asked again, not given up
    world.clock.off = 20
    again = await world.fetch("p9", owner=uid, running=[run])
    assert again["kind"] == "end-all" and again["id"] != first["id"]
    assert [(p["place_id"], p["sent"], p["said"]) for p in await store.left_behind()] == [("p8", False, ""), ("p9", True, "still-running")]
    await world.say(again, "p9", uid, result="ended")
    world.clock.off = 90
    assert await world.fetch("p9", owner=uid) is None
    assert [p["place_id"] for p in await store.left_behind()] == ["p8"]
    assert str(START["path"]) not in str(await store._read("SELECT * FROM session_ends"))


async def bob_with_a_session(world):
    uid, bob = world.person("bob")
    world.places[uid] = [{"id": "p7", "name": "never set up"}, {"id": "p8", "name": "attic"}, {"id": "p9", "name": "bobs"}]
    await world.set_up("p8", uid)
    async with bob:
        d = await world.device(places=("p8", "p9"), owner=bob, uid=uid)
        run = (await world.start(d, place="p9")).json()["id"]
        await world.say(await world.fetch("p9", owner=uid), "p9", uid, result="started", run=run, pid=7)
    return uid, run


async def test_stopped_between_the_account_and_the_last_end_all(world, monkeypatch):
    uid, _run = await bob_with_a_session(world)
    mine = await running_one(world, await world.device())
    store = world.state.session_order_store

    async def power_cut(*_):
        raise RuntimeError("power cut")

    with monkeypatch.context() as m:
        m.setattr(store, "remove_user", power_cut)
        assert (await world.admin.delete("/auth/users/bob")).status_code == 200
    assert world.state.auth.get_user_by_id(uid) is None and await store.left_behind() == []
    del world.places[uid]
    await finish_removed_people(world.state.auth, store)
    assert [p["place_id"] for p in await store.left_behind()] == ["p8", "p9"]  # also where nothing was started, but not p7
    assert (await world.fetch("p9", owner=uid))["kind"] == "end-all"
    assert (await store.get(mine))["state"] == "started" and await store.people_leaving() == set()


async def test_stopped_before_the_account_went(world):
    uid, run = await bob_with_a_session(world)
    store = world.state.session_order_store
    await store.leaving(uid)
    await finish_removed_people(world.state.auth, store)
    assert await store.people_leaving() == set() and await store.left_behind() == []
    assert (await store.get(run))["state"] == "started"
    world.state.auth.delete_user("bob", "admin")  # an old note must not count for anything later
    await finish_removed_people(world.state.auth, store)
    assert await store.left_behind() == []


async def test_a_refused_removal_ends_nothing(world):
    mine = await running_one(world, await world.device())
    assert (await world.admin.delete("/auth/users/admin")).status_code == 400
    store = world.state.session_order_store
    assert await store.people_leaving() == set() and await store.left_behind() == []
    assert (await store.get(mine))["state"] == "started"


async def test_a_removal_that_fails_half_way_ends_nothing(world, monkeypatch):
    uid, run = await bob_with_a_session(world)
    store = world.state.session_order_store

    async def broken(_):
        raise RuntimeError("disk full")

    with monkeypatch.context() as m:
        m.setattr(world.state.coding_live_store, "remove_user", broken)
        with pytest.raises(RuntimeError):
            await world.admin.delete("/auth/users/bob")
    assert world.state.auth.get_user_by_id(uid) and await store.people_leaving() == set()
    assert (await store.get(run))["state"] == "started"


async def test_a_refused_removal_leaves_the_note_of_another_one(world, monkeypatch):
    """Bob, an admin too, tries to delete himself while he is being removed."""
    uid, bob = world.person("bob")
    world.places[uid] = [{"id": "p8", "name": "attic"}]
    await world.set_up("p8", uid)
    auth = world.state.auth
    accounts = auth._read_users()
    next(u for u in accounts["users"] if u["id"] == uid)["is_admin"] = True
    auth._write_users(accounts)
    real, refused = world.state.coding_live_store.remove_user, []

    async def meanwhile(user_id):
        if not refused:
            refused.append(asyncio.ensure_future(bob.delete("/auth/users/bob")))
            await asyncio.sleep(0.5)
        return await real(user_id)

    monkeypatch.setattr(world.state.coding_live_store, "remove_user", meanwhile)
    async with bob:
        assert (await world.admin.delete("/auth/users/bob")).status_code == 200
        assert (await refused[0]).status_code in (400, 401, 403)
    assert [p["place_id"] for p in await world.state.session_order_store.left_behind()] == ["p8"]


@pytest.mark.parametrize("accounts", ["missing", "empty", "older", "unreadable"])
@pytest.mark.parametrize("noted", [False, True])
async def test_lost_accounts_are_not_removed_people(world, accounts, noted):
    """With the old single password still there, a lost file looks like a set up taOS."""
    auth, store = world.state.auth, world.state.session_order_store
    before = auth._user_file.read_text()
    uid, run = await bob_with_a_session(world)
    mine = await running_one(world, await world.device())
    if noted and accounts != "older":  # stopped while bob was being removed, and then the file was lost
        await store.leaving(uid)
    auth._password_file.write_text("x")
    if accounts == "missing":
        auth._user_file.unlink()
    else:
        auth._user_file.write_text({"empty": '{"users": []}', "older": before, "unreadable": "{"}[accounts])
    await finish_removed_people(auth, store)
    assert await store.left_behind() == []
    assert [(await store.get(i))["state"] for i in (run, mine)] == ["started", "started"]
    assert await store.people_leaving() == ({uid} if noted and accounts != "older" else set())


async def test_a_poll_leaves_the_orders_of_another_owner_alone(world):
    """Two people whose machines have the same id."""
    d = await world.device()
    mine = (await world.start(d)).json()["id"]
    uid, bob = world.person("bob")
    await bob.aclose()
    assert await world.fetch(owner=uid) is None
    assert (await world.state.session_order_store.get(mine))["state"] == "waiting"
    assert (await world.fetch())["id"] == mine
