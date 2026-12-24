"""GET /api/device/v1/activity: who turned to whom, only names and times, and
only between agents of the owner who asks. The A2A bus is faked."""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos import device_agents
from tinyagentos.activity import bus as bus_mod
from tinyagentos.activity import view
from tinyagentos.activity.feed import MEMORY, REQUEST, ActivityFeed, note

SECRET = "the launch code is 0000"


class Rig:
    def __init__(self, app):
        self.app, self.messages, self.rooms, self.asked = app, [], {}, []
        self.fail = None

    async def get(self, path, params=None):
        self.asked.append(path)
        if self.fail:
            raise self.fail
        if path == "/a2a/channels":
            return {"channels": [{"channel": c, "members": m} for c, m in self.rooms.items()]}
        return {"messages": [m for m in self.messages if m["ts"] > params["since"]]}

    async def agent(self, handle, user_id="u1", shown=1):
        rec = await self.app.state.agent_registry.register(
            framework="claude-code", display_name=handle, user_id=user_id, origin="external-selfjoin",
            handle="@" + handle, allow_reserved=True, allow_taos_team_prefix=True)
        if rec["status"] != "active":
            await self.app.state.agent_registry.set_status(rec["canonical_id"], "active")
        db = self.app.state.agent_registry._db
        await db.execute("UPDATE agent_registry SET activity_shown = ? WHERE canonical_id = ?", (shown, rec["canonical_id"]))
        await db.commit()
        return rec["canonical_id"]

    def post(self, sender, thread, body=SECRET, reply_to=None):
        self.messages.append({"id": len(self.messages) + 1, "ts": time.time() + len(self.messages) / 1000,
                              "from": sender, "thread": thread, "body": body, "reply_to": reply_to})
        return len(self.messages)

    async def device(self, user_id="u1", scopes=("agents:read",)):
        d = await self.app.state.device_store.register(user_id=user_id, platform="ios")
        await self.app.state.device_store.set_scopes(d["device_id"], list(scopes))
        return d

    async def ask(self, device, place=None):
        params = {"boot": place["boot"], "after": place["seq"]} if place else {}
        async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://testserver:6969") as c:
            return await c.get("/api/device/v1/activity", params=params,
                               headers={"Authorization": f"Bearer {device['scoped_token']}"})

    async def news(self, device, place):
        r = await self.ask(device, place)
        assert r.status_code == 200, r.text
        assert SECRET not in r.text
        return r.json()


@pytest_asyncio.fixture
async def rig(app, client, monkeypatch):
    app.state.config.agents = []
    if app.state.agent_registry._db is None:
        await app.state.agent_registry.init()
    r = Rig(app)

    async def seen(since, headers=None):
        rows = await app.state.agent_registry.list_all()
        return [{"from": row["canonical_id"], "ts": time.time()} for row in rows]

    monkeypatch.setattr(device_agents, "_fetch_bus", seen)
    monkeypatch.setattr(device_agents, "_BUS_TTL_S", 0.0)
    monkeypatch.setattr(view, "_PEOPLE_TTL", 0.0)
    monkeypatch.setattr(bus_mod, "EVERY", 0.0)
    monkeypatch.setattr(bus_mod, "_get", r.get)
    r.ann, r.ben, r.cat = [await r.agent(n) for n in ("ann", "ben", "cat")]
    r.rooms["work"] = [r.ann, r.ben, r.cat]
    return r


def ways(data):
    return [(p["from"], p.get("via"), p["to"]) for p in data["pulses"]]


