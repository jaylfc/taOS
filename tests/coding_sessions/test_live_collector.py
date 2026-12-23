"""Collector credential and sync route of the coding sessions live list."""
from __future__ import annotations

import json
import re
import sqlite3

import pytest

from .conftest import PLAIN, SYNC, bearer, delta, full, row

CREDS = "/api/coding-sessions/collector/credentials"


async def _rows(live, uid=None):
    device = await live.device(uid or live.admin_id)
    r = await live.get_list(device)
    assert r.status_code == 200, r.text
    return r.json()["sessions"]


@pytest.mark.asyncio
async def test_credential_is_shown_once_and_stored_hashed(live):
    made = await live.collector(live.admin, approve=False)
    assert made["credential"].startswith("taoscol_")
    assert made["status"] == "waiting_approval"
    listed = (await live.admin.get(CREDS)).json()["collectors"]
    assert [c["machine"] for c in listed] == ["workbench"]
    assert made["credential"] not in json.dumps(listed)
    db = sqlite3.connect(live.app.state.coding_live_store.db_path)
    try:
        dump = "\n".join(db.iterdump())
    finally:
        db.close()
    assert made["credential"] not in dump
    assert made["credential"].removeprefix("taoscol_") not in dump


@pytest.mark.asyncio
async def test_unapproved_machine_waits_and_stores_nothing(live, clock):
    made = await live.collector(live.admin, approve=False)
    r = await live.sync(made["credential"], full(row()))
    assert r.status_code == 403, r.text
    assert r.json()["error"] == "waiting_for_approval"
    assert await _rows(live) == []
    assert (await live.admin.get(CREDS)).json()["collectors"][0]["status"] == "waiting_approval"
    await live.admin.post(f"{CREDS}/{made['collector_id']}/approve")
    assert (await live.sync(made["credential"], full(row()))).status_code == 200
    assert (await live.admin.get(CREDS)).json()["collectors"][0]["status"] == "online"


@pytest.mark.asyncio
async def test_one_active_credential_per_machine_and_name_is_checked(live):
    await live.collector(live.admin)
    r = await live.admin.post(CREDS, json={"machine": "workbench"})
    assert r.status_code == 409, r.text
    for bad in ("", "a/b", "a\\b", "x" * 65, "\n"):
        r = await live.admin.post(CREDS, json={"machine": bad})
        assert r.status_code == 422, (bad, r.text)


@pytest.mark.asyncio
async def test_owner_routes_need_a_signed_in_person(live):
    """No bearer credential of any kind may create, list, approve or revoke."""
    made = await live.collector(live.admin, approve=False)
    device = await live.device(live.admin_id)
    auth = live.app.state.auth
    host = auth.get_local_token()
    agent = auth.mint_agent_local_token("helper")
    cid = made["collector_id"]
    calls = [
        ("GET", CREDS, None), ("POST", CREDS, {"machine": "other"}),
        ("POST", f"{CREDS}/{cid}/approve", None), ("DELETE", f"{CREDS}/{cid}", None),
    ]
    for token in (host, agent, device["scoped_token"], made["credential"], "junk"):
        for method, path, body in calls:
            async with live.anon() as c:
                r = await c.request(method, path, headers=bearer(token), json=body)
            assert r.status_code in (401, 403), (token[:8], method, path, r.status_code, r.text)
    listed = (await live.admin.get(CREDS)).json()["collectors"]
    assert [(c["machine"], c["status"]) for c in listed] == [("workbench", "waiting_approval")]


@pytest.mark.asyncio
async def test_other_people_and_admin_cannot_touch_a_collector(live):
    _, bob = live.person("bob")
    async with bob:
        made = await live.collector(bob, approve=False)
        cid = made["collector_id"]
        assert (await live.admin.get(CREDS)).json()["collectors"] == []
        assert (await live.admin.post(f"{CREDS}/{cid}/approve")).status_code == 404
        assert (await live.admin.delete(f"{CREDS}/{cid}")).status_code == 404
        assert (await bob.get(CREDS)).json()["collectors"][0]["status"] == "waiting_approval"


