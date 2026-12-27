"""Every model that was used, who used it, and when it was switched off.

A use is noted where the answer comes from: the LLM gateway (under the agent's
name), a coding session (under its linked agent, or with none), and a code
review step. This file drives all of those the real way and reads what the
owner's device gets of the feed.
"""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.activity.answers import record_answers
from tinyagentos.activity.feed import ANSWER, EXCHANGE, ActivityFeed, note
from tinyagentos.activity.models import PREFIX
from tinyagentos.activity.model_switches import note_use, set_off, uses
from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.coding_live.wire import Row, parse
LIST = "/api/activity/model-switches"

REVIEW = "/api/activity/reviews"
DEVICE = "/api/device/v1/activity"


def _state(store, config=None, feed=None):
    return SimpleNamespace(
        activity_feed=feed or ActivityFeed(),
        agent_registry=store,
        coding_live_store=None,
        config=config,
        auth=SimpleNamespace(list_users=lambda: []),
        _background_tasks=set(),
    )


async def _agent(store, name, user_id):
    rec = await store.register(framework="claude-code", display_name=name, user_id=user_id,
                              origin="external-selfjoin", handle="@" + name.lower())
    if rec["status"] != "active":
        await store.set_status(rec["canonical_id"], "active")
    return rec["canonical_id"]


def _feed(app):
    from tinyagentos.activity.feed import ActivityFeed

    if getattr(app.state, "activity_feed", None) is None:
        app.state.activity_feed = ActivityFeed()
    return app.state.activity_feed


def _me(app):
    me = app.state.auth.find_user("admin")
    if me is None:
        app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
        me = app.state.auth.find_user("admin")
    return me["id"]


def _models(data):
    return {m["model"]: m for m in data["models"]}


def _entry(name, user_id, cid):
    return {"name": name, "user_id": user_id, "registry_canonical_id": cid}


def _tasks(state):
    return asyncio.gather(*list(state._background_tasks))


async def _coding(app):
    if app.state.coding_live_store._db is None:
        await app.state.coding_live_store.init()
    return app.state.coding_live_store


async def _collector(store, user_id, machine, link=None):
    made = await store.create_collector(user_id, machine)
    assert made is not None
    await store.approve(user_id, made["collector_id"])
    if link is not None:
        await store.set_agent_link(user_id, link, container_id="", machine=machine, by_owner=True)
    return made


def _clock(monkeypatch):
    """The clock of model_switches, for the test to move on."""
    from tinyagentos.activity import model_switches

    clock = SimpleNamespace(now=time.time())
    monkeypatch.setattr(model_switches, "time", SimpleNamespace(time=lambda: clock.now))
    return clock


@pytest.mark.asyncio
async def test_deployed_agent_is_noted_under_its_name(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    note(app.state, ANSWER, "Ann", "model:m1", "claude")
    await _tasks(app.state)
    models = _models((await client.get(LIST)).json())
    assert models["m1"]["agents"] == ["Ann"]


@pytest.mark.asyncio
async def test_non_agent_principals_nothing(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    for principal in (f"user:{me}", "node:n1", "local"):
        note(app.state, ANSWER, principal, "model:m2", "claude")
    await _tasks(app.state)
    assert "m2" not in _models((await client.get(LIST)).json())


@pytest.mark.asyncio
async def test_answers_session_with_agent_lists_the_model_with_that_agent(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    collector = await _collector(await _coding(app), me, "box", link=ann)
    row = Row(instance="i", run="r", id="s1", tool="claude", project="p", state="working",
              answers=[{"model": "m1", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}])
    payload = {"full": True, "sessions": [{
        "instance": row.instance, "run": row.run, "id": row.id, "tool": row.tool,
        "project": row.project, "state": row.state,
        "answers": [{"model": m, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))}
                    for m, at in row.answers],
    }], "gone": []}
    message = parse(json.dumps(payload).encode())
    await (await _coding(app)).apply(collector["collector_id"], message)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    models = _models((await client.get(LIST)).json())
    assert models["m1"]["agents"] == ["Ann"]


@pytest.mark.asyncio
async def test_answers_session_without_agent_lists_the_model_with_no_agents(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    collector = await _collector(await _coding(app), me, "box")
    row = Row(instance="i", run="r", id="s1", tool="claude", project="p", state="working",
              answers=[{"model": "m1", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}])
    payload = {"full": True, "sessions": [{
        "instance": row.instance, "run": row.run, "id": row.id, "tool": row.tool,
        "project": row.project, "state": row.state,
        "answers": [{"model": m, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))}
                    for m, at in row.answers],
    }], "gone": []}
    message = parse(json.dumps(payload).encode())
    await (await _coding(app)).apply(collector["collector_id"], message)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    models = _models((await client.get(LIST)).json())
    assert models["m1"]["agents"] == []


