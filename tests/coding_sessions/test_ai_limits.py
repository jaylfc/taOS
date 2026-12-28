"""AI limits through the real sync route: the field, the switch, who sees what,
what is removed, and an install that was there before."""
from __future__ import annotations

import json
import sqlite3

import pytest
from httpx import AsyncClient

from .ai_limits_rig import DAY, HOUR, LIMITS, SWITCH, entry, plans, send, switch, win, with_limits
from .conftest import SYNC, bearer, full, row

pytestmark = pytest.mark.asyncio

_BEFORE = ["activity", "answers"]


def _good(clock, used=10):
    return entry(win("week", used, clock.t + 3 * DAY))


def _stored(live) -> int:
    path = live.app.state.coding_live_store.db_path
    with sqlite3.connect(path) as db:
        return db.execute("SELECT COUNT(*) FROM coding_live_limits").fetchone()[0]


async def test_an_old_collector_is_answered_as_before(live, clock):
    made = await live.collector(live.admin)
    r = await live.sync(made["credential"], full(row()))
    assert r.json() == {"ok": True, "sessions": 1, "takes": _BEFORE}
    await switch(live.admin)
    r = await live.sync(made["credential"], full(row()))
    assert r.json() == {"ok": True, "sessions": 1, "takes": [*_BEFORE, "limits"]}
    assert await plans(live.admin) == []


async def test_while_off_limits_are_ignored_and_nothing_is_stored(live, clock):
    made = await live.collector(live.admin)
    answer = await send(live, made, _good(clock), rows=[row()])
    assert answer == {"ok": True, "sessions": 1, "takes": _BEFORE}
    assert _stored(live) == 0
    assert (await live.admin.get(LIMITS)).json() == {"on": False, "plans": []}
    await switch(live.admin)
    assert (await live.admin.get(LIMITS)).json() == {"on": True, "plans": []}  # nothing kept back


async def test_one_plan_as_it_is_shown(live, clock):
    made = await live.collector(live.admin)
    await switch(live.admin)
    week, five = clock.t + 3 * DAY, clock.t + HOUR
    await send(live, made, entry(win("week", 37, week), win("5h", 12, five)))
    assert await plans(live.admin) == [{
        "tool": "claude", "bucket": "main", "name": "Claude", "left_percent": 63,
        "window": "week", "resets_at": int(week), "seen_at": int(clock.t),
        "windows": [{"kind": "5h", "left_percent": 88, "resets_at": int(five)},
                    {"kind": "week", "left_percent": 63, "resets_at": int(week)}],
    }]


async def test_int_and_float_and_held_to_the_scale(live, clock):
    made = await live.collector(live.admin)
    await switch(live.admin)
    reset = clock.t + DAY
    await send(live, made,
               entry(win("week", -5, int(reset)), win("5h", 140, float(reset) + 0.5)),
               entry(win("week", 36.4, reset), tool="codex"))
    claude, codex = await plans(live.admin)
    assert [w["left_percent"] for w in claude["windows"]] == [0, 100]
    assert codex["left_percent"] == 63  # 63.6 is rounded down