@pytest.mark.asyncio
async def test_a_message_goes_from_agent_to_agent_and_its_text_stays(rig):
    device = await rig.device()
    rig.post(rig.cat, "work", "@ben old")
    start = await rig.news(device, None)
    assert start["pulses"] == [] and [n["name"] for n in start["nodes"]] == ["A2A", "Memory"]
    first = rig.post(rig.ann, "work", f"@Ben and @cat\n@ann {SECRET}")
    rig.post(rig.ben, "work", f"@cat {SECRET}", reply_to=first)
    rig.post(rig.cat, "work")
    data = await rig.news(device, start)
    assert ways(data) == [
        ("agent:ann", "a2a", "agent:ben"), ("agent:ann", "a2a", "agent:cat"),
        ("agent:ben", "a2a", "agent:ann"), ("agent:ben", "a2a", "agent:cat"),  # to who asked, and who is named
        ("agent:cat", None, "a2a")]
    assert set(data["pulses"][0]) == {"seq", "at", "kind", "from", "to", "via"}
    assert data["nodes"][0]["facts"] == [{"label": "Last", "value": "cat"}]
    assert (await rig.news(device, data))["pulses"] == []
    other = await rig.device()  # the next device gets the same ones
    assert (await rig.news(other, start))["pulses"] == data["pulses"]
    kept = json.dumps([p._asdict() for p in rig.app.state.activity_feed.pulses()], default=list)
    assert "launch" not in kept and "work" not in kept
    assert "launch" not in repr(vars(rig.app.state.activity_bus))


@pytest.mark.asyncio
async def test_what_is_closed(rig):
    theirs = await rig.agent("dan", user_id="u2")
    helper = await rig.agent("loki", shown=None)  # its owner said nothing
    refused = await rig.agent("off", shown=0)
    rig.app.state.config.agents = [{"name": "plain", "user_id": "u1"}]  # in no registry
    rig.rooms.update({
        "two": [rig.ann, rig.ben],
        "mixed": [rig.ann, rig.ben, rig.cat, theirs],
        "person": [rig.ann, rig.ben, rig.cat, "someone"],
        "helped": [rig.ann, rig.ben, rig.cat, helper],
        "refused": [rig.ann, rig.ben, rig.cat, refused],
        "config": [rig.ann, rig.ben, rig.cat, "plain"],
        "owner and one": ["u1", rig.ann],
        "one twice": ["u1", rig.ann, "@ann"],
        "another owner": [rig.ann, rig.ben, rig.cat, "u2"],
        "empty": [], "odd": None,
    })
    device = await rig.device()
    start = await rig.news(device, None)
    for thread in ("two", "mixed", "person", "helped", "refused", "config", "owner and one",
                   "one twice", "another owner", "empty", "odd", "unknown"):
        rig.post(rig.ann, thread, "@ben look")
    rig.post(rig.ann, "work", "@dan look")
    rig.post(rig.ann, "work", "@loki look")
    rig.post(rig.ann, "work", "@plain look")
    rig.rooms["work"].append(helper)
    rig.post(helper, "work", "@ben look")
    rig.rooms["work"].remove(helper)
    data = await rig.news(device, start)
    assert data["pulses"] == [] and data["nodes"][0]["last"] is None
    assert not {"dan", "loki", "someone"} & set(json.dumps(data).replace('"', " ").replace(":", " ").split())
    rig.post(rig.ann, "work", "@ben look")
    assert ways(await rig.news(device, data)) == [("agent:ann", "a2a", "agent:ben")]


@pytest.mark.asyncio
async def test_another_owner_sees_nothing_of_it(rig):
    await rig.agent("dan", user_id="u2")
    mine, other = await rig.device(), await rig.device("u2")
    start, theirs = await rig.news(mine, None), await rig.news(other, None)
    rig.post(rig.ann, "work", "@ben look")
    assert ways(await rig.news(mine, start))
    data = await rig.news(other, theirs)
    assert data["pulses"] == [] and data["nodes"][0]["last"] is None