@pytest.mark.asyncio
async def test_review_model_step_lists_its_model(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    await _coding(app)
    ann = await _agent(store, "Ann", me)
    db = store._db
    await db.execute("UPDATE agent_registry SET activity_shown = 1 WHERE canonical_id = ?", (ann,))
    await db.commit()
    await set_off(app.state.agent_registry, me, "model:m1", True)
    token = mint_registry_token(ann, app.state.agent_registry_keypair[0])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post(REVIEW, json={"step": "model_asked", "model": "model:m1"},
                         headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 204
    await _tasks(app.state)
    models = _models((await client.get(LIST)).json())
    assert models["m1"]["agents"] == ["Ann"]


@pytest.mark.asyncio
async def test_registry_only_principal_is_noted_under_its_owners_row(app, client):
    """A principal not in config.agents but a registry row resolves via get()."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    # not in config.agents: the name is the principal itself, resolved by get()
    note(app.state, ANSWER, ann, "model:m1", "claude")
    await _tasks(app.state)
    models = _models((await client.get(LIST)).json())
    assert models["m1"]["agents"] == ["Ann"]


@pytest.mark.asyncio
async def test_principal_unknown_everywhere_is_nothing(app, client):
    """Neither config.agents nor the registry knows the principal: no row."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    note(app.state, ANSWER, "ghost-agent", "model:m2", "claude")
    await _tasks(app.state)
    models = _models((await client.get(LIST)).json())
    assert "m2" not in models


@pytest.mark.asyncio
async def test_one_write_per_minute_per_pair(app, client, monkeypatch):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    from tinyagentos.activity import model_switches
    writes = []
    orig = model_switches._use

    async def counting(state, store, owner, cid, model, now, route=""):
        writes.append((owner, model, cid))
        return await orig(state, store, owner, cid, model, now, route)

    monkeypatch.setattr(model_switches, "_use", counting)
    clock = _clock(monkeypatch)
    from tinyagentos.activity.model_switches import note as note_use
    note_use(app.state, ANSWER, "Ann", "model:m1", "claude")
    await _tasks(app.state)
    clock.now += 30
    note_use(app.state, ANSWER, "Ann", "model:m1", "claude")
    await _tasks(app.state)
    assert len(writes) == 1
    clock.now += 31
    note_use(app.state, ANSWER, "Ann", "model:m1", "claude")
    await _tasks(app.state)
    assert len(writes) == 2


@pytest.mark.asyncio
async def test_failing_write_still_answers_and_records(app, client, monkeypatch):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    await _coding(app)
    ann = await _agent(store, "Ann", me)
    db = store._db
    await db.execute("UPDATE agent_registry SET activity_shown = 1 WHERE canonical_id = ?", (ann,))
    await db.commit()
    await set_off(app.state.agent_registry, me, "model:m1", True)
    import sqlite3
    from tinyagentos.activity import model_switches
    async def boom(*args, **kwargs):
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(model_switches, "_use", boom)
    token = mint_registry_token(ann, app.state.agent_registry_keypair[0])
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post(REVIEW, json={"step": "model_asked", "model": "model:m1"},
                         headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 204
    # the review pulse is still in the feed for the owner's device
    device = await app.state.device_store.register(user_id=me, platform="ios")
    await app.state.device_store.set_scopes(device["device_id"], ["agents:read", "activity:read"])
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    data = (await client.get(DEVICE, params={"boot": app.state.activity_feed.boot, "after": "0"},
                          headers={"Authorization": f"Bearer {device['scoped_token']}"})).json()
    assert any(p["kind"] == "request" and (p.get("via") == "model:m1" or p.get("to") == "model:m1")
               for p in data["pulses"])


@pytest.mark.asyncio
async def test_off_with_a_real_put_hides_the_node_and_pulses(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    await note_use(app.state, me, ann, "model:m1")
    feed = app.state.activity_feed
    now = time.time()
    feed.record(EXCHANGE, "session:s1", PREFIX + "model:m1", at=now, owner=me)

    device = await app.state.device_store.register(user_id=me, platform="ios")
    await app.state.device_store.set_scopes(device["device_id"],
                                            ["agents:read", "activity:read", "sessions:read"])

    boot = feed.boot

    async def news():
        r = await client.get(DEVICE, params={"boot": boot, "after": "0"},
                             headers={"Authorization": f"Bearer {device['scoped_token']}"})
        assert r.status_code == 200
        return r.json()

    data = await news()
    assert any(n["id"] == PREFIX + "model:m1" for n in data["nodes"])
    assert any(p["via"] == PREFIX + "model:m1" for p in data["pulses"])

    assert (await client.put(f"{LIST}/model:m1", json={"shown": False})).status_code == 200
    data = await news()
    assert not any(n["id"] == PREFIX + "model:m1" for n in data["nodes"])
    assert not any(p.get("via") == PREFIX + "model:m1" for p in data["pulses"])
    assert not any(p.get("from") == PREFIX + "model:m1" for p in data["pulses"])
    assert not any(p.get("to") == PREFIX + "model:m1" for p in data["pulses"])

    assert (await client.put(f"{LIST}/model:m1", json={"shown": True})).status_code == 200
    data = await news()
    assert any(n["id"] == PREFIX + "model:m1" for n in data["nodes"])


@pytest.mark.asyncio
async def test_registry_export_holds_nothing_of_the_tables(app):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    await _agent(store, "Ann", me)
    from tinyagentos.backup_export import build_export_bundle

    bundle = await build_export_bundle(
        config=app.state.config, agent_registry=app.state.agent_registry)
    text = str(bundle)
    assert "activity_model_shown" not in text
    assert "activity_model_use" not in text
    assert "activity_model_use_route" not in text


@pytest.mark.asyncio
async def test_two_versions_of_a_model_have_different_names(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    await note_use(app.state, me, ann, "claude-opus-4-5")
    await note_use(app.state, me, ann, "claude-opus-4-6")
    data = (await client.get(LIST)).json()
    models = {m["model"]: m for m in data["models"]}
    assert models["claude-opus-4-5"]["name"] != models["claude-opus-4-6"]["name"]
    r = await client.put(f"{LIST}/claude-opus-4-5", json={"shown": True})
    assert r.status_code == 200
    assert r.json()["name"] == models["claude-opus-4-5"]["name"]

@pytest.mark.asyncio
async def test_the_minute_goes_by_our_clock_and_a_late_answer_turns_nothing_back(app, monkeypatch):
    """Answers of another machine carry their own times: they neither open the
    minute early nor make the last use older than it is."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    _feed(app)
    clock = _clock(monkeypatch)
    start = clock.now

    async def last(at):
        await note_use(app.state, "u1", "ann", "m1", at)
        await _tasks(app.state)
        return (await uses(store, "u1", "m1"))[0][3]

    assert await last(start - 300) == start - 300
    assert await last(start) == start - 300  # five minutes later by its own time, the same moment by ours
    clock.now += 61
    assert await last(start) == start
    clock.now += 61
    assert await last(start - 200) == start


@pytest.mark.asyncio
async def test_a_change_of_model_within_the_minute_goes_through(app, client, monkeypatch):
    """16786 point 2: A then B then A inside one minute on one route. The second A
    is a CHANGE (the remembered model is B), so it goes through and becomes the
    newest; on the old code the second A was throttled and B stayed newest."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    from tinyagentos.activity.model_switches import note as note_gw
    clock = _clock(monkeypatch)
    base = clock.now
    note_gw(app.state, ANSWER, "Ann", "model:a", "claude")
    await _tasks(app.state)
    clock.now = base + 10
    note_gw(app.state, ANSWER, "Ann", "model:b", "claude")
    await _tasks(app.state)
    clock.now = base + 20
    note_gw(app.state, ANSWER, "Ann", "model:a", "claude")
    await _tasks(app.state)
    rows = {m: t for m, _c, _r, t in await uses(store, me)}
    assert rows.get("a") == base + 20, (
        f"the second A (a change of model) was throttled: {rows}")
    assert rows.get("b") == base + 10, f"B was not recorded: {rows}"


@pytest.mark.asyncio
async def test_a_failed_write_frees_the_minute_and_the_remembered_model(app, client, monkeypatch):
    """16786 point 2: a failed write frees its minute AND the remembered model, so
    the next use of the same model is tried again at once."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    from tinyagentos.activity.model_switches import note as note_gw
    import sqlite3
    orig = store._db.execute
    failed = {"n": 0}

    async def flaky(sql, *a, **k):
        if "INSERT INTO activity_model_use_route" in str(sql) and failed["n"] == 0:
            failed["n"] += 1
            raise sqlite3.OperationalError("disk full")
        return await orig(sql, *a, **k)

    monkeypatch.setattr(store._db, "execute", flaky)
    note_gw(app.state, ANSWER, "Ann", "model:m1", "claude")
    await _tasks(app.state)
    assert await uses(store, me) == [], "the failed write stored a row"
    # the minute and the remembered model are free: the same model is tried again
    note_gw(app.state, ANSWER, "Ann", "model:m1", "claude")
    await _tasks(app.state)
    assert len(await uses(store, me)) == 1, "the minute was not freed after a failed write"


@pytest.mark.asyncio
async def test_first_report_keeps_the_newest_of_two_old_answers(app, client):
    """16786 point 3: the clamp to now-20 gave two old answers the same time and
    uses() picked by chance. a-old at now-120 and z-current at now-60: the newest
    (z-current) must be stored with a strictly newer time, so rule (b) keeps it."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    collector = await _collector(await _coding(app), me, "box", link=ann)
    now = time.time()

    def iso(t):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

    message = parse(json.dumps({"full": True, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": "s1", "tool": "claude", "project": "p", "state": "working",
         "answers": [{"model": "a-old", "at": iso(now - 120)}, {"model": "z-current", "at": iso(now - 60)}]}]}).encode())
    await (await _coding(app)).apply(collector["collector_id"], message)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    rows = {m: t for m, _c, _r, t in await uses(store, me)}
    assert rows.get("a-old") is not None and rows.get("z-current") is not None, f"answers not recorded: {rows}"
    assert rows["z-current"] > rows["a-old"], (
        f"the two old answers were stored with the same time (the clamp tied them): {rows}")


@pytest.mark.asyncio
async def test_a_model_answered_twice_in_a_first_report_keeps_its_newer_time(app, client):
    """16881 MUST: a first report with the same model twice (a at now-180, b at
    now-120, a again at now-60). The loop walks newest to oldest, so without the
    fix the OLDER 'a' (now-180) overwrites its newer one and 'a' lands behind 'b'.
    A model answered several times must keep its NEWEST time, so 'a' is strictly
    newer than 'b'."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    collector = await _collector(await _coding(app), me, "box", link=ann)
    now = time.time()

    def iso(t):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

    message = parse(json.dumps({"full": True, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": "s1", "tool": "claude", "project": "p", "state": "working",
         "answers": [{"model": "a", "at": iso(now - 180)}, {"model": "b", "at": iso(now - 120)},
                     {"model": "a", "at": iso(now - 60)}]}]}).encode())
    await (await _coding(app)).apply(collector["collector_id"], message)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    rows = {m: t for m, _c, _r, t in await uses(store, me)}
    assert rows.get("a") is not None and rows.get("b") is not None, f"answers not recorded: {rows}"
    assert rows["a"] > rows["b"], (
        f"a model answered twice kept its older time, so it lost to a newer model: {rows}")


@pytest.mark.asyncio
async def test_a_repeated_model_does_not_tie_the_answers_around_it(app, client):
    """c, a, b, a, oldest first: b is newer than c and stays so, although the older
    a between them is skipped."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    collector = await _collector(await _coding(app), me, "box", link=ann)
    now = time.time()
    answers = [{"model": m, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - ago))}
               for m, ago in (("c", 200), ("a", 180), ("b", 120), ("a", 60))]
    message = parse(json.dumps({"full": True, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": "s1", "tool": "claude", "project": "p", "state": "working",
         "answers": answers}]}).encode())
    await (await _coding(app)).apply(collector["collector_id"], message)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    rows = {m: t for m, _c, _r, t in await uses(store, me)}
    assert rows["a"] > rows["b"] > rows["c"], rows


