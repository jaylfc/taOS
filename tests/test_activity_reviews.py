from __future__ import annotations

import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos import device_agents
from tinyagentos.activity import bus as bus_mod
from tinyagentos.activity import view
from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.app import create_app


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class Rig:
    def __init__(self, app, token, canonical_id):
        self.app = app
        self.token = token
        self.cid = canonical_id
        self.messages = []
        self.rooms = {}

    async def get(self, path, params=None):
        if path == "/a2a/channels":
            return {"channels": [{"channel": c, "members": m} for c, m in self.rooms.items()]}
        if "thread" in params:
            return {"messages": []}
        return {"messages": []}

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

    async def device(self, user_id="u1", scopes=("agents:read",)):
        d = await self.app.state.device_store.register(user_id=user_id, platform="ios")
        await self.app.state.device_store.set_scopes(d["device_id"], list(scopes))
        return d

    async def news(self, device, place=None):
        params = {"boot": place["boot"], "after": place["seq"]} if place else {}
        async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://testserver:6969") as c:
            r = await c.get("/api/device/v1/activity", params=params,
                            headers={"Authorization": f"Bearer {device['scoped_token']}"})
        assert r.status_code == 200, r.text
        return r.json()


@pytest_asyncio.fixture
async def rig(tmp_path, monkeypatch):
    app = create_app(data_dir=tmp_path / "data")
    if app.state.agent_registry._db is None:
        await app.state.agent_registry.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    rec = await app.state.agent_registry.register(
        framework="claude-code", display_name="ann", user_id="u1", origin="external-selfjoin",
        handle="@ann", allow_reserved=True, allow_taos_team_prefix=True)
    await app.state.agent_registry.set_status(rec["canonical_id"], "active")
    db = app.state.agent_registry._db
    await db.execute("UPDATE agent_registry SET activity_shown = 1 WHERE canonical_id = ?", (rec["canonical_id"],))
    await db.commit()
    private_pem, _ = app.state.agent_registry_keypair
    token = mint_registry_token(rec["canonical_id"], private_pem)
    r = Rig(app, token, rec["canonical_id"])

    async def seen(since, headers=None):
        rows = await app.state.agent_registry.list_all()
        return [{"from": row["canonical_id"], "ts": time.time()} for row in rows]

    monkeypatch.setattr(device_agents, "_fetch_bus", seen)
    monkeypatch.setattr(device_agents, "_BUS_TTL_S", 0.0)
    monkeypatch.setattr(view, "_PEOPLE_TTL", 0.0)
    monkeypatch.setattr(bus_mod, "EVERY", 0.0)
    monkeypatch.setattr(bus_mod, "_get", r.get)
    r.rooms["work"] = [r.cid]
    async with app.router.lifespan_context(app):
        yield r


async def _post(rig, body, token=None):
    async with AsyncClient(transport=ASGITransport(app=rig.app), base_url="http://testserver:6969") as c:
        return await c.post("/api/activity/reviews", json=body, headers=_headers(token or rig.token))


@pytest.mark.asyncio
async def test_review_steps_make_ordered_lines(rig):
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    for body in [
        {"step": "asked"},
        {"step": "model_asked", "model": "claude-sonnet-4-6"},
        {"step": "model_answered", "model": "claude-sonnet-4-6"},
        {"step": "done", "result": "pass"},
    ]:
        r = await _post(rig, body)
        assert r.status_code == 204, r.text
    data = await rig.news(device, start)
    kinds = [(p["kind"], p["from"], p["to"]) for p in data["pulses"]]
    assert kinds == [
        ("request", "agent:ann", "reviewer"),
        ("request", "reviewer", "model:claude-sonnet-4-6"),
        ("answer", "model:claude-sonnet-4-6", "reviewer"),
        ("answer", "reviewer", "agent:ann"),
    ]
    reviewer = next(n for n in data["nodes"] if n["id"] == "reviewer")
    assert reviewer["facts"] == [
        {"label": "Last", "value": "ann"},
        {"label": "Result", "value": "Passed"},
        {"label": "Model", "value": "Sonnet"},
    ]


