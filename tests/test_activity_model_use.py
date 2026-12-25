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
from tinyagentos.activity.model_switches import note_use, set_off
from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.coding_live.wire import Row, parse
LIST = "/api/activity/models"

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
async def test_one_write_per_minute_per_pair(app, client):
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

    async def counting(state, store, owner, cid, model, now):
        writes.append((owner, model, cid))
        return await orig(state, store, owner, cid, model, now)

    model_switches._use = counting
    base = time.time()
    from tinyagentos.activity.model_switches import note as note_use
    base = time.time()
    note_use(app.state, ANSWER, "Ann", "model:m1", "claude", at=base)
    await _tasks(app.state)
    note_use(app.state, ANSWER, "Ann", "model:m1", "claude", at=base + 30)
    await _tasks(app.state)
    assert len(writes) == 1
    note_use(app.state, ANSWER, "Ann", "model:m1", "claude", at=base + 61)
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