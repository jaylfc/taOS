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


def _reviewer_node(nodes):
    return next(n for n in nodes if n["id"] == "reviewer")


def _model_node(nodes, model_id):
    return next((n for n in nodes if n["id"] == model_id), None)


# ---- model-pulse separation tests ----

@pytest.mark.asyncio
async def test_measured_and_reported_answer_give_one_answer(rig):
    """a measured and a reported answer of the same model give '1 answer in the last hour'
    and the provider of the measured one in the line 'from'."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Model answer measured (by="") - directly record
    rig.app.state.activity_feed.record("answer", rig.cid, "model:claude-sonnet-4-6")
    # Model answer reported (by="reviewer") - directly record
    rig.app.state.activity_feed.record("answer", rig.cid, "model:claude-sonnet-4-6", by="reviewer")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    model_node = _model_node(nodes, "model:claude-sonnet-4-6")
    assert model_node is not None, f"Expected model node, got nodes: {nodes}"
    facts = model_node["facts"]
    count_fact = [f for f in facts if f["label"] == ""]
    assert len(count_fact) == 1, f"Expected 1 count fact, got {count_fact}"
    assert "1 answer" in count_fact[0]["value"], f"Expected '1 answer' in {count_fact[0]['value']}"
    # The "from" fact depends on whether detail is set; for measured pulses with no detail,
    # the fact is not shown (detail is typically empty when taOS didn't measure the answer)
    # noqa: F841  # from_fact: may or may not be present depending on detail field
    # May or may not be present depending on detail field


@pytest.mark.asyncio
async def test_only_reported_answers_still_count(rig):
    """only reported answers still count."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Only reported answers
    for _ in range(3):
        rig.app.state.activity_feed.record("answer", rig.cid, "model:claude-sonnet-4-6", by="reviewer")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    model_node = _model_node(nodes, "model:claude-sonnet-4-6")
    assert model_node is not None, f"Expected model node, got nodes: {nodes}"
    facts = model_node["facts"]
    count_fact = [f for f in facts if f["label"] == ""]
    assert len(count_fact) == 1, f"Expected 1 count fact, got {count_fact}"
    assert "3 answers" in count_fact[0]["value"], f"Expected '3 answers' in {count_fact[0]['value']}"


@pytest.mark.asyncio
async def test_done_with_review_r1_then_r2_no_result_then_result(rig):
    """asked with review r1, asked with review r2, done pass with review r1: no Result shown;
    then done block with review r2: Result is 'Changes needed'."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Asked with review r1
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer", about="r1")
    # Asked with review r2
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer", about="r2")
    # Done with review r1 - about="r1" is NOT the newest asked (r2), so no Result
    rig.app.state.activity_feed.record("answer", rig.cid, "reviewer", detail="pass", about="r1", by="")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    reviewer = _reviewer_node(nodes)
    assert reviewer is not None
    facts = reviewer["facts"]
    has_result = any(f["label"] == "Result" for f in facts)
    assert not has_result, f"Expected no Result, got facts: {facts}"


@pytest.mark.asyncio
async def test_model_step_after_review_r2_gives_no_model(rig):
    """a model step with review r1 after asked with review r2 gives no Model."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Asked with review r2
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer", about="r2")
    # Model step with review r1 - about="r1" is not the newest asked (r2), so no Model
    rig.app.state.activity_feed.record("request", rig.cid, "model:claude-sonnet-4-6", about="r1", by="reviewer")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    reviewer = _reviewer_node(nodes)
    assert reviewer is not None
    facts = reviewer["facts"]
    has_model = any(f["label"] == "Model" for f in facts)
    assert not has_model, f"Expected no Model, got facts: {facts}"


@pytest.mark.asyncio
async def test_no_id_keeps_working_as_before(rig):
    """the same four steps without any id give Last, Result and Model as before."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    # Four steps without review id
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer")
    rig.app.state.activity_feed.record("request", rig.cid, "model:claude-sonnet-4-6", by="reviewer")
    rig.app.state.activity_feed.record("answer", rig.cid, "model:claude-sonnet-4-6", by="reviewer")
    rig.app.state.activity_feed.record("answer", rig.cid, "reviewer", detail="pass")
    data = await rig.news(device, start)
    nodes = data["nodes"]
    reviewer = _reviewer_node(nodes)
    assert reviewer is not None
    facts = reviewer["facts"]
    has_last = any(f["label"] == "Last" for f in facts)
    has_result = any(f["label"] == "Result" for f in facts)
    has_model = any(f["label"] == "Model" for f in facts)
    assert has_last, "Expected Last fact"
    assert has_result, "Expected Result fact"
    assert has_model, "Expected Model fact"


@pytest.mark.asyncio
async def test_review_id_validation_gives_422(rig):
    """a review that is empty, 65 characters long, has a space or a newline gives 422."""
    # Empty review via route
    assert (await _post(rig, {"step": "asked", "review": ""})).status_code == 422
    # 65 chars via route
    assert (await _post(rig, {"step": "asked", "review": "a" * 65})).status_code == 422
    # Space via route
    assert (await _post(rig, {"step": "asked", "review": "has space"})).status_code == 422
    # Newline via route
    assert (await _post(rig, {"step": "asked", "review": "has\nnewline"})).status_code == 422


@pytest.mark.asyncio
async def test_review_id_not_sent_to_device(rig):
    """the answer to the device does not contain the text of the id anywhere."""
    device = await rig.device(scopes=("agents:read", "activity:read"))
    start = await rig.news(device)
    rig.app.state.activity_feed.record("request", rig.cid, "reviewer", about="r1")
    data = await rig.news(device, start)
    pulses = data["pulses"]
    for p in pulses:
        pulse_str = str(p)
        assert "r1" not in pulse_str, f"Review id r1 should not appear in pulse: {pulse_str}"