@pytest.mark.asyncio
async def test_the_owner_old_ids_and_handles_in_a_thread(rig):
    store = rig.app.state.agent_registry
    old = await rig.agent("dora", shown=None)
    await store.set_status(old, "suspended")
    device = await rig.device()
    start = await rig.news(device, None)
    rig.rooms["mixed"] = ["u1", "@Ann", rig.ben, old]
    rig.post(rig.ann, "mixed", "@ben look")
    data = await rig.news(device, start)
    assert data["pulses"] == []  # nobody has that handle now
    await rig.agent("dora")
    rig.post("@ann", "mixed", "@dora look")
    data = await rig.news(device, data)
    assert ways(data) == [("agent:ann", "a2a", "agent:ben"), ("agent:ann", "a2a", "agent:dora")][-len(ways(data)):]
    assert ways(data)[-1] == ("agent:ann", "a2a", "agent:dora")
    rig.post("u1", "mixed", "@ben from the person")
    assert (await rig.news(device, data))["pulses"] == []  # a person is no neuron


@pytest.mark.asyncio
async def test_a_name_that_two_owners_use_is_not_shown(rig):
    rig.app.state.config.agents = [{"name": "Ann", "user_id": "u2"}]
    device = await rig.device()
    start = await rig.news(device, None)
    rig.rooms["work"] = ["ann", rig.ben, rig.cat]
    rig.post("ann", "work", "@ben look")
    assert (await rig.news(device, start))["pulses"] == []


@pytest.mark.asyncio
async def test_the_right_is_asked_every_time(rig):
    device = await rig.device()
    start = await rig.news(device, None)
    rig.post(rig.ann, "work", "@ben look")
    await rig.app.state.device_store.set_scopes(device["device_id"], ["decisions:answer"])
    assert (await rig.ask(device, start)).status_code == 403
    await rig.app.state.device_store.set_scopes(device["device_id"], ["agents:read"])
    assert ways(await rig.news(device, start))
    await rig.app.state.device_store.revoke(device["device_id"])
    assert (await rig.ask(device, start)).status_code == 401


@pytest.mark.asyncio
async def test_after_a_restart_old_pulses_are_no_news(rig):
    device = await rig.device()
    start = await rig.news(device, None)
    rig.post(rig.ann, "work", "@ben look")
    assert (await rig.news(device, {"boot": "other", "seq": 0}))["pulses"] == []
    assert ways(await rig.news(device, start))


@pytest.mark.asyncio
async def test_a_bus_that_does_not_answer(rig, caplog):
    device = await rig.device()
    start = await rig.news(device, None)
    rig.fail = ValueError(SECRET)
    assert (await rig.news(device, start))["pulses"] == []
    asked = len(rig.asked)
    await rig.news(device, start)
    assert len(rig.asked) == asked  # not again at once
    assert "ValueError" in caplog.text and SECRET not in caplog.text


@pytest.mark.asyncio
async def test_memory_goes_there_and_back(rig):
    device = await rig.device()
    start = await rig.news(device, None)
    from tinyagentos.activity.feed import ANSWER, SAVE
    for kind, who in ((REQUEST, "ann"), (ANSWER, "ann"), (SAVE, "ben"), (REQUEST, "nobody"), (REQUEST, None)):
        note(rig.app.state, kind, who, MEMORY)
    data = await rig.news(device, start)
    assert [(p["kind"], p["from"], p["to"]) for p in data["pulses"]] == [
        ("request", "agent:ann", "memory"), ("answer", "memory", "agent:ann"), ("save", "agent:ben", "memory")]


@pytest.mark.asyncio
async def test_only_the_newest_after_a_storm(rig):
    device = await rig.device()
    start = await rig.news(device, None)
    for _ in range(50):
        rig.post(rig.ann, "work", "@ben look")
    data = await rig.news(device, start)
    assert len(data["pulses"]) == view.MOST and data["pulses"][-1]["seq"] == data["seq"]


