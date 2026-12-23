"""What a place may still do after something changed. Nothing calls ``settle`` by
hand unless that is the point."""
from __future__ import annotations

import asyncio

import pytest

from .conftest import FOLDER, PIN
from .real_places import ANSWER, GONE, LIST, NEXT, UUID, _real  # noqa: F401 (the fixture "real")
from tinyagentos.auth import AuthStoreCorruptError
from tinyagentos.device_removal import block_device, remove_device
from tinyagentos.device_scopes import SESSIONS_START
from tinyagentos.request_sweep import sweep_requests
from tinyagentos.session_orders import places as places_mod

pytestmark = pytest.mark.asyncio


# -- each row of the table -------------------------------------------------------


async def both(real, rid, **who):
    d, cred = await real.ready(rid, **who)
    return d, cred, await real.run(d, cred, rid), await real.risky(d, cred, rid)


async def ends_one_by_one(real, cred, careful, risky):
    """Ending: an End for the one without checks, once; the other runs on and can
    still be ended, and only when it is over is the place dropped."""
    o = await real.poll(cred, careful, risky)
    assert (o["kind"], o["run"]) == ("end", risky)
    for _ in range(100):
        await places_mod.settle_all(real.state)
    assert await real.poll(cred, careful, risky) is None
    assert await real.say(cred, o, result="ended") == 200
    for _ in range(100):
        await places_mod.settle_all(real.state)
    assert await real.poll(cred, careful) is None  # (4) confirmed is not asked again
    assert (await real.store.get(careful))["state"] == "started"
    await real.w.admin.post(f"/api/session-starts/{careful}/end")
    o = await real.poll(cred, careful)
    assert (o["kind"], o["run"]) == ("end", careful)
    assert await real.say(cred, o, result="ended") == 200
    assert await real.poll(cred) == GONE and await real.store.lines() == []


@pytest.mark.parametrize("how", ["untick", "unpair", "block", "right"])
async def test_the_last_tick_goes(real, how):
    rid = await real.container()
    d, cred, careful, risky = await both(real, rid)
    if how == "untick":
        await real.w.admin.put(f"/api/devices/{d['device_id']}/session-places", json={"places": []})
    elif how == "right":
        await real.state.device_store.change_scope(d["device_id"], SESSIONS_START, False)
    else:
        await (remove_device if how == "unpair" else block_device)(real.state, d)
    await ends_one_by_one(real, cred, careful, risky)


async def test_the_list_is_switched_off(real):
    rid = await real.container()
    _d, cred, careful, risky = await both(real, rid)
    url = f"/api/coding-sessions/collector/credentials/{rid}"
    r = await real.w.admin.delete(url)
    assert (r.status_code, r.json()) == (409, {"error": "sessions_would_end", "ending": 1})
    assert await real.poll(cred, careful, risky) is None  # nothing changed
    assert (await real.w.admin.delete(url + "?ending=1")).status_code == 200
    assert [x["state"] for x in await real.store.lines()] == ["ending"]  # in the same write
    await ends_one_by_one(real, cred, careful, risky)


async def test_more_of_them_than_the_person_was_told(real):
    rid = await real.container()
    d, cred = await real.ready(rid)
    url = f"/api/coding-sessions/collector/credentials/{rid}"
    await real.risky(d, cred, rid)
    await real.risky(d, cred, rid)
    assert (await real.w.admin.delete(url)).json()["ending"] == 2
    await real.risky(d, cred, rid)
    r = await real.w.admin.delete(url + "?ending=2")
    assert (r.status_code, r.json()["ending"]) == (409, 3)
    assert not (await real.state.app_containers.get(rid))["collector_off"]


async def test_the_admin_right_is_taken_away(real, monkeypatch):
    rid = await real.container()
    _d, cred, careful, risky = await both(real, rid)
    get = real.state.auth.get_user_by_id
    monkeypatch.setattr(real.state.auth, "get_user_by_id", lambda u: {**get(u), "is_admin": False} if u == real.w.uid else get(u))
    o = await real.poll(cred, careful, risky)
    assert (o["kind"], o["run"]) == ("end", risky)
    assert await real.say(cred, o, result="ended") == 200
    assert await real.poll(cred, careful) is None and (await real.store.get(careful))["state"] == "started"