@pytest.mark.asyncio
async def test_a_model_answered_twice_in_a_later_report_keeps_its_newer_time(app, client):
    """16881 MUST, later report (before is not None): the fresh window of a later
    report can hold the SAME model at two times. Walked newest to oldest, the older
    one would overwrite the newer without the fix, so the model would land at its
    older time. Here 'a' is re-reported at now-60 and now-30 and 'b' at now-90; 'a'
    must keep its NEWER (now-30) time, strictly ahead of 'b'."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    collector = await _collector(await _coding(app), me, "box", link=ann)
    coding = await _coding(app)
    now = time.time()

    def iso(t):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

    # First report establishes the session with an old 'a' so the next report is a
    # later one (before is not None).
    first = parse(json.dumps({"full": True, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": "s1", "tool": "claude", "project": "p", "state": "working",
         "answers": [{"model": "a", "at": iso(now - 200)}]}]}).encode())
    await coding.apply(collector["collector_id"], first)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, first)
    await _tasks(app.state)
    # Later report: 'a' re-reported at two newer times, 'b' older than both.
    later = parse(json.dumps({"full": False, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": "s1", "tool": "claude", "project": "p", "state": "working",
         "answers": [{"model": "a", "at": iso(now - 60)}, {"model": "a", "at": iso(now - 30)},
                     {"model": "b", "at": iso(now - 90)}]}]}).encode())
    await coding.apply(collector["collector_id"], later)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, later)
    await _tasks(app.state)
    rows = {m: t for m, _c, _r, t in await uses(store, me)}
    assert all(rows.get(m) is not None for m in ("a", "b")), f"answers not recorded: {rows}"
    assert rows["a"] > rows["b"], (
        f"a later report overwrote the newer 'a' with an older time, so it lost to 'b': {rows}")


@pytest.mark.asyncio
async def test_an_answer_ten_seconds_old_is_stored_within_a_second_of_its_own_time(app, client):
    """16881 SMALL: now - i*0.001 is always the largest value, so every answer was
    stored as 'now' and max(at, floor, ...) did nothing. An answer 10 s old in a
    first report must be stored within 1 s of its own time, not snapped to now."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    collector = await _collector(await _coding(app), me, "box", link=ann)
    now = time.time()

    def iso(t):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))

    at = now - 10
    message = parse(json.dumps({"full": True, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": "s1", "tool": "claude", "project": "p", "state": "working",
         "answers": [{"model": "m1", "at": iso(at)}]}]}).encode())
    await (await _coding(app)).apply(collector["collector_id"], message)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    rows = {m: t for m, _c, _r, t in await uses(store, me)}
    assert rows.get("m1") is not None, f"answer not recorded: {rows}"
    assert abs(rows["m1"] - at) < 1.0, (
        f"an answer 10 s old was stored as 'now' instead of near its own time: {rows}")