@pytest.mark.parametrize("bad", [
    entry(win("week", True, 1_800_100_000)),
    entry(win("week", "40", 1_800_100_000)),
    entry(win("week", None, 1_800_100_000)),
    entry(win("week", 10**400, 1_800_100_000)),
    entry(win("week", 10, "1800100000")),
    entry(win("week", 10, True)),
    entry(win("week", 10, -1)),
    entry(win("week", 10, 10**400)),
    entry(win("week", 10, 1_800_000_000 + 9 * DAY)),
    entry(win("month", 10, 1_800_100_000)),
    entry(win(["week"], 10, 1_800_100_000)),
    entry(win("week", 10, 1_800_100_000), tool="gpt"),
    entry(win("week", 10, 1_800_100_000), tool=["claude"]),
    entry(win("week", 10, 1_800_100_000), bucket={"a": 1}),
    entry(win("week", 10, 1_800_100_000), bucket="third"),
    {"tool": "claude", "bucket": "main", "windows": {"kind": "week"}},
    {"tool": "claude", "bucket": "main", "windows": [None, 3, "week"]},
    None, 3, "claude", [],
])
async def test_a_bad_entry_is_dropped_alone(live, clock, bad):
    made = await live.collector(live.admin)
    await switch(live.admin)
    answer = await send(live, made, bad, entry(win("week", 1, clock.t + DAY), tool="codex"),
                        rows=[row()])
    assert answer["sessions"] == 1
    assert [p["tool"] for p in await plans(live.admin)] == ["codex"]


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999"])
async def test_a_number_that_is_none_is_dropped_alone(live, clock, number):
    made = await live.collector(live.admin)
    await switch(live.admin)
    body = json.dumps(with_limits(
        entry(win("week", "HERE", clock.t + DAY)),
        entry(win("week", 1, "HERE"), bucket="other"),
        entry(win("week", 1, clock.t + DAY), tool="codex"), rows=[row()]))
    async with live.anon() as c:
        r = await c.post(SYNC, content=body.replace('"HERE"', number),
                         headers={**bearer(made["credential"]), "Content-Type": "application/json"})
    assert r.status_code == 200, r.text
    assert r.json()["sessions"] == 1
    assert [p["tool"] for p in await plans(live.admin)] == ["codex"]


@pytest.mark.parametrize("bad", [None, "no", 3, True, {"tool": "claude"}])
async def test_a_field_that_is_no_list_never_refuses(live, clock, bad):
    made = await live.collector(live.admin)
    await switch(live.admin)
    await send(live, made, _good(clock))
    r = await live.sync(made["credential"], {**full(row()), "limits": bad})
    assert r.status_code == 200, r.text
    assert len(await plans(live.admin)) == 1  # and takes nothing away


async def test_an_empty_list_is_taken_and_takes_nothing_away(live, clock):
    made = await live.collector(live.admin)
    await switch(live.admin)
    await send(live, made, _good(clock))
    await send(live, made)
    assert len(await plans(live.admin)) == 1


async def test_only_sixteen_entries_and_one_window_of_a_kind(live, clock):
    made = await live.collector(live.admin)
    await switch(live.admin)
    reset = clock.t + DAY
    await send(live, made, entry(win("week", 20, reset), win("week", 90, reset)),
               *([None] * 15), entry(win("week", 1, reset), tool="codex"))
    assert [(p["tool"], p["left_percent"]) for p in await plans(live.admin)] == [("claude", 80)]


async def test_two_people_see_their_own_only(live, clock):
    _, other = live.person("mallory")
    mine = await live.collector(live.admin, "workbench")
    theirs = await live.collector(other, "laptop")
    await switch(live.admin)
    await switch(other)
    await send(live, mine, _good(clock, 10))
    await send(live, theirs, _good(clock, 70))
    assert [p["left_percent"] for p in await plans(live.admin)] == [90]  # an admin neither
    assert [p["left_percent"] for p in await plans(other)] == [30]
    await switch(other, False)
    assert [p["left_percent"] for p in await plans(live.admin)] == [90]


async def test_who_may_ask_and_who_may_switch(live, clock):
    registry = live.app.state.agent_registry
    if registry._db is None:
        await registry.init()
    agent = (await registry.register(framework="claude", display_name="ann", handle="@ann",
                                     user_id=live.admin_id, origin="taos-internal"))["canonical_id"]
    live.app.state.config.agents.append({"name": "ann", "registry_canonical_id": agent})
    token = live.app.state.auth.mint_agent_local_token("ann", agent)
    async with live.anon() as c:
        assert (await c.get(LIMITS)).status_code == 401
        assert (await c.get(LIMITS, headers=bearer(token))).status_code == 403
        assert (await c.put(SWITCH, json={"on": True}, headers=bearer(token))).status_code == 403
        local = bearer(live.app.state.auth.get_local_token())
        assert (await c.put(SWITCH, json={"on": True}, headers=local)).status_code == 403
    cookies = {"taos_session": live.app.state.auth.create_session(user_id=live.admin_id)}
    async with AsyncClient(transport=live.admin._transport, base_url="http://testserver:6969",
                           cookies=cookies) as no_csrf:
        assert (await no_csrf.put(SWITCH, json={"on": True})).status_code == 403
    for body in ({"on": "yes"}, {"on": 1}, {}, {"on": True, "user_id": "x"}):
        assert (await live.admin.put(SWITCH, json=body)).status_code == 422, body
    assert (await live.admin.get(LIMITS)).json()["on"] is False