async def test_stop_all(real):
    rid = await real.container()
    _d, cred, careful, risky = await both(real, rid)
    await real.w.admin.post("/api/session-starts/stop-all")
    kinds = []
    for _ in range(2):
        if isinstance(o := await real.poll(cred, careful, risky), dict):
            kinds.append(o["kind"])
            await real.say(cred, o, result="ended")
    assert kinds[0] == "end-all" and (await real.store.get(careful))["state"] == "ended"
    if len(kinds) == 1:
        assert await real.poll(cred) == GONE


async def bobs(real, rid):
    """Bob's own container: made by taOS for him, not taken over."""
    uid, bob = real.w.person("bob")
    await real.state.order_pin_store.set_pin(uid, PIN)
    await real.state.app_containers._db.execute("UPDATE app_containers SET owner_id = ?, created_by = 'user' WHERE id = ?", (uid, rid))
    await real.state.app_containers._db.commit()
    return uid, bob


async def test_a_removed_person(real):
    rid = await real.container()
    uid, bob = await bobs(real, rid)
    async with bob:
        d, cred = await real.ready(rid, owner=bob, uid=uid)
        run = await real.run(d, cred, rid)
    assert (await real.w.admin.delete("/auth/users/bob")).status_code == 200
    o = await real.poll(cred, run)
    assert (o["kind"], o["owner"]) == ("end-all", uid)
    assert await real.poll(cred, run) is None
    assert await real.say(cred, o, result="ended") == 200
    assert await real.poll(cred) == GONE and await real.store.left_behind() == []


@pytest.mark.parametrize("lost", ["gone", "unreadable"])
async def test_lost_accounts_hold_everything(real, monkeypatch, lost):
    """(1) Before any other row: nothing new is asked, what was asked goes out."""
    rid, other = await real.container(), await real.container("other")
    uid, bob = await bobs(real, rid)
    async with bob:
        d, cred, careful, risky = await both(real, rid, owner=bob, uid=uid)
        assert (await bob.post(f"/api/session-starts/{careful}/end")).status_code == 202
    d2, cred2 = await real.ready(other)
    mine = await real.risky(d2, cred2, other)
    get = real.state.auth.get_user_by_id

    def lookup(user_id):
        if user_id != uid:
            return get(user_id)
        if lost == "unreadable":
            raise AuthStoreCorruptError("x")
        return None

    with monkeypatch.context() as m:
        m.setattr(real.state.auth, "get_user_by_id", lookup)
        await remove_device(real.state, d2)  # the other places are settled all the same
        assert [x["state"] for x in await real.store.lines(user_id=real.w.uid)] == ["ending"]
        assert (await real.poll(cred2, mine))["run"] == mine
        await real.state.app_containers.set_collector_off(rid, True)  # would be a row of its own
        await sweep_requests(real.w.app)
        o = await real.poll(cred, careful, risky)
        assert (o["kind"], o["run"]) == ("end", careful)
        assert await real.say(cred, o, result="ended") == 200
        assert await real.poll(cred, risky) is None
        assert [x["state"] for x in await real.store.lines(user_id=uid)] == ["open"]
        assert rid not in await real.files()
    await real.state.app_containers.set_collector_off(rid, False)
    assert await real.poll(cred, risky) is None and (await real.store.get(risky))["state"] == "started"
    assert (await real.w.start(d, place=rid)).status_code == 202
    assert (await real.poll(cred, risky))["kind"] == "start"


@pytest.mark.parametrize("how", ["given back", "suspended", "instance", "paired again", "revoked", "removed"])
async def test_dropped_at_once(real, monkeypatch, how):
    rid = await real.container()
    _d, cred, careful, risky = await both(real, rid)
    if how == "given back":
        assert (await real.w.admin.delete(f"/api/cluster/workers/box/containers/{rid}")).status_code == 200
    elif how == "suspended":
        await real.state.app_containers.suspend(rid, "test")
    elif how == "instance":
        assert (await real.fetch_file(rid, instance=UUID.replace("1", "9"))).status_code == 404
        assert await real.store.lines() == []
    elif how == "paired again":
        await real.pair()
    elif how == "revoked":
        assert (await real.w.admin.post("/api/cluster/workers/box/revoke")).status_code < 300
        assert await real.store.lines() == []
    else:
        await real.w.admin.delete("/api/cluster/workers/box")
        assert await real.store.lines() == []
    assert await real.poll(cred, careful, risky) == GONE
    starts = (await real.w.admin.get("/api/session-starts")).json()["starts"]
    assert {s["id"]: (s["state"], s.get("unreachable")) for s in starts} == {careful: ("started", True), risky: ("started", True)}