@pytest.mark.asyncio
async def test_collector_credential_is_refused_on_every_other_route(live):
    from tinyagentos.auth_middleware import _is_exempt

    made = await live.collector(live.admin)
    # Lifespan-owned; agent-token routes look the identity up in it.
    await live.app.state.agent_registry.init()
    checked = 0
    for route in live.app.routes:
        for method in sorted(getattr(route, "methods", None) or ()):
            path = re.sub(r"\{[^}]+\}", "x", route.path)
            if method in ("HEAD", "OPTIONS") or path == SYNC:
                continue
            # Exempt routes answer everybody, anonymous included; the
            # credential is checked there separately below. The shutdown
            # drain trusts a loopback peer, which the test transport is.
            if _is_exempt(method, path) or path == "/api/system/prepare-shutdown":
                continue
            async with live.anon() as c:
                r = await c.request(method, path, headers=bearer(made["credential"]))
                if r.status_code not in (401, 403, 404):
                    # A few routes check the body before the token: the
                    # credential must then count for exactly as much as junk.
                    junk = await c.request(method, path, headers=bearer("junk"))
                    assert r.status_code == junk.status_code >= 400, (method, path, r.status_code)
            checked += 1
    assert checked > 500
    # An exempt read that serves more to a known caller must see it as nobody.
    async with live.anon(PLAIN) as c:
        anon = await c.get("/api/cluster/workers")
        with_cred = await c.get("/api/cluster/workers", headers=bearer(made["credential"]))
    assert with_cred.status_code == anon.status_code
    assert with_cred.json() == anon.json()
    await live.app.state.agent_registry.close()


@pytest.mark.asyncio
async def test_sync_accepts_only_a_live_collector_credential(live):
    made = await live.collector(live.admin)
    device = await live.device(live.admin_id)
    host = live.app.state.auth.get_local_token()
    for token in (host, device["scoped_token"], "taoscol_wrong"):
        r = await live.sync(token, full(row()))
        assert r.status_code == 401, (token[:8], r.text)
    r = await live.admin.post(SYNC, json=full(row()))  # session cookie only
    assert r.status_code in (401, 403), r.text
    assert (await live.admin.delete(f"{CREDS}/{made['collector_id']}")).status_code == 200
    assert (await live.sync(made["credential"], full(row()))).status_code == 401


@pytest.mark.asyncio
async def test_revoke_removes_rows_at_once(live, clock):
    made = await live.collector(live.admin)
    await live.sync(made["credential"], full(row()))
    assert len(await _rows(live)) == 1
    await live.admin.delete(f"{CREDS}/{made['collector_id']}")
    assert await _rows(live) == []
    # The machine name is free again.
    await live.collector(live.admin)


@pytest.mark.asyncio
async def test_start_stop_and_restart_leave_no_double_and_no_leftover(live, clock):
    cred = (await live.collector(live.admin))["credential"]
    await live.sync(cred, full(row("1"), row("2", project="other")))
    first = {s["project"]: s["id"] for s in await _rows(live)}
    # full list again: same ids
    await live.sync(cred, full(row("1"), row("2", project="other")))
    assert {s["project"]: s["id"] for s in await _rows(live)} == first
    # app 2 stops
    r = await live.sync(cred, delta(gone=[{"instance": "main", "run": "run-a", "id": "2"}]))
    assert r.status_code == 200, r.text
    assert [s["id"] for s in await _rows(live)] == [first["myproject"]]
    # started again: a new app gets a new taOS id
    await live.sync(cred, delta(row("3", project="other")))
    again = {s["project"]: s["id"] for s in await _rows(live)}
    assert again["myproject"] == first["myproject"] and again["other"] != first["other"]
    # app server restart, seen in a delta: the old run leaves
    await live.sync(cred, delta(row("1", run="run-b")))
    rows = await _rows(live)
    assert len(rows) == 1 and rows[0]["id"] not in first.values()
    # an empty full list empties the machine
    await live.sync(cred, full())
    assert await _rows(live) == []


