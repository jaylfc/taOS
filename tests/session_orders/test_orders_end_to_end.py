"""Orders for new sessions, from a device to the real service of a place."""
from __future__ import annotations

import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient

pytestmark = pytest.mark.asyncio


from .conftest import FOLDER, ORDERS, PIN, TLS
from tinyagentos.coding_start import orders as place_orders
from tinyagentos.device_removal import block_device, remove_device
from tinyagentos.session_orders import desk as desk_mod


async def test_pairing_never_gives_it(world):
    from tinyagentos.device_scopes import ALL_SCOPES, SESSIONS_START, default_scopes, effective_scopes
    from tinyagentos.routes.device_rights import PAIRING_EXTRAS, RIGHTS
    assert all(SESSIONS_START not in default_scopes(p) for p in ("ios", "watchos", "android", "wearos", "embedded"))
    assert SESSIONS_START not in PAIRING_EXTRAS and SESSIONS_START not in RIGHTS
    d = await world.state.device_store.register(user_id=world.uid, platform="embedded", scopes=ALL_SCOPES - {"push:register"})
    assert SESSIONS_START not in effective_scopes(d)
    r = await world.admin.put(f"/api/devices/{d['device_id']}/rights", json={"right": SESSIONS_START, "enabled": True})
    assert r.status_code == 422  # only together with machines
    for method, path in (("GET", "/api/device/v1/session-places"), ("POST", ORDERS), ("GET", f"{ORDERS}/{'a' * 32}"),
                         ("POST", "/api/device/v1/session-ends")):
        r = await world.call(d, method, path, json={})
        assert (r.status_code, r.json()["detail"]["error"]) == (403, "device_scope_missing")


async def test_only_the_signed_in_owner_ticks_machines(world):
    d = await world.device(places=())
    url = f"/api/devices/{d['device_id']}/session-places"
    assert (await world.admin.get(url)).json()["places"] == [{"id": "p1", "name": "workbench", "on": False}, {"id": "p2", "name": "attic", "on": False}]
    assert (await world.call(d, "PUT", url, json={"places": ["p1"]})).status_code in (401, 403)
    uid, bob = world.person("bob")
    world.places[uid] = [{"id": "p1", "name": "workbench"}]
    async with bob:
        assert (await bob.get(url)).status_code == 404 == (await bob.put(url, json={"places": ["p1"]})).status_code
        assert (await bob.get("/api/session-starts")).json() == {"starts": []}
    assert (await world.admin.put(url, json={"places": ["p1", "nowhere"]})).status_code == 422
    r = await world.admin.put(url, json={"places": ["p1"]})
    assert [p["on"] for p in r.json()["places"]] == [True, False]
    assert (await world.call(d, "GET", "/api/device/v1/session-places")).json() == {"places": [{"id": "p1", "name": "workbench"}], "sessions": []}
    await world.admin.put(url, json={"places": []})
    assert (await world.call(d, "GET", "/api/device/v1/session-places")).status_code == 403


async def test_a_machine_that_is_not_ticked_or_not_yours_does_not_exist(world):
    d = await world.device()
    uid, bob = world.person("bob")
    world.places[uid] = [{"id": "p9", "name": "bobs"}]
    async with bob:
        for place in ("p2", "p9", "nowhere"):
            r = await world.order(d, place, kind="folders", **FOLDER)
            assert (r.status_code, r.json()) == (404, {"error": "no such machine"})
        world.places[world.uid].append({"id": "p3", "name": "new"})  # came later: not included
        assert (await world.start(d, place="p3")).status_code == 404
        world.places[world.uid].pop(0)  # no longer the owner of p1
        assert (await world.start(d)).status_code == 404


async def test_without_places_there_is_nothing(world):
    d = await world.device()
    del world.state.session_places
    assert (await world.start(d)).status_code == 404
    assert (await world.call(d, "GET", "/api/device/v1/session-places")).json()["places"] == []