async def test_given_back_counts_before_lost_accounts(real, monkeypatch):
    """(1) The only way out when an account never comes back."""
    rid = await real.container()
    uid, bob = await bobs(real, rid)
    async with bob:
        _d, cred = await real.ready(rid, owner=bob, uid=uid)
    get = real.state.auth.get_user_by_id
    monkeypatch.setattr(real.state.auth, "get_user_by_id", lambda u: None if u == uid else get(u))
    assert await real.poll(cred) is None
    assert (await real.w.admin.delete(f"/api/cluster/workers/box/containers/{rid}")).status_code == 200
    assert await real.poll(cred) == GONE


# -- ending in one write, open again (2, 3) -----------------------------------------


async def test_ending_asks_in_the_same_write(real, monkeypatch):
    """The controller stops in between: then neither has happened."""
    rid = await real.container()
    d, cred = await real.ready(rid)
    run = await real.risky(d, cred, rid)
    await real.state.device_store.change_scope(d["device_id"], SESSIONS_START, False)

    async def power_cut(*_):
        raise RuntimeError("power cut")

    with monkeypatch.context() as m:
        m.setattr(real.store, "_wish", power_cut)
        with pytest.raises(RuntimeError):
            await places_mod.settle(real.state, rid)
    assert (await real.store.line(rid))["state"] == "open"
    assert (await real.poll(cred, run))["run"] == run


async def test_the_last_confirmation_and_the_drop_are_one_write(real, monkeypatch):
    rid = await real.container()
    d, cred = await real.ready(rid)
    run = await real.risky(d, cred, rid)
    await remove_device(real.state, d)
    o = await real.poll(cred, run)

    async def power_cut(*_):
        raise RuntimeError("power cut")

    with monkeypatch.context() as m:
        m.setattr(real.store, "_drop", power_cut)
        assert await real.say(cred, o, result="ended") == 500
    assert (await real.store.get(run))["state"] == "started"  # so it is said again
    assert await real.say(cred, o, result="ended") == 200
    assert await real.store.lines() == [] and await real.poll(cred) == GONE


async def test_the_controller_restarts_while_ending(real):
    rid = await real.container()
    d, cred = await real.ready(rid)
    run = await real.risky(d, cred, rid)
    await remove_device(real.state, d)
    sent = await real.poll(cred, run)
    del real.state.session_places_seen, real.state.session_order_desk  # what is only in memory
    await real.store.close()
    await real.store.init()
    assert await real.poll(cred, run) is None  # not asked again at once
    assert await real.say(cred, sent, result="ended") == 200
    assert await real.poll(cred) == GONE


async def test_a_session_that_ends_by_itself_closes_the_line(real):
    rid = await real.container()
    d, cred = await real.ready(rid)
    run = await real.run(d, cred, rid)
    await remove_device(real.state, d)
    assert await real.poll(cred, run) is None
    real.w.clock.off = 100
    assert await real.poll(cred) is None and await real.store.lines() == []  # in that same write
    assert await real.poll(cred) == GONE
    assert (await real.store.get(run))["state"] == "ended"


async def test_ticked_again_while_ending(real):
    rid = await real.container()
    d, cred, careful, risky = await both(real, rid)
    url = f"/api/devices/{d['device_id']}/session-places"
    await real.w.admin.put(url, json={"places": []})
    assert (await real.store.line(rid))["state"] == "ending"
    await real.w.admin.put(url, json={"places": [rid]})
    assert (await real.store.line(rid))["state"] == "open"
    new = (await real.w.start(d, place=rid)).json()["id"]
    assert (await real.poll(cred, careful, risky))["run"] == risky  # first what was asked
    assert (await real.poll(cred, careful, risky))["id"] == new


async def test_two_devices_and_one_is_unticked(real):
    rid = await real.container()
    d, cred = await real.ready(rid)
    await real.w.device(places=(rid,), name="Other")
    await real.w.admin.put(f"/api/devices/{d['device_id']}/session-places", json={"places": []})
    assert (await real.store.line(rid))["state"] == "open" and await real.poll(cred) is None