@pytest.mark.asyncio
async def test_offline_grey_back_without_doubles_then_removed(live, clock):
    cred = (await live.collector(live.admin))["credential"]
    assert (await live.sync(cred, delta(row()))).status_code == 409  # full list first
    await live.sync(cred, full(row()))
    before = await _rows(live)
    clock.t += 60
    assert [s["online"] for s in await _rows(live)] == [True]
    clock.t += 1
    greyed = await _rows(live)
    assert [(s["id"], s["online"]) for s in greyed] == [(before[0]["id"], False)]
    r = await live.sync(cred, delta())
    assert r.status_code == 409 and r.json()["error"] == "full_list_required"
    assert [s["online"] for s in await _rows(live)] == [False]
    await live.sync(cred, full(row()))
    assert await _rows(live) == before
    clock.t += 24 * 3600 + 1
    assert await _rows(live) == []
    # Reading only hides them; a sync, here another machine's, deletes them.
    other = (await live.collector(live.admin, "second"))["credential"]
    assert (await live.sync(other, full())).status_code == 200
    db = sqlite3.connect(live.app.state.coding_live_store.db_path)
    try:
        assert db.execute("SELECT COUNT(*) FROM coding_live_sessions").fetchone()[0] == 0
    finally:
        db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["bytes", "count", "total"])
async def test_over_the_limits_is_refused_and_old_rows_go_grey(live, clock, case):
    cred = (await live.collector(live.admin))["credential"]
    start = [row(str(i)) for i in range(200 if case == "total" else 2)]
    assert (await live.sync(cred, full(*start))).status_code == 200
    if case == "bytes":
        async with live.anon() as c:
            r = await c.post(SYNC, content=b" " * (256 * 1024 + 1), headers=bearer(cred))
    elif case == "count":
        r = await live.sync(cred, full(*[row(str(i)) for i in range(201)]))
    else:
        r = await live.sync(cred, delta(row("one-more")))
    assert r.status_code == 413, r.text
    assert r.json()["error"] == ("payload_too_large" if case == "bytes" else "too_many_sessions")
    rows = await _rows(live)
    assert len(rows) == len(start)  # never silently shortened
    assert not any(s["online"] for s in rows)
    assert (await live.sync(cred, delta())).status_code == 409


@pytest.mark.asyncio
async def test_owner_and_machine_come_from_the_credential(live, clock):
    bob_id, bob = live.person("bob")
    async with bob:
        cred = (await live.collector(bob, machine="bobs-box"))["credential"]
    for extra in ({"user_id": live.admin_id}, {"machine": "spoofed"}):
        r = await live.sync(cred, {**full(row()), **extra})
        assert r.status_code == 422, r.text
        r = await live.sync(cred, full(row(**extra)))
        assert r.status_code == 422, r.text
    assert (await live.sync(cred, full(row()))).status_code == 200
    assert await _rows(live) == []
    assert [s["machine"] for s in await _rows(live, bob_id)] == ["bobs-box"]


@pytest.mark.asyncio
async def test_states_and_times_are_cleaned(live, clock):
    cred = (await live.collector(live.admin))["credential"]
    r = await live.sync(cred, full(
        row("1", state="paused", project=None, state_since=None),
        row("2", state="dancing", state_since="2099-01-01T00:00:00Z"),
        row("3", state="waiting", state_since="2026-12-22T11:00:00+01:00"),
    ))
    assert r.status_code == 200, r.text
    rows = {s["state"]: s for s in await _rows(live)}
    assert set(rows) == {"paused", "unknown", "waiting"}
    assert rows["paused"]["project"] is None and rows["paused"]["state_since"] is None
    assert rows["unknown"]["state_since"] == "2027-01-15T08:00:00Z"  # cut to the controller's now
    assert rows["waiting"]["state_since"] == "2026-12-22T10:00:00Z"
    clock.t += 10
    await live.sync(cred, full(row("2", state="dancing", state_since="2099-01-01T00:00:00Z")))
    assert (await _rows(live))[0]["state_since"] == "2027-01-15T08:00:00Z"  # does not creep