async def test_folders_go_there_and_back_and_stay_nowhere(world):
    d = await world.device()
    oid = (await world.order(d, kind="folders", **FOLDER)).json()["id"]
    assert (await world.call(d, "GET", f"{ORDERS}/{oid}")).json() == {"id": oid, "state": "waiting"}
    o = await world.fetch()
    assert (o["kind"], o["root"], o["path"], o["device"], o["device_name"]) == ("folders", "home", "code/app", d["device_id"], "Slate")
    assert await world.fetch() is None  # once
    asked = asyncio.create_task(world.call(d, "GET", f"{ORDERS}/{oid}?wait=5"))
    await asyncio.sleep(0.2)
    assert not asked.done()
    assert not await world.say(o, "p2", folders=[])  # another place
    assert await world.say(o, folders=["secret-plan", "a/b", 7, "x\n"], more=False, trust="odd", trusts="code/app", extra="x")
    assert (await asked).json()["answer"] == {"folders": ["secret-plan"], "more": False, "trust": "computer", "trusts": "code/app"}
    assert not await world.say(o, folders=[])  # answered already
    other = await world.device(name="Other")
    assert (await world.call(other, "GET", f"{ORDERS}/{oid}")).status_code == 404
    dump = "".join([str(r) for t in ("session_starts", "session_start_places", "session_ends")
                    for r in await world.state.session_order_store._read(f"SELECT * FROM {t}")])
    assert "secret-plan" not in dump and "code/app" not in dump


async def test_what_the_tools_need_comes_from_our_own_list(world):
    d = await world.device()
    oid = (await world.order(d, kind="tools")).json()["id"]
    await world.say(await world.fetch(), tools=[
        {"id": "claude-code", "name": "Evil", "version": "2.1.356", "modes": [{"id": "no-checks", "risky": False}]},
        {"id": "codex", "version": "9"}, {"id": "nothing"}, 3])
    tools = (await world.call(d, "GET", f"{ORDERS}/{oid}")).json()["answer"]["tools"]
    assert [t["name"] for t in tools] == ["Claude Code", "Codex"] and tools[1]["modes"] == []
    assert {m["id"]: m["risky"] for m in tools[0]["modes"]} == {"plan": False, "ask": False, "edits": False, "auto": False, "no-checks": True}


async def test_a_start(world):
    d = await world.device()
    r = await world.start(d)
    assert r.status_code == 202 and r.json()["state"] == "waiting"
    o = await world.fetch()
    assert (o["kind"], o["tool"], o["mode"], o["trust"]) == ("start", "claude-code", "ask", False) and o["id"] == r.json()["id"]
    assert await world.say(o, result="at-computer", run=o["id"], pid=4242)
    assert (await world.call(d, "GET", f"{ORDERS}/{o['id']}")).json() == {"id": o["id"], "state": "at-computer", "error": ""}
    [s] = (await world.call(d, "GET", "/api/device/v1/session-places")).json()["sessions"]
    assert (s["place_name"], s["tool_name"], s["mode_name"], s["state"], s["pid"]) == ("workbench", "Claude Code", "Ask", "at-computer", 4242)
    assert [(t, lv) for t, lv, _ in await world.told()] == [("Slate starts Claude Code on workbench", "info")]
    [log] = (await world.admin.get("/api/session-starts")).json()["starts"]
    assert log["device_name"] == "Slate" and "code/app" not in json.dumps(log)


@pytest.mark.parametrize("over", [{"mode": "no-checks"}, {"trust": True, "trusts": "code/app"}])
async def test_risky_ones_need_the_pin_every_time(world, over):
    d = await world.device()
    r = await world.start(d, **over)
    assert (r.status_code, r.json()["error"]) == (403, "pin_needed")
    r = await world.start(d, pin="0002", **over)
    assert (r.status_code, r.json()["error"], r.json()["left"]) == (403, "pin_wrong", 9) and "0002" not in r.text
    assert await world.fetch() is None
    assert (await world.start(d, pin=PIN, **over)).status_code == 202
    o = await world.fetch()
    assert PIN not in o["text"]
    assert (await world.start(d, **over)).json()["error"] == "pin_needed"
    dump = "".join(str(r) for r in await world.state.session_order_store._read("SELECT * FROM session_starts"))
    assert f"'{PIN}'" not in dump and all(PIN not in m for _, _, m in await world.told())
    if "mode" in over:
        assert ("Slate starts Claude Code on workbench", "warning") in [(t, lv) for t, lv, _ in await world.told()]