async def test_a_removed_machine_takes_its_readings_along(live, clock):
    one = await live.collector(live.admin, "workbench")
    two = await live.collector(live.admin, "laptop")
    await switch(live.admin)
    await send(live, one, _good(clock, 10))
    await send(live, two, entry(win("week", 50, clock.t + 5 * DAY)))
    assert len(await plans(live.admin)) == 2
    r = await live.admin.delete(f"/api/coding-sessions/collector/credentials/{one['collector_id']}")
    assert r.status_code == 200, r.text
    assert [p["left_percent"] for p in await plans(live.admin)] == [50]
    assert _stored(live) == 1


async def test_switched_off_removes_the_readings(live, clock):
    made = await live.collector(live.admin)
    await switch(live.admin)
    await send(live, made, _good(clock))
    await switch(live.admin, False)
    assert _stored(live) == 0
    answer = await send(live, made, _good(clock))
    assert answer["takes"] == _BEFORE
    assert _stored(live) == 0


async def test_a_removed_person_keeps_nothing(live, clock):
    uid, person = live.person("mallory")
    made = await live.collector(person)
    await switch(person)
    await send(live, made, _good(clock))
    r = await live.admin.delete("/auth/users/mallory")
    assert r.status_code == 200, r.text
    assert _stored(live) == 0
    with sqlite3.connect(live.app.state.coding_live_store.db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM coding_live_limits_on").fetchone()[0] == 0


async def test_a_session_that_ends_keeps_its_reading(live, clock):
    made = await live.collector(live.admin)
    await switch(live.admin)
    await send(live, made, _good(clock), rows=[row()])
    await live.sync(made["credential"], full())
    clock.t += 2 * DAY  # the list is forgotten after one
    await live.sync(made["credential"], full())
    assert len(await plans(live.admin)) == 1


async def test_readings_go_eight_days_after_their_reset(live, clock):
    made = await live.collector(live.admin)
    await switch(live.admin)
    await send(live, made, entry(win("week", 1, clock.t + DAY)))
    clock.t += 9 * DAY - 1
    await live.sync(made["credential"], full())
    assert _stored(live) == 1
    clock.t += 2
    await live.sync(made["credential"], full())
    assert _stored(live) == 0


async def test_a_database_from_before_gains_the_tables(live, clock, tmp_path, monkeypatch):
    from tinyagentos.coding_live import store as live_store
    from tinyagentos.coding_live.agent_links import LINKS_SCHEMA
    from tinyagentos.coding_live.requests import SCHEMA as REQUESTS_SCHEMA

    path = tmp_path / "before" / "coding_sessions.db"
    path.parent.mkdir()
    credential = live_store.CREDENTIAL_PREFIX + "from-before"
    with sqlite3.connect(path) as db:  # the tables as an install of today has them
        db.executescript(live_store._SCHEMA + REQUESTS_SCHEMA + LINKS_SCHEMA)
        db.execute(
            "INSERT INTO coding_live_collectors (collector_id, user_id, machine, token_hash, "
            "created_at, approved_at) VALUES ('c1', ?, 'workbench', ?, ?, ?)",
            (live.admin_id, live_store._hash(credential), clock.t, clock.t))
    old = live.app.state.coding_live_store
    new = live_store.CodingLiveStore(path)
    await new.init()
    monkeypatch.setattr(live.app.state, "coding_live_store", new)
    try:
        await switch(live.admin)
        answer = await send(live, {"credential": credential}, _good(clock), rows=[row()])
        assert answer["sessions"] == 1
        assert len(await plans(live.admin)) == 1
    finally:
        await new.close()
        monkeypatch.setattr(live.app.state, "coding_live_store", old)