@pytest.mark.asyncio
async def test_the_gateway_shows_only_with_the_right(rig, monkeypatch):
    device = await rig.device()
    allowed = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device, None)
    from tinyagentos.llm_gateway import forward
    route = SimpleNamespace(model_name="qwen3-4b", backend_name="local")
    for who in (rig.ann, "user:u1"):  # a person is no neuron
        begun = forward._record_request_start(rig.app.state, route, who)
        forward._record_request_finish(rig.app.state, route, who, begun)
    with monkeypatch.context() as m:
        m.setattr(rig.app.state.activity_feed, "record", None)  # a fault in it breaks no request
        forward._record_request_finish(rig.app.state, route, rig.ann, 0.0)
    forward._record_request_finish(rig.app.state, route, rig.ann, 0.0, reason="timeout")  # no answer came
    data = await rig.news(allowed, start)
    assert ways(data) == [("agent:ann", None, "model:qwen3-4b"), ("model:qwen3-4b", None, "agent:ann")]
    assert data["nodes"][-1]["name"] == "qwen3-4b" and data["nodes"][-1]["facts"] == [
        {"label": "", "value": "1 answer in the last hour"}, {"label": "from", "value": "local"}]
    data = await rig.news(device, start)
    assert data["pulses"] == [] and len(data["nodes"]) == 2


@pytest.mark.asyncio
async def test_a_foreign_agent_named_after_many_of_mine_closes_the_message(rig):
    mine = [await rig.agent(n) for n in ("dee", "eve", "fay")]
    theirs = await rig.agent("zed", user_id="u2")
    rig.rooms["work"] += mine
    device = await rig.device()
    start = await rig.news(device, None)
    rig.post(rig.ann, "work", "@ben @cat @dee @eve @fay @zed look")
    assert (await rig.news(device, start))["pulses"] == [], theirs
    rig.post(rig.ann, "work", "@ben @cat @dee @eve @fay look")  # all five of mine get it
    assert [p["to"] for p in (await rig.news(device, start))["pulses"]] == [
        f"agent:{n}" for n in ("ben", "cat", "dee", "eve", "fay")]


@pytest.mark.asyncio
async def test_a_foreign_agent_named_in_a_reply_closes_it_too(rig):
    await rig.agent("zed", user_id="u2")
    device = await rig.device()
    start = await rig.news(device, None)
    first = rig.post(rig.ann, "work", "@ben look")
    rig.post(rig.ben, "work", "@ann @zed yes", reply_to=first)
    assert ways(await rig.news(device, start)) == [("agent:ann", "a2a", "agent:ben")]


@pytest.mark.asyncio
async def test_a_message_is_not_lost_when_the_channels_cannot_be_read_once(rig, monkeypatch):
    device = await rig.device()
    start = await rig.news(device, None)
    monkeypatch.setattr(bus_mod, "_AFTER_FAILURE", 0.0)
    failures = [ValueError("once")]

    async def get(path, params=None):
        if path == "/a2a/channels" and failures:
            raise failures.pop()
        return await rig.get(path, params)

    monkeypatch.setattr(bus_mod, "_get", get)
    first = rig.post(rig.ann, "work", "@ben look")
    rig.post(rig.ben, "work", "yes", reply_to=first)
    assert (await rig.news(device, start))["pulses"] == []
    ways_now = [("agent:ann", "a2a", "agent:ben"), ("agent:ben", "a2a", "agent:ann")]
    assert ways(await rig.news(device, start)) == ways_now
    assert ways(await rig.news(device, start)) == ways_now  # and not a second time


@pytest.mark.asyncio
async def test_a_rebuild_begun_before_the_switch_is_not_kept(rig, client, monkeypatch):
    me = rig.app.state.auth.find_user("admin")["id"]
    ann = await rig.agent("amy", user_id=me)
    request = SimpleNamespace(app=rig.app)
    monkeypatch.setattr(view, "_PEOPLE_TTL", 60.0)
    built, release, real = asyncio.Event(), asyncio.Event(), view._people

    async def slow(request, owner_id):
        out = await real(request, owner_id)
        built.set()
        await release.wait()
        return out

    monkeypatch.setattr(view, "_people", slow)
    first = asyncio.ensure_future(view.people(request, me))
    await built.wait()
    assert (await client.put(f"/api/activity/agents/{ann}", json={"shown": False})).status_code == 200
    release.set()
    await first
    assert "amy" not in (await view.people(request, me)).names.values()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["revoke", "suspend"])
