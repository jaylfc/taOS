"""One switch per model: a model is shown until its owner switches it off. A
model without a row counts as shown, so nobody sees a difference who never
touches the switch. The signed-in owner only, no agent, no device, no host
token and no admin bypass.
"""
from __future__ import annotations

import asyncio
import sqlite3
import time
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.activity.feed import ANSWER, EXCHANGE, REQUEST, ActivityFeed, note
from tinyagentos.activity.models import PREFIX
from tinyagentos.activity.model_switches import note_use, read_off, set_off
from tinyagentos.activity.view import People, answer, shown
from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.routes import activity_models

LIST = "/api/activity/model-switches"


async def _agent(store, name, user_id):
    rec = await store.register(framework="claude-code", display_name=name, user_id=user_id,
                               origin="external-selfjoin", handle="@" + name.lower())
    if rec["status"] != "active":
        await store.set_status(rec["canonical_id"], "active")
    return rec["canonical_id"]


def _models(data):
    return {m["model"]: m for m in data["models"]}


def _settle(app):
    """Let the background model-use notes land before reading the database."""
    return asyncio.gather(*list(app.state._background_tasks))


@pytest.mark.asyncio
async def test_only_the_signed_in_owner_lists_and_switches(app, client, monkeypatch):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    said = []

    async def audit(request, **what):
        said.append(what)

    monkeypatch.setattr(activity_models, "_audit_governance", audit)

    async def shown():
        return _models((await client.get(LIST)).json())

    assert "opus" not in await shown()  # not used yet and no switch
    await note_use(app.state, me, ann, "opus")
    await _settle(app)
    assert (await shown())["opus"] == {"model": "opus", "name": "opus", "shown": True, "agents": ["Ann"]}
    assert "opus" not in await read_off(app.state.agent_registry, me)  # unset counts as shown

    # switching off writes the same audit log as the agents' switch and calls forget
    r = await client.put(f"{LIST}/opus", json={"shown": False})
    assert r.status_code == 200
    assert r.json() == {"model": "opus", "name": "opus", "shown": False}
    assert "opus" in await read_off(app.state.agent_registry, me)
    assert (await shown())["opus"]["shown"] is False
    assert [(w["canonical_id"], w["actor_user_id"], w["before_shown"], w["after_shown"]) for w in said] == [
        ("opus", me, True, False)]

    # switching on again
    await client.put(f"{LIST}/opus", json={"shown": True})
    assert "opus" not in await read_off(app.state.agent_registry, me)
    assert (await shown())["opus"]["shown"] is True