def test_the_memory_of_the_last_minute_forgets(monkeypatch):
    from tinyagentos.activity import model_switches

    clock = _clock(monkeypatch)
    state = SimpleNamespace()
    # The key is (principal, route); the model is a separate argument now (the
    # cooldown must let a CHANGE of model through). Each n is a distinct route, so
    # a distinct key fills the cap.
    for n in range(model_switches._CAP + 1):
        assert model_switches._decided(state, ("ann", f"r{n}"), f"m{n}")
    clock.now += 61
    assert model_switches._decided(state, ("ann", "new"), "new")
    assert list(state.model_use_writes) == [("ann", "new")]


@pytest.mark.asyncio
async def test_the_links_are_read_once_for_a_whole_message(app, monkeypatch):
    """Also when no session has an agent: an empty answer is an answer."""
    from tinyagentos.activity import answers

    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    collector = await _collector(await _coding(app), me, "box")
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    message = parse(json.dumps({"full": True, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": f"s{n}", "tool": "claude", "project": "p", "state": "working",
         "answers": [{"model": "m1", "at": at}]} for n in range(3)]}).encode())
    await (await _coding(app)).apply(collector["collector_id"], message)
    reads = []

    async def none_linked(state, user_id):
        reads.append(user_id)
        return []

    monkeypatch.setattr(answers, "sessions_with_agents", none_linked)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    assert reads == [me]
    assert [u[:2] for u in await uses(store, me)] == [("m1", "")]