async def test_one_without_checks_that_comes_late_while_the_list_is_off(real):
    """(3) Said to have failed, and then it runs. The tick is still there."""
    rid = await real.container()
    d, cred = await real.ready(rid)
    careful = await real.run(d, cred, rid)
    late = (await real.w.start(d, place=rid, mode="no-checks", pin=PIN)).json()["id"]
    assert await real.say(cred, await real.poll(cred, careful), result="failed", error="slow") == 200
    assert (await real.w.admin.delete(f"/api/coding-sessions/collector/credentials/{rid}")).status_code == 200
    real.w.clock.off = 70
    o = await real.poll(cred, careful, late)
    assert (o["kind"], o["run"]) == ("end", late)


# -- what a place ended by itself ------------------------------------------------------


async def test_the_owner_reads_why_a_place_ended_a_session(real):
    rid, other = await real.container(), await real.container("other")
    d, cred, careful, risky = await both(real, rid)
    d2, cred2 = await real.ready(other)
    theirs = await real.risky(d2, cred2, other)
    await real.w.admin.post(f"/api/session-starts/{risky}/end")  # asked, and then it ended it for its own reason
    ended = [{"id": risky, "why": "unused"}, {"id": theirs, "why": "refused"}, {"id": careful, "why": "something"}, {"id": "../x", "why": "unused"}]
    r = await real.post(cred, NEXT, {"running": [careful], "ended": ended})
    assert r.status_code == 204  # taken in, and no End for one that is gone
    shown = {s["id"]: (s["state"], s["error"]) for s in (await real.w.admin.get("/api/session-starts")).json()["starts"]}
    assert shown[risky] == ("ended", "ended at the machine: it ran without checks and nobody used it")
    assert shown[careful] == ("started", "") and shown[theirs] == ("started", "")  # another place's is not its to say
    for bad in ("x", [{"id": risky}], [{"id": risky, "why": 7}], [{"id": risky, "why": "unused"}] * 101):
        assert (await real.post(cred, NEXT, {"running": [], "ended": bad})).status_code == 400


@pytest.mark.parametrize("why, text", [("services", "ended when the computer restarted this person's services"), ("machine", "ended when the computer restarted")])
async def test_a_restart_is_a_reason_too(real, why, text):
    rid = await real.container()
    d, cred = await real.ready(rid)
    run = await real.risky(d, cred, rid)
    await real.post(cred, NEXT, {"running": [], "ended": [{"id": run, "why": why}]})
    assert ((got := await real.store.get(run))["state"], got["error"]) == ("ended", text)


async def test_the_reason_is_kept_when_it_had_vanished_from_the_list_before(real):
    rid = await real.container()
    d, cred = await real.ready(rid)
    run = await real.risky(d, cred, rid)
    real.w.clock.off = 70
    await real.poll(cred)
    assert (await real.store.get(run))["state"] == "ended"
    await real.post(cred, NEXT, {"running": [], "ended": [{"id": run, "why": "refused"}]})
    assert (await real.store.get(run))["error"].startswith("ended at the machine: taOS had refused")


# -- "dropped" is only said when it is so (6) -----------------------------------------


async def test_a_failing_controller_does_not_say_dropped(real, monkeypatch):
    rid = await real.container()
    _d, cred = await real.ready(rid)
    db, real.store._db = real.store._db, None
    try:
        for path, body in ((NEXT, {"running": []}), (ANSWER, {"id": "a", "answer": {}})):
            assert (await real.post(cred, path, body)).status_code >= 500
    finally:
        real.store._db = db

    # Neither of the two that say whose machine it is: while starting or stopping.
    for name in ("app_containers", "cluster_pairing"):
        store = getattr(real.state, name)
        db, store._db = store._db, None
        try:
            assert (await real.post(cred, NEXT, {"running": []})).status_code >= 500
            assert (await real.post(cred, ANSWER, {"id": "a", "answer": {}})).status_code >= 500
            await sweep_requests(real.w.app)
        finally:
            store._db = db
    assert [x["state"] for x in await real.store.lines()] == ["open"]
    assert await real.store._read("SELECT * FROM session_place_gone") == []

    async def broken(*_):
        raise RuntimeError("disk")

    with monkeypatch.context() as m:
        m.setattr(real.state.app_containers, "get", broken)
        assert (await real.post(cred, NEXT, {"running": []})).status_code == 500
    # An older database was put back: the line is not known, but nobody dropped it.
    async def forget():
        await real.store._db.execute("DELETE FROM session_place_keys")
    await real.store._write(forget, what="test")
    assert await real.poll(cred) == (401, {"error": "invalid_place_credential"})


# -- what the pages and devices are told ---------------------------------------------------


