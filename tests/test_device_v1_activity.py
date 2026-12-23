"""GET /api/device/v1/activity: who turned to whom, only names and times, and
only between agents of the owner who asks. The A2A bus is faked."""
from __future__ import annotations

import json
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos import device_agents
from tinyagentos.activity import bus as bus_mod
from tinyagentos.activity import view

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

    async def seen(since):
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
        ("agent:ben", "a2a", "agent:ann"),  # an answer goes to who asked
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
    from tinyagentos.activity.feed import ANSWER, MEMORY, REQUEST, SAVE, note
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
    from types import SimpleNamespace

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