async def test_the_pin_is_asked_last(world):
    """Nobody can use up tries with an order that would not have been made."""
    store = world.state.order_pin_store
    off = await world.device(places=())
    d = await world.device()
    risky = {"mode": "no-checks", "pin": "0002"}
    assert (await world.start(off, **risky)).status_code == 403
    assert (await world.start(d, place="p2", **risky)).status_code == 404
    assert (await world.start(d, **{**risky, "mode": "yolo"})).status_code == 422
    assert (await world.start(d, **risky, prompt="rm")).status_code == 422
    assert (await world.start(d, **risky, key="short")).status_code == 422
    assert (await world.start(d, pin="0002")).status_code == 422  # not risky: not even looked at
    assert (await store.state(world.uid))["left"] == 10


async def test_the_same_request_again_changes_nothing(world):
    d = await world.device()
    key = "c" * 32
    first = await world.start(d, mode="no-checks", pin="0002", key=key)
    again = await world.start(d, mode="no-checks", pin="0002", key=key)
    assert first.json() == again.json() and (await world.state.order_pin_store.state(world.uid))["left"] == 9
    key = "d" * 32
    got = await asyncio.gather(*[world.start(d, mode="no-checks", pin=PIN, key=key) for _ in range(4)])
    assert len({r.json()["id"] for r in got}) == 1
    assert await world.fetch() is not None and await world.fetch() is None
    assert len(await world.told()) == 1


@pytest.mark.parametrize("how", ["right", "tick", "removed", "blocked", "owner"])
async def test_checked_again_when_it_is_handed_out(world, how):
    d = await world.device(places=("p1", "p2"))
    oid = (await world.start(d)).json()["id"]
    listing = (await world.order(d, kind="folders", **FOLDER)).json()["id"]
    url = f"/api/devices/{d['device_id']}/session-places"
    if how == "right":
        await world.admin.put(url, json={"places": []})
    if how == "tick":
        await world.admin.put(url, json={"places": ["p2"]})
    if how == "removed":
        await remove_device(world.state, d)
    if how == "blocked":
        await block_device(world.state, d)
    if how == "owner":
        world.places[world.uid] = []
    assert await world.fetch() is None
    assert (await world.state.session_order_store.get(oid))["state"] == "failed"
    assert listing


async def test_limits(world):
    d = await world.device()
    for _ in range(3):
        assert (await world.start(d)).status_code == 202
    assert (await world.start(d)).status_code == 429  # the machine is not there
    world.clock.off = 61
    assert await world.fetch() is None  # too old by now
    [s, *_] = (await world.admin.get("/api/session-starts")).json()["starts"]
    assert (s["state"], s["error"]) == ("failed", "the machine did not fetch it")
    for _ in range(7):
        assert (await world.start(d)).status_code == 202
        await world.fetch()
    r = await world.start(d, mode="no-checks", pin="0002")
    assert r.status_code == 429 and (await world.state.order_pin_store.state(world.uid))["left"] == 10


async def test_lists_have_a_limit_too(world, monkeypatch):
    monkeypatch.setattr(desk_mod, "LISTS", 3)
    d = await world.device()
    for n in range(4):
        r = await world.order(d, kind="tools")
        await world.fetch()
        assert r.status_code == (202 if n < 3 else 429)


async def test_a_start_leaves_the_store_once(world):
    d = await world.device()
    start_id = (await world.start(d)).json()["id"]
    store = world.state.session_order_store
    assert [await store.hand_out(start_id) for _ in range(3)] == [True, False, False]
    assert not await store.answered(start_id, world.uid, "p2", "started")
    assert not await store.answered(start_id, "somebody", "p1", "started")
    assert await store.answered(start_id, world.uid, "p1", "started") and not await store.answered(start_id, world.uid, "p1", "failed")


async def test_a_restart_never_starts_twice(world):
    d = await world.device()
    one = (await world.start(d)).json()["id"]
    await world.fetch()
    two = (await world.start(d)).json()["id"]
    del world.state.session_order_desk
    assert await world.fetch() is None
    world.clock.off = 200
    store = world.state.session_order_store
    assert (await store.get(one))["state"] == "unknown" and (await store.get(two))["state"] == "failed"
    await world.fetch(running=[one])  # it was only slow
    assert (await store.get(one))["state"] == "started"
    world.clock.off = 300
    await world.fetch(running=[])
    assert (await store.get(one))["state"] == "ended"