@pytest.mark.asyncio
async def test_a_deployed_agent_whose_config_entry_names_no_owner(app, client):
    """What a deploy writes: the owner stands in the registry row only."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[{"name": "ann-1", "registry_canonical_id": ann}])
    note(app.state, ANSWER, "ann-1", "model:m1", "claude")
    await _tasks(app.state)
    assert _models((await client.get(LIST)).json())["m1"]["agents"] == ["Ann"]


@pytest.mark.asyncio
async def test_an_older_answer_of_a_first_report_is_a_use_but_no_news(app):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    feed = _feed(app)
    collector = await _collector(await _coding(app), me, "box")
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 600))
    message = parse(json.dumps({"full": True, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": "s1", "tool": "claude", "project": "p", "state": "working",
         "answers": [{"model": "m1", "at": at}]}]}).encode())
    await (await _coding(app)).apply(collector["collector_id"], message)
    before = feed.last_seq
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    assert feed.last_seq == before
    assert [u[:2] for u in await uses(store, me)] == [("m1", "")]


@pytest.mark.asyncio
async def test_a_model_switched_on_again_stays_in_the_list(app, client):
    """Its last use may be long ago: a stored switch keeps it, on or off."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    await set_off(store, me, "m1", False)
    for shown in (True, False):
        assert (await client.put(f"{LIST}/m1", json={"shown": shown})).status_code == 200
        assert _models((await client.get(LIST)).json())["m1"]["shown"] is shown