@pytest.mark.asyncio
@pytest.mark.parametrize("field,value", [
    ("project", "/srv/sentinel-user/secret"), ("project", "C:\\Users\\sentinel-user"),
    ("project", ".."), ("project", "~"), ("project", "sentinel\ncommand"),
    ("tool", "claude --sentinel-arg"), ("tool", None), ("instance", "/run/sentinel-user/sock"),
    ("run", "sentinel run"), ("id", "../sentinel"), ("cwd", "/srv/sentinel-user"),
    ("command", "sentinel --flag"), ("user", "sentinel-user"), ("args", ["sentinel"]),
    ("state_since", "sentinel"), ("state_since", "2026-12-22T10:00:00"),
    ("state_since", 1e300), ("state", ["sentinel"]), ("state_since", 1798000000000),
    ("state_since", False), ("tool_pid", "sentinel"), ("tool_pid", -1), ("tool_pid", True),
    ("tool_started", "sentinel"), ("tool_started", -5),
])
async def test_paths_users_and_commands_are_never_accepted(live, clock, field, value):
    cred = (await live.collector(live.admin))["credential"]
    r = await live.sync(cred, full(row(**{field: value})))
    assert r.status_code == 422, r.text
    assert "sentinel" not in r.text
    assert await _rows(live) == []
    db = sqlite3.connect(live.app.state.coding_live_store.db_path)
    try:
        assert "sentinel" not in "\n".join(db.iterdump())
    finally:
        db.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", [b"", b"[]", b"{", b'{"full": "yes", "sessions": []}',
                                 b'{"full": true, "sessions": [1]}',
                                 b'{"full": true, "sessions": [], "gone": [{"id": "1"}]}'])
async def test_malformed_messages_are_refused(live, raw):
    cred = (await live.collector(live.admin))["credential"]
    async with live.anon() as c:
        r = await c.post(SYNC, content=raw, headers=bearer(cred))
    assert r.status_code == 422, r.text


@pytest.mark.asyncio
async def test_tuiui_words_are_understood(live, clock):
    cred = (await live.collector(live.admin))["credential"]
    r = await live.sync(cred, full(row(state="blocked", state_since=0)))
    assert r.status_code == 200, r.text
    got = (await _rows(live))[0]
    assert (got["state"], got["state_since"]) == ("waiting", None)


@pytest.mark.asyncio
async def test_a_second_tool_in_the_same_shell_keeps_one_row(live, clock):
    cred = (await live.collector(live.admin))["credential"]
    late = "2099-01-01T00:00:00Z"  # a skewed machine: cut to the controller's now
    await live.sync(cred, full(row(tool_pid=100, tool_started=1000, state_since=late)))
    first = (await _rows(live))[0]
    clock.t += 10
    await live.sync(cred, delta(row(tool_pid=200, tool_started=2000.5, state_since=late)))
    rows = await _rows(live)
    assert [r["id"] for r in rows] == [first["id"]]
    assert rows[0]["state_since"] > first["state_since"]  # the new run starts its own clock
    assert "tool_pid" not in rows[0] and "tool_started" not in rows[0]
    db = sqlite3.connect(live.app.state.coding_live_store.db_path)
    try:
        kept = db.execute("SELECT tool_pid, tool_started FROM coding_live_sessions").fetchall()
    finally:
        db.close()
    assert kept == [(200, 2000.5)]