@pytest.mark.asyncio
async def test_model_not_in_the_list_is_refused(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    await _agent(store, "Ann", me)
    await note_use(app.state, me, "agent-ann-20260101-000000", "opus")
    await _settle(app)
    # a model only somebody else used is not in this list -> 404
    assert (await client.put(f"{LIST}/sonnet", json={"shown": False})).status_code == 404


@pytest.mark.asyncio
async def test_put_body_is_strict(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    await note_use(app.state, me, ann, "opus")
    await _settle(app)
    assert (await client.put(f"{LIST}/opus", json={"shown": "yes"})).status_code == 422
    assert (await client.put(f"{LIST}/opus", json={"shown": True, "extra": 1})).status_code == 422
    assert (await client.put(f"{LIST}/opus", json={})).status_code == 422
    assert "opus" not in await read_off(app.state.agent_registry, me)


@pytest.mark.asyncio
async def test_another_persons_models_and_agents_never_appear(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    dan = await _agent(store, "Dan", "u2")
    await note_use(app.state, me, ann, "opus")
    await note_use(app.state, "u2", dan, "sonnet")
    await set_off(app.state.agent_registry, "u2", "sonnet", False)
    await _settle(app)
    models = _models((await client.get(LIST)).json())
    assert "sonnet" not in models  # somebody else's model never shows here
    assert models["opus"]["agents"] == ["Ann"]  # not Dan
    assert models["opus"]["shown"] is True  # my unset switch counts as shown


@pytest.mark.asyncio
async def test_agent_device_and_unauth_are_each_refused(app, client, monkeypatch):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    await note_use(app.state, me, ann, "opus")
    device = await app.state.device_store.register(user_id=me, platform="ios")
    for bearer in (device["scoped_token"], app.state.auth.get_local_token()):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                               headers={"Authorization": f"Bearer {bearer}"}) as c:
            assert (await c.get(LIST)).status_code in (401, 403)
            assert (await c.put(f"{LIST}/opus", json={"shown": False})).status_code in (401, 403)
    assert "opus" not in await read_off(app.state.agent_registry, me)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get(LIST)).status_code == 401
        assert (await c.put(f"{LIST}/opus", json={"shown": False})).status_code == 401


@pytest.mark.asyncio
async def test_two_owners_with_the_same_model_have_separate_switches(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    await note_use(app.state, me, ann, "opus")
    await note_use(app.state, "u2", "agent-other-20260101-000000", "opus")
    await set_off(app.state.agent_registry, me, "opus", False)
    await _settle(app)
    assert "opus" in await read_off(app.state.agent_registry, me)
    assert "opus" not in await read_off(app.state.agent_registry, "u2")  # u2 never touched it: still shown
    models = _models((await client.get(LIST)).json())
    assert models["opus"]["shown"] is False
    assert models["opus"]["agents"] == ["Ann"]


@pytest.mark.asyncio
async def test_an_old_database_gets_the_tables_and_starts(tmp_path):
    path = tmp_path / "registry.db"
    store = AgentRegistryStore(path)
    await store.init()
    await _agent(store, "Ann", "u1")
    await store.close()
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE IF EXISTS activity_model_shown")
        db.execute("DROP TABLE IF EXISTS activity_model_use")
        db.execute("DROP TABLE IF EXISTS activity_model_use_route")
        db.commit()
    for _ in range(2):  # a second start changes nothing
        store = AgentRegistryStore(path)
        await store.init()
        cur = await store._db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name IN ('activity_model_shown', 'activity_model_use', 'activity_model_use_route')")
        names = {row[0] for row in await cur.fetchall()}
        assert names == {"activity_model_shown", "activity_model_use", "activity_model_use_route"}
        await store.close()


def _off_pulse(feed, kind, at):
    feed.record(kind, "ann", PREFIX + "opus", at=at)


def test_off_hides_node_request_answer_and_exchange():
    who = People("u1")
    who.names = {"ann": "Ann"}
    who.who = {"ann": "ann"}
    who.chosen = False
    feed = ActivityFeed()
    t = time.time()
    _off_pulse(feed, REQUEST, t)
    _off_pulse(feed, ANSWER, t + 1)
    feed.record(EXCHANGE, "ann", PREFIX + "opus", at=t + 2, to=("ann",), owner="u1")
    pulses = feed.pulses()
    req, ans, exc = pulses[0], pulses[1], pulses[2]
    rights = frozenset({"activity:read", "sessions:read"})
    # off: shown() refuses every pulse of that model, and answer() shows no node
    who.off_models = {"opus"}
    assert shown(req, who, "u1", rights) == []
    assert shown(ans, who, "u1", rights) == []
    assert shown(exc, who, "u1", rights) == []
    data = answer(feed, who, "u1", rights, feed.boot, -1)
    assert not any(n["id"] == PREFIX + "opus" for n in data["nodes"])
    for pulse in data["pulses"]:
        assert pulse.get("via") != PREFIX + "opus"
        assert pulse.get("from") != PREFIX + "opus"
        assert pulse.get("to") != PREFIX + "opus"
    # on again: the pulses and the node are back
    who.off_models = set()
    line = shown(req, who, "u1", rights)[0]
    assert line["to"] == PREFIX + "opus"
    assert shown(ans, who, "u1", rights)[0]["from"] == PREFIX + "opus"
    assert shown(exc, who, "u1", rights)[0]["via"] == PREFIX + "opus"
    data = answer(feed, who, "u1", rights, feed.boot, -1)
    assert any(n["id"] == PREFIX + "opus" for n in data["nodes"])
    assert any(pulse.get("via") == PREFIX + "opus" for pulse in data["pulses"])
    assert any(pulse.get("from") == PREFIX + "opus" for pulse in data["pulses"])
    assert any(pulse.get("to") == PREFIX + "opus" for pulse in data["pulses"])


@pytest.mark.asyncio
async def test_note_records_model_use_for_a_known_owner(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    app.state.config = SimpleNamespace(agents=[{"name": "Ann", "user_id": me,
                                               "registry_canonical_id": ann}])
    # a deployed agent is noted under its NAME, as the gateway passes it
    note(app.state, ANSWER, "Ann", PREFIX + "opus", "claude")
    await asyncio.gather(*list(app.state._background_tasks))
    row = await store._db.execute(
        "SELECT user_id, model, canonical_id, last_at FROM activity_model_use_route "
        "WHERE user_id = ? AND model = ?",
        (me, "opus"))
    found = await row.fetchone()
    assert found is not None and found[0] == me and found[1] == "opus" and found[2] == ann
    first = found[3]
    # at most once per minute per pair: a second write within a minute keeps last_at
    note(app.state, ANSWER, "Ann", PREFIX + "opus", "claude")
    await asyncio.gather(*list(app.state._background_tasks))
    row = await store._db.execute(
        "SELECT last_at FROM activity_model_use_route WHERE user_id = ? AND model = ? AND canonical_id = ?",
        (me, "opus", ann))
    assert (await row.fetchone())[0] == first
    # a principal that is not an agent notes nothing
    for principal in (f"user:{me}", "node:n1", "local"):
        note(app.state, ANSWER, principal, PREFIX + "opus", "claude")
    await asyncio.gather(*list(app.state._background_tasks))
    row = await store._db.execute("SELECT COUNT(*) FROM activity_model_use_route WHERE canonical_id = ?",
                                  (f"user:{me}",))
    assert (await row.fetchone())[0] == 0
    row = await store._db.execute("SELECT COUNT(*) FROM activity_model_use_route WHERE canonical_id = ?",
                                  ("node:n1",))
    assert (await row.fetchone())[0] == 0


@pytest.mark.asyncio
async def test_models_used_recently_feed_the_list(app, client):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann, ben = await _agent(store, "Ann", me), await _agent(store, "Ben", me)
    await note_use(app.state, me, ann, "opus")
    await note_use(app.state, me, ben, "haiku")
    await note_use(app.state, me, ben, "opus")
    await set_off(app.state.agent_registry, me, "sonnet", False)
    await _settle(app)
    models = _models((await client.get(LIST)).json())
    assert set(models) == {"opus", "haiku", "sonnet"}
    assert models["opus"]["shown"] is True
    assert models["opus"]["agents"] == ["Ann", "Ben"]
    assert models["haiku"]["agents"] == ["Ben"]
    assert models["sonnet"]["shown"] is False
    assert models["sonnet"]["agents"] == []
    names = [m["name"] for m in (await client.get(LIST)).json()["models"]]
    assert names == sorted(names, key=str.lower)
    # a model used long ago drops out
    # a model used 40 days ago is outside the 30-day window: it drops out, because
    # the agent's recent "opus" (same '' route) is newer, so rule (b) does not keep
    # the old one. _listed reads the route table, so the 40-day use is written there.
    await note_use(app.state, me, ann, "oldmodel")
    await _settle(app)
    cur = await store._db.execute(
        "UPDATE activity_model_use_route SET last_at = ? WHERE user_id = ? AND model = ? AND canonical_id = ? AND route = ?",
        (time.time() - 40 * 86400, me, "oldmodel", ann, ""))
    await store._db.commit()
    assert cur.rowcount == 1
    models = _models((await client.get(LIST)).json())
    assert "oldmodel" not in models  # not the newest of its (agent, route): drops out
    assert "opus" in models and "haiku" in models


@pytest.mark.asyncio
async def test_a_model_the_picture_keeps_is_listed_even_past_thirty_days(app, client):
    """16786 point 4: a model the picture still keeps (the newest of its
    (agent, session) of a shown agent) must be in the owner's list even when its
    last use is older than 30 days, else the owner cannot hide it (GET leaves it
    out, PUT gives 404)."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    # A use 40 days old: outside the 30-day window, but the picture still keeps
    # it as the newest of its (agent, session), so the owner must be able to see
    # and hide it.
    await note_use(app.state, me, ann, "oldkeeper", time.time() - 40 * 86400, "session")
    await _settle(app)
    models = _models((await client.get(LIST)).json())
    assert "oldkeeper" in models, (
        "a model the picture keeps dropped out of the owner's list past 30 days")
    # and the owner can still hide it: PUT is not a 404
    r = await client.put(f"{LIST}/oldkeeper", json={"shown": False})
    assert r.status_code == 200, f"the owner cannot hide a kept model: {r.status_code}"
    assert _models((await client.get(LIST)).json())["oldkeeper"]["shown"] is False


@pytest.mark.asyncio
async def test_the_owner_lists_a_model_a_session_keeps_even_without_a_session_device(app, client, monkeypatch):
    """16788c: the shared kept-models function takes the rights. _listed() is the
    signed-in owner and passes all rights, so a model kept by a session is in the
    owner's list even when no device of the owner may see it (a device without
    sessions:read sees no node, as 16786 point 1 requires)."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    db = store._db
    await db.execute("UPDATE agent_registry SET activity_shown = 1 WHERE canonical_id = ?", (ann,))
    await db.commit()
    app.state.config = SimpleNamespace(agents=[{"name": "Ann", "user_id": me, "registry_canonical_id": ann}])
    await note_use(app.state, me, ann, "sessionmodel", route="session")
    await _settle(app)
    # The owner's list holds it (all rights), whatever a device may see.
    assert "sessionmodel" in _models((await client.get(LIST)).json())
    # A device WITHOUT sessions:read does not see its node on the screensavers.
    device = await app.state.device_store.register(user_id=me, platform="ios")
    await app.state.device_store.set_scopes(device["device_id"], ["agents:read", "activity:read"])
    from tinyagentos import device_agents
    from tinyagentos.activity import bus as bus_mod

    async def seen(since, headers=None):
        rows = await store.list_all()
        import time as _t
        return [{"from": row["canonical_id"], "ts": _t.time()} for row in rows]

    monkeypatch.setattr(device_agents, "_fetch_bus", seen)
    monkeypatch.setattr(device_agents, "_BUS_TTL_S", 0.0)
    monkeypatch.setattr(bus_mod, "_get", seen)
    from tinyagentos.activity import view as view_mod
    monkeypatch.setattr(view_mod, "_PEOPLE_TTL", 0.0)
    from httpx import AsyncClient as _AC, ASGITransport as _AT
    async with _AC(transport=_AT(app=app), base_url="http://t") as c:
        r = await c.get("/api/device/v1/activity",
                        params={"boot": app.state.activity_feed.boot, "after": "0"},
                        headers={"Authorization": f"Bearer {device['scoped_token']}"})
    assert r.status_code == 200, r.text
    ids = {n["id"] for n in r.json()["nodes"] if n["kind"] == "model"}
    assert "model:sessionmodel" not in ids, (
        "a device without sessions:read kept a session model's node")
    # Positive control: a device WITH sessions:read does see it, so the check
    # above is not passing on a missing node.
    with_scope = await app.state.device_store.register(user_id=me, platform="ios")
    await app.state.device_store.set_scopes(
        with_scope["device_id"], ["agents:read", "activity:read", "sessions:read"])
    async with _AC(transport=_AT(app=app), base_url="http://t") as c:
        r = await c.get("/api/device/v1/activity",
                        params={"boot": app.state.activity_feed.boot, "after": "0"},
                        headers={"Authorization": f"Bearer {with_scope['scoped_token']}"})
    assert r.status_code == 200, r.text
    ids = {n["id"] for n in r.json()["nodes"] if n["kind"] == "model"}
    assert "model:sessionmodel" in ids, (
        "a device with sessions:read lost the node the owner's list keeps")


@pytest.mark.asyncio
@pytest.mark.parametrize("broken", ["write", "lookup"])
async def test_a_use_that_failed_is_tried_again_at_once(app, monkeypatch, broken):
    """A failure must not use up the minute: the next use is stored."""
    import sqlite3
    from types import SimpleNamespace

    from tinyagentos.activity import model_switches

    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    ann = await _agent(store, "Ann", "u1")
    state = SimpleNamespace(agent_registry=store, _background_tasks=set(),
                            config=SimpleNamespace(agents=[{"name": "Ann", "registry_canonical_id": ann}]))

    async def fails(*args, **kwargs):
        raise sqlite3.OperationalError("locked")

    async def use():
        model_switches.note(state, "answer", "Ann", "model:m1")
        await asyncio.gather(*list(state._background_tasks))

    with monkeypatch.context() as broke:
        if broken == "write":
            broke.setattr(store._db, "execute", fails)
        else:
            broke.setattr(store, "get", fails)
        await use()
    assert await model_switches.uses(store, "u1") == []
    await use()
    assert [(m, c) for m, c, _r, _ in await model_switches.uses(store, "u1")] == [("m1", ann)]


@pytest.mark.asyncio
async def test_a_kept_model_lists_the_agent_that_keeps_it(app, client):
    """16903 point 3: a model kept only because it is an agent's newest (its last
    use is older than the 30-day window) was listed with "agents": []. It must
    list the agent that keeps it, with the same active-owner filter: an agent that
    is no longer active (or is stopped) does not appear."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    ben = await _agent(store, "Ben", me)
    db = store._db
    await db.execute("UPDATE agent_registry SET activity_shown = 1 WHERE canonical_id = ?", (ann,))
    await db.commit()
    app.state.config = SimpleNamespace(agents=[
        {"name": "Ann", "user_id": me, "registry_canonical_id": ann},
        {"name": "Ben", "user_id": me, "registry_canonical_id": ben}])
    # Ann's newest model, last used 40 days ago: outside the 30-day window, but
    # the picture still keeps it as the newest of its (agent, route).
    await note_use(app.state, me, ann, "oldkeeper", time.time() - 40 * 86400, "gateway")
    # Ben used a model long ago that is NOT his newest, so rule (b) does not keep
    # it and it must not appear under Ben.
    await note_use(app.state, me, ben, "benold", time.time() - 50 * 86400, "gateway")
    await note_use(app.state, me, ben, "bennew", time.time() - 45 * 86400, "gateway")
    await _settle(app)
    models = _models((await client.get(LIST)).json())
    assert "oldkeeper" in models, (
        f"a kept model dropped out of the owner's list: {sorted(models)}")
    assert models["oldkeeper"]["agents"] == ["Ann"], (
        f"the kept model does not list the agent that keeps it: {models['oldkeeper']}")
    # Ben's older, non-newest model is not kept and not listed.
    assert "benold" not in models, f"a non-kept model was listed: {sorted(models)}"


@pytest.mark.asyncio
async def test_a_kept_model_does_not_list_an_agent_that_is_no_longer_active(app, client):
    """16903 point 3, the active-owner filter: a kept model must not list an agent
    that was stopped (no longer active), even though its use is stored."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    db = store._db
    await db.execute("UPDATE agent_registry SET activity_shown = 1 WHERE canonical_id = ?", (ann,))
    await db.commit()
    app.state.config = SimpleNamespace(agents=[{"name": "Ann", "user_id": me, "registry_canonical_id": ann}])
    await note_use(app.state, me, ann, "keptmodel", time.time() - 40 * 86400, "gateway")
    await _settle(app)
    # Suspend the agent: its stored use remains, but it is no longer an active
    # owner (_own lists only status "active"), so it must not appear.
    await store.set_status(ann, "suspended")
    models = _models((await client.get(LIST)).json())
    if "keptmodel" in models:
        assert models["keptmodel"]["agents"] == [], (
            f"a suspended agent was listed under its kept model: {models['keptmodel']}")


@pytest.mark.asyncio
async def test_a_use_without_a_route_does_not_name_an_agent_that_has_real_ones(app, client):
    """The picture leaves such an old row out: only Ben keeps the model."""
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann = await _agent(store, "Ann", me)
    ben = await _agent(store, "Ben", me)
    app.state.config = SimpleNamespace(agents=[
        {"name": "Ann", "user_id": me, "registry_canonical_id": ann},
        {"name": "Ben", "user_id": me, "registry_canonical_id": ben}])
    old = time.time() - 40 * 86400
    await note_use(app.state, me, ann, "shared", old, "")
    await note_use(app.state, me, ann, "own", old, "gateway")
    await note_use(app.state, me, ben, "shared", old, "gateway")
    await _settle(app)
    models = _models((await client.get(LIST)).json())
    assert models["shared"]["agents"] == ["Ben"]
    assert models["own"]["agents"] == ["Ann"]