@pytest.mark.asyncio
async def test_the_model_activity_history_keeps_its_address(app, client):
    assert set((await client.get("/api/activity/models")).json()) == {"events", "count", "event_types"}


def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _report(collector_id, session_id, answers, full=False):
    """One coding-session collector report with the given answers."""
    return parse(json.dumps({"full": full, "gone": [], "sessions": [
        {"instance": "i", "run": "r", "id": session_id, "tool": "claude", "project": "p",
         "state": "working", "answers": answers}]}).encode())


async def _rig(app):
    """Store, owner, feed, a linked agent and a collector. Returns (store, me, collector)."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = _me(app)
    _feed(app)
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[_entry("Ann", me, ann)])
    collector = await _collector(await _coding(app), me, "box", link=ann)
    return store, me, collector


async def _stored(app, store, me):
    return {m: t for m, _c, _r, t in await uses(store, me)}


@pytest.mark.asyncio
async def test_a_later_report_keeps_the_order_of_the_answers_across_reports(app, client):
    """16903 point 1: the first report clamps an old answer up to now-20, and a
    later report's genuinely newer answer was stored at its own (older) time, so
    the LATER answer lost. First report at T has A at T-120 (stored T-20); a later
    report adds B at T-60. B answered later than A, so B must be stored newer."""
    store, me, collector = await _rig(app)
    coding = await _coding(app)
    now = time.time()
    first = _report(collector["collector_id"], "s1", [{"model": "A", "at": _iso(now - 120)}], full=True)
    await coding.apply(collector["collector_id"], first)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, first)
    await _tasks(app.state)
    later = _report(collector["collector_id"], "s1", [{"model": "B", "at": _iso(now - 60)}])
    await coding.apply(collector["collector_id"], later)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, later)
    await _tasks(app.state)
    rows = await _stored(app, store, me)
    assert rows.get("A") is not None and rows.get("B") is not None, f"answers not recorded: {rows}"
    assert rows["B"] > rows["A"], (
        f"the later answer B was stored behind the earlier answer A (cross-report order lost): {rows}")


@pytest.mark.asyncio
async def test_the_uses_are_written_oldest_first_so_the_cooldown_remembers_the_newest(app, client, monkeypatch):
    """16903 point 2: a first report's uses were written newest-first, so the
    cooldown (model_switches _decided, key (owner, cid, route)) ended remembering
    the OLDEST model and the next real change to it was dropped. The uses must be
    written oldest-first, so the cooldown ends with the NEWEST model. A at T-15,
    B at T-10, then A at T: A is answered twice and keeps its newest time, so the
    two uses are B (older) then A (newest) -- oldest first."""
    store, me, collector = await _rig(app)
    coding = await _coding(app)
    now = time.time()
    message = _report(collector["collector_id"], "s1", [
        {"model": "A", "at": _iso(now - 15)},
        {"model": "B", "at": _iso(now - 10)},
        {"model": "A", "at": _iso(now)},
    ], full=True)
    await coding.apply(collector["collector_id"], message)
    from tinyagentos.activity import answers as answers_mod
    written: list[str] = []
    real_note_use = answers_mod.note_use

    async def capture_note_use(state, owner, cid, model, at=None, route=""):
        written.append(model)
        return await real_note_use(state, owner, cid, model, at, route)

    monkeypatch.setattr(answers_mod, "note_use", capture_note_use)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    # The session is linked to Ann, so one write per (session, model): A keeps its
    # newest time (T), B at T-10. Oldest first means B is written, then A, so the
    # cooldown ends remembering A (the newest model). Newest-first would write A
    # then B and end remembering B (the oldest model), dropping the next real
    # change to B.
    assert written == ["B", "A"], (
        f"the uses were not written oldest-first, so the cooldown remembers the "
        f"oldest model and drops the next real change to it: {written}")


@pytest.mark.asyncio
@pytest.mark.parametrize("order", [
    ("a", "b", "c", "c"), ("a", "c", "b", "c"), ("b", "a", "c", "c"),
    ("b", "c", "a", "c"), ("c", "a", "b", "c"), ("c", "b", "a", "c"),
    ("c", "c", "a", "b"), ("c", "c", "b", "a"), ("a", "c", "c", "b"),
    ("b", "c", "c", "a"),
])
async def test_all_orders_of_three_answers_keep_their_order_in_one_report(app, client, order):
    """16903: all orders of three answers (a, b, c with c repeated) in ONE report
    keep the order of the answers. The four answers are laid oldest -> newest in
    the given order; c appears twice. A model answered several times keeps its
    NEWEST time, so the stored order must follow the answer order: walking the
    answers oldest -> newest, each model's stored time is its newest slot, and no
    two models tie."""
    store, me, collector = await _rig(app)
    coding = await _coding(app)
    now = time.time()
    slots = [now - 90, now - 60, now - 30, now - 10]  # oldest -> newest
    answers = [{"model": m, "at": _iso(slots[i])} for i, m in enumerate(order)]
    message = _report(collector["collector_id"], "s1", answers, full=True)
    await coding.apply(collector["collector_id"], message)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, message)
    await _tasks(app.state)
    rows = await _stored(app, store, me)
    assert {"a", "b", "c"} <= set(rows), f"answers not recorded: {rows}"
    # Each model's stored time is its NEWEST slot: strictly newer than every other
    # model whose newest slot is older, and no two models tie.
    newest_slot = {m: max(slots[i] for i, x in enumerate(order) if x == m)
                   for m in set(order)}
    seq = sorted(newest_slot, key=lambda m: newest_slot[m])
    for x, y in zip(seq, seq[1:]):
        assert rows[x] < rows[y], (
            f"the stored order does not follow the answer order: {rows}")
    assert len(set(rows.values())) == len(rows), f"two answers tied in time: {rows}"


@pytest.mark.asyncio
@pytest.mark.parametrize("split", [
    (("a",), ("b", "c", "b")), (("b",), ("a", "c", "a")), (("c",), ("a", "b", "a")),
    (("a", "b"), ("c", "a", "b")), (("c", "a"), ("b", "c", "a")),
])
async def test_all_orders_split_over_two_reports_keep_their_order(app, client, split):
    """16903: the same three answers (one repeated) split over TWO reports keep
    the order across the two reports. The first report holds one or two answers,
    the second the rest; the stored order must still follow the answer order."""
    store, me, collector = await _rig(app)
    coding = await _coding(app)
    now = time.time()
    # Five answer slots oldest -> newest; the repeated model takes slot 0 and slot 4.
    slots = [now - 100, now - 75, now - 50, now - 25, now - 5]
    first_models, second_models = split
    # Build the full answer list in order: first report's answers then second's,
    # with the repeated model at the two ends so its order is unambiguous.
    all_models = list(first_models) + list(second_models)
    # assign times oldest->newest across all_models in list order
    answers_all = [{"model": m, "at": _iso(slots[i])} for i, m in enumerate(all_models)]
    n_first = len(first_models)
    first = _report(collector["collector_id"], "s1", answers_all[:n_first], full=True)
    await coding.apply(collector["collector_id"], first)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, first)
    await _tasks(app.state)
    second = _report(collector["collector_id"], "s1", answers_all[n_first:])
    await coding.apply(collector["collector_id"], second)
    await record_answers(app.state, {"collector_id": collector["collector_id"], "user_id": me}, second)
    await _tasks(app.state)
    rows = await _stored(app, store, me)
    assert set(rows) >= {"a", "b", "c"}, f"answers not recorded: {rows}"
    # A model answered several times keeps its NEWEST time, so its stored time is
    # the slot of its newest answer. Old answers are clamped to the news window,
    # so the stored time need not equal the answer time; what must hold is that
    # the STORED order follows the ANSWER order (oldest answer -> smallest stored
    # time) with no two tied. That is the one rule across the two reports.
    newest_slot: dict[str, float] = {}
    for i, m in enumerate(all_models):
        newest_slot[m] = slots[i]
    order = sorted(newest_slot, key=lambda m: newest_slot[m])
    for a, b in zip(order, order[1:]):
        assert rows[a] < rows[b], (
            f"the stored order does not follow the answer order across the two "
            f"reports: {rows}")
    assert len(set(rows.values())) == len(rows), f"two answers tied in time: {rows}"