@pytest.mark.asyncio
async def test_a_home_without_a_review_has_no_reviewer(rig):
    device = await rig.device(scopes=("agents:read", "activity:read"))
    assert [n["id"] for n in (await rig.news(device))["nodes"]] == ["a2a", "memory"]


@pytest.mark.asyncio
async def test_a_new_review_does_not_show_the_result_or_model_of_the_one_before(rig):
    device = await rig.device(scopes=("agents:read", "activity:read"))
    model = {"step": "model_asked", "model": "claude-sonnet-4-6"}
    for body in [{"step": "asked"}, model, {"step": "done", "result": "block"}, {"step": "asked"}]:
        assert (await _post(rig, body)).status_code == 204
    reviewer = next(n for n in (await rig.news(device))["nodes"] if n["id"] == "reviewer")
    assert reviewer["facts"] == [{"label": "Last", "value": "ann"}]
    assert (await _post(rig, model)).status_code == 204
    reviewer = next(n for n in (await rig.news(device))["nodes"] if n["id"] == "reviewer")
    assert reviewer["facts"] == [{"label": "Last", "value": "ann"}, {"label": "Model", "value": "Sonnet"}]


@pytest.mark.asyncio
async def test_the_place_stays_as_long_as_its_newest_line_also_one_to_a_model(rig):
    with_models = await rig.device(scopes=("agents:read", "activity:read"))
    without = await rig.device(scopes=("agents:read",))
    now, feed = time.time(), rig.app.state.activity_feed
    feed.record("request", rig.cid, "reviewer", at=now - 3700)
    feed.record("request", rig.cid, "model:claude-sonnet-4-6", at=now - 60, by="reviewer")
    reviewer = next(n for n in (await rig.news(with_models))["nodes"] if n["id"] == "reviewer")
    assert reviewer["last"] == now - 60
    assert reviewer["facts"] == [{"label": "Model", "value": "Sonnet"}]
    assert not any(n["id"] == "reviewer" for n in (await rig.news(without))["nodes"])


@pytest.mark.asyncio
async def test_turned_off_agent_leaves_no_trace(rig):
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    for body in [{"step": "asked"}, {"step": "model_asked", "model": "claude-sonnet-4-6"}]:
        assert (await _post(rig, body)).status_code == 204
    db = rig.app.state.agent_registry._db
    await db.execute("UPDATE agent_registry SET activity_shown = 0 WHERE canonical_id = ?", (rig.cid,))
    await db.commit()
    data = await rig.news(device, start)
    assert data["pulses"] == []
    assert not any(n["id"] == "reviewer" for n in data["nodes"])
    assert not any(n["kind"] == "model" for n in data["nodes"])


@pytest.mark.asyncio
async def test_other_owner_agent_hidden(rig):
    rec = await rig.app.state.agent_registry.register(
        framework="claude-code", display_name="bob", user_id="u2", origin="external-selfjoin",
        handle="@bob", allow_reserved=True, allow_taos_team_prefix=True)
    await rig.app.state.agent_registry.set_status(rec["canonical_id"], "active")
    db = rig.app.state.agent_registry._db
    await db.execute("UPDATE agent_registry SET activity_shown = 1 WHERE canonical_id = ?", (rec["canonical_id"],))
    await db.commit()
    private_pem, _ = rig.app.state.agent_registry_keypair
    other_token = mint_registry_token(rec["canonical_id"], private_pem)

    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    r = await _post(rig, {"step": "asked"}, token=other_token)
    assert r.status_code == 204
    data = await rig.news(device, start)
    assert data["pulses"] == []
    assert not any(n["id"] == "reviewer" for n in data["nodes"])