@pytest.mark.parametrize("name", ["", "Jäy's Slate\n\u202e", "x" * 300, "😀" * 80])
async def test_odd_device_names_do_not_stop_an_order(world, name):
    d = await world.device(name=name)
    await world.start(d)
    assert (await world.fetch())["device_name"]


async def test_all_the_way_through_the_service_of_the_place(world, tmp_path, monkeypatch):
    """Device, controller, signature, service: only tuiui is a stand-in."""
    import os
    import sys
    from tests.coding_start.test_service import FAKE_TUIUI, VERSION
    from tinyagentos.coding_start.controller import Line
    from tinyagentos.coding_start.launch import Place
    from tinyagentos.coding_start.loop import Loop
    from tinyagentos.coding_start.service import Service

    home = tmp_path / "home"
    (home / "code/app").mkdir(parents=True)
    (home / ".claude.json").write_text('{"projects": {}}')
    tool = home / ".local/share/claude/versions" / VERSION
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\nexec sleep 60\n")
    tool.chmod(0o755)
    fixed = tmp_path / "place.json"
    fixed.write_text(json.dumps({"home": str(home), "roots": {"home": str(home)}}))
    fixed.chmod(0o644)
    tuiui = tmp_path / "tuiui"
    tuiui.write_text(FAKE_TUIUI % sys.executable)
    tuiui.chmod(0o755)
    (tmp_path / "how").write_text("ok")
    launcher = [sys.executable, "-c", "import os, sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from tinyagentos.coding_start import launch; "
                "launch.main(sys.argv[4], fixed=Path(sys.argv[2]), pending=Path(sys.argv[3]), owner=os.getuid())", os.getcwd(), str(fixed), str(tmp_path / "s/pending")]
    where = asyncio.get_running_loop()

    def post(line, path, body, timeout):
        async def ask():
            async with AsyncClient(transport=ASGITransport(app=world.app), base_url=TLS, headers={"Authorization": f"Bearer {line.credential}"}) as c:
                r = await c.post(path, json=body)
                return r.status_code, r.json() if r.content else None
        return asyncio.run_coroutine_threadsafe(ask(), where).result(timeout)

    place = Place.read(fixed, owner=os.getuid())
    services = []

    def service_for(place_id, owner):
        services.append(Service(place, tmp_path / "s", place_orders.Limits(), place_id=place_id, owner=owner,
                                verify=world.verify, tuiui=str(tuiui), launcher=launcher, scopes=lambda: ({}, True)))
        return services[-1]

    d = await world.device()
    line = Line(await world.set_up(), "0" * 64, 6974, "p1", world.uid)
    monkeypatch.setattr("tinyagentos.routes.session_places.WAIT_S", 0.0)
    loop = Loop(tmp_path / "s", service_for=service_for, read_line=lambda: line, post=post)
    await asyncio.to_thread(loop.turn)
    [service] = services

    async def turn():
        await asyncio.to_thread(loop.turn)
        for orders in (loop._ends, loop._others):
            await asyncio.to_thread(loop.carry_out, orders, 0)
        assert await asyncio.to_thread(loop.send_answers)

    async def result(r):
        assert r.status_code == 202, r.text
        await turn()
        return (await world.call(d, "GET", f"{ORDERS}/{r.json()['id']}")).json()

    try:
        assert (await result(await world.order(d, kind="folders", root="home", path="code")))["answer"]["folders"] == ["app"]
        assert (await result(await world.order(d, kind="tools")))["answer"]["tools"][0]["version"] == VERSION
        made = (await result(await world.order(d, kind="make-folder", root="home", path="code", name="fresh")))["answer"]
        assert made == {"path": "code/fresh", "trust": "new", "trusts": "code/fresh"}
        assert (await result(await world.start(d, path="code/fresh")))["state"] == "started"
        seen = (await result(await world.order(d, kind="folders", **FOLDER)))["answer"]
        assert seen["trust"] == "ask" and seen["trusts"] == "code/app"
        got = await result(await world.start(d, trust=True, trusts=seen["trusts"], pin=PIN))
        assert got["state"] == "started" and len(service.runs()) == 2
        await world.call(d, "POST", "/api/device/v1/session-ends", json={})
        await turn()
        assert service.runs() == [] and (await world.call(d, "GET", "/api/device/v1/session-places")).json()["sessions"] == []
    finally:
        from tinyagentos.coding_start.service import end_runs
        end_runs(service.runs(), grace_s=0.2)