async def states(real):
    return {p["id"]: p["state"] for p in await real.state.session_places.for_owner(real.w.uid)}


async def test_the_state_of_a_place(real):
    rid = await real.container()
    assert await states(real) == {rid: "not-ticked"}
    d = await real.w.device(places=(rid,))
    assert await states(real) == {rid: "setting-up"}
    real.w.clock.off = 130
    assert await states(real) == {rid: "offline"}  # the worker is off
    await real.signed(LIST)
    assert await states(real) == {rid: "root-step"}  # it is there, but asks only for the list
    cred = await real.supply(rid)
    assert await states(real) == {rid: "setting-up"}
    await real.poll(cred)
    assert await states(real) == {rid: "ready"}
    real.w.clock.off = 200
    assert await states(real) == {rid: "offline"}
    await real.state.app_containers.set_collector_off(rid, True)
    assert await states(real) == {rid: "off"}
    assert (await real.w.start(d, place=rid)).json() == {"error": "its list of coding sessions is switched off in taOS", "state": "off"}


async def test_not_ready_costs_no_pin_and_no_start(real, monkeypatch):
    rid = await real.container()
    d, cred = await real.ready(rid)
    key = "a" * 32
    first = await real.w.start(d, place=rid, key=key)
    real.w.clock.off = 100

    async def asked(*_):
        raise AssertionError("the PIN was looked at")

    with monkeypatch.context() as m:
        m.setattr("tinyagentos.session_orders.desk.check_for", asked)
        r = await real.w.start(d, place=rid, mode="no-checks", pin="0000")
    assert (r.status_code, r.json()) == (409, {"error": "it cannot be reached right now", "state": "offline"})
    assert (await real.w.order(d, rid, kind="folders", **FOLDER)).status_code == 409
    assert len(await real.store.list_starts(real.w.uid)) == 1
    # The answer to the first one got lost: the same again, whatever the place is now.
    again = await real.w.start(d, place=rid, key=key)
    assert again.status_code == 202 and again.json()["id"] == first.json()["id"]


async def test_an_offline_place_keeps_its_tick(real):
    rid = await real.container()
    d, _cred = await real.ready(rid)
    real.w.clock.off = 100
    url = f"/api/devices/{d['device_id']}/session-places"
    shown = (await real.w.admin.get(url)).json()["places"]
    assert [(p["id"], p["state"], p["on"]) for p in shown] == [(rid, "offline", True)]
    r = await real.w.admin.put(url, json={"places": [p["id"] for p in shown if p["on"]]})
    assert r.json()["places"][0]["on"] and (await real.store.line(rid))["state"] == "open"


# -- the sweep ----------------------------------------------------------------------------


@pytest.mark.parametrize("pairs", [True, False])
async def test_the_sweep_finishes_a_removal(real, monkeypatch, pairs):
    rid = await real.container()
    uid, bob = await bobs(real, rid)
    async with bob:
        d, cred = await real.ready(rid, owner=bob, uid=uid)
        run = await real.run(d, cred, rid)

    async def broken(_):
        raise RuntimeError("disk full")

    with monkeypatch.context() as m:
        m.setattr(real.store, "remove_user", broken)
        assert (await real.w.admin.delete("/auth/users/bob")).status_code == 200
    assert await real.poll(cred, run) is None  # held: only noted
    if not pairs:
        monkeypatch.setattr(real.state, "device_pair_requests", None)
    await sweep_requests(real.w.app)
    assert (await real.poll(cred, run))["kind"] == "end-all"


async def test_the_sweep_waits_for_a_deletion_under_way(real, monkeypatch):
    rid = await real.container()
    uid, bob = await bobs(real, rid)
    await bob.aclose()
    began, go_on = asyncio.Event(), asyncio.Event()
    remove = real.state.coding_live_store.remove_user

    async def slow(user_id):
        began.set()
        await go_on.wait()
        return await remove(user_id)

    monkeypatch.setattr(real.state.coding_live_store, "remove_user", slow)
    deleting = asyncio.create_task(real.w.admin.delete("/auth/users/bob"))
    await began.wait()
    sweep = asyncio.create_task(sweep_requests(real.w.app))
    await asyncio.sleep(0.3)
    assert await real.store.people_leaving() == {uid}  # not taken for one who stays
    go_on.set()
    assert (await deleting).status_code == 200
    await sweep
    assert await real.store.people_leaving() == set()