async def test_an_agent_that_is_stopped_is_forgotten_at_once(rig, client, monkeypatch, change):
    me = rig.app.state.auth.find_user("admin")["id"]
    ann = await rig.agent("amy", user_id=me)
    request = SimpleNamespace(app=rig.app)
    monkeypatch.setattr(view, "_PEOPLE_TTL", 60.0)
    assert "amy" in (await view.people(request, me)).names.values()
    url = f"/api/agents/registry/{ann}"
    r = await (client.delete(url) if change == "revoke" else client.post(f"{url}/suspend"))
    assert r.status_code == 200, r.text
    assert "amy" not in (await view.people(request, me)).names.values()


@pytest.mark.asyncio
async def test_seq_is_of_what_this_device_may_see(rig):
    await rig.agent("dan", user_id="u2")
    device = await rig.device()
    start = await rig.news(device, None)
    assert start["seq"] == 0
    note(rig.app.state, REQUEST, "dan", MEMORY)  # another owner's: not my number
    assert (await rig.news(device, start))["seq"] == 0
    note(rig.app.state, REQUEST, "ann", MEMORY)
    note(rig.app.state, REQUEST, "dan", MEMORY)
    data = await rig.news(device, start)
    assert [p["seq"] for p in data["pulses"]] == [data["seq"]] == [2]
    nothing = await rig.news(device, data)
    assert nothing["pulses"] == [] and nothing["seq"] == 2
    note(rig.app.state, REQUEST, "ben", MEMORY)  # misses nothing
    more = await rig.news(device, nothing)
    assert [p["from"] for p in more["pulses"]] == ["agent:ben"] and more["seq"] == 4


@pytest.mark.asyncio
async def test_seq_never_goes_back_so_nothing_comes_twice(rig):
    device = await rig.device()
    start = await rig.news(device, None)
    note(rig.app.state, REQUEST, "ann", MEMORY)
    note(rig.app.state, REQUEST, "ben", MEMORY)
    data = await rig.news(device, start)
    db = rig.app.state.agent_registry._db
    for shown in (0, 1):
        await db.execute("UPDATE agent_registry SET activity_shown = ? WHERE canonical_id = ?", (shown, rig.ben))
        await db.commit()
        data = await rig.news(device, data)
        assert data["pulses"] == [] and data["seq"] == 2


@pytest.mark.asyncio
async def test_a_number_from_before_a_restart_is_not_sent_back(rig):
    device = await rig.device()
    assert (await rig.news(device, {"boot": "other", "seq": 900}))["seq"] == 0


@pytest.mark.asyncio
async def test_a_message_the_feed_cannot_take_does_not_bring_back_the_others(monkeypatch):
    now = time.time()
    said = [{"id": 1, "ts": now, "from": "ann", "thread": "work"},
            {"id": 2, "ts": now, "from": "ann", "thread": ["not", "a", "name"]}]
    new = []

    async def get(path, params=None):
        if path == "/a2a/channels":
            return {"channels": [{"channel": "work", "members": ["ann", "ben", "cat"]}]}
        return {"messages": [m for m in new if m["ts"] >= params["since"]]}  # a bus that counts "since" in

    monkeypatch.setattr(bus_mod, "_get", get)
    monkeypatch.setattr(bus_mod, "EVERY", 0.0)
    monkeypatch.setattr(bus_mod, "_AFTER_FAILURE", 0.0)
    feed = ActivityFeed()
    reader = bus_mod.BusReader(feed)
    await reader.read([])
    new.extend(said)
    await reader.read([])
    await reader.read([])
    assert len(feed.pulses()) == 1