@pytest.mark.asyncio
async def test_no_model_right_hides_model_lines_but_keeps_agent_lines(rig):
    device = await rig.device(scopes=("agents:read",))  # no activity:read
    start = await rig.news(device)
    for body in [
        {"step": "asked"},
        {"step": "model_asked", "model": "claude-sonnet-4-6"},
        {"step": "model_answered", "model": "claude-sonnet-4-6"},
        {"step": "done", "result": "block"},
    ]:
        assert (await _post(rig, body)).status_code == 204
    data = await rig.news(device, start)
    assert [(p["from"], p["to"]) for p in data["pulses"]] == [
        ("agent:ann", "reviewer"),
        ("reviewer", "agent:ann"),
    ]
    reviewer = next(n for n in data["nodes"] if n["id"] == "reviewer")
    assert reviewer["facts"] == [
        {"label": "Last", "value": "ann"},
        {"label": "Result", "value": "Changes needed"},
    ]
    assert not any(n["kind"] == "model" for n in data["nodes"])


@pytest.mark.asyncio
async def test_reviewer_node_gone_after_an_hour(rig, monkeypatch):
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    assert (await _post(rig, {"step": "asked"})).status_code == 204
    data = await rig.news(device, start)
    assert any(n["id"] == "reviewer" for n in data["nodes"])
    old = time.time() + 4000
    monkeypatch.setattr(view.time, "time", lambda: old)
    monkeypatch.setattr(time, "time", lambda: old)  # feed uses time module
    data2 = await rig.news(device, start)
    assert not any(n["id"] == "reviewer" for n in data2["nodes"])


@pytest.mark.asyncio
async def test_reviewer_facts_after_asked_and_each_result(rig):
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    assert (await _post(rig, {"step": "asked"})).status_code == 204
    data = await rig.news(device, start)
    reviewer = next(n for n in data["nodes"] if n["id"] == "reviewer")
    assert reviewer["facts"] == [{"label": "Last", "value": "ann"}]

    assert (await _post(rig, {"step": "done", "result": "none"})).status_code == 204
    data = await rig.news(device, data)
    reviewer = next(n for n in data["nodes"] if n["id"] == "reviewer")
    assert reviewer["facts"][-1] == {"label": "Result", "value": "No result"}

    # new review with pass
    assert (await _post(rig, {"step": "asked"})).status_code == 204
    assert (await _post(rig, {"step": "done", "result": "pass"})).status_code == 204
    data = await rig.news(device, data)
    reviewer = next(n for n in data["nodes"] if n["id"] == "reviewer")
    assert {"label": "Result", "value": "Passed"} in reviewer["facts"]

    assert (await _post(rig, {"step": "asked"})).status_code == 204
    assert (await _post(rig, {"step": "done", "result": "block"})).status_code == 204
    data = await rig.news(device, data)
    reviewer = next(n for n in data["nodes"] if n["id"] == "reviewer")
    assert {"label": "Result", "value": "Changes needed"} in reviewer["facts"]


@pytest.mark.asyncio
async def test_route_refusals(rig):
    # no token
    async with AsyncClient(transport=ASGITransport(app=rig.app), base_url="http://testserver:6969") as c:
        r = await c.post("/api/activity/reviews", json={"step": "asked"})
    assert r.status_code == 401

    # device token
    device = await rig.device()
    async with AsyncClient(transport=ASGITransport(app=rig.app), base_url="http://testserver:6969") as c:
        r = await c.post("/api/activity/reviews", json={"step": "asked"},
                         headers=_headers(device["scoped_token"]))
    assert r.status_code in (401, 403)

    # extra field
    assert (await _post(rig, {"step": "asked", "title": "x"})).status_code == 422
    # model with asked
    assert (await _post(rig, {"step": "asked", "model": "gpt-5"})).status_code == 422
    # missing result with done
    assert (await _post(rig, {"step": "done"})).status_code == 422
    # 121 chars
    assert (await _post(rig, {"step": "model_asked", "model": "a" * 121})).status_code == 422
    # bad model chars
    assert (await _post(rig, {"step": "model_asked", "model": "bad model!"})).status_code == 422
    # result on model step
    assert (await _post(rig, {"step": "model_asked", "model": "ok", "result": "pass"})).status_code == 422
    # result on asked
    assert (await _post(rig, {"step": "asked", "result": "pass"})).status_code == 422
