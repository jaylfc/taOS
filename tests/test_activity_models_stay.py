"""A model stays on the screensavers as long as the agent or service that uses
it (tsk-5bddp2): a model has a node when it was asked in the last hour OR it is
the newest model of its (agent, route) for an agent the owner shows. Read
through the real GET /api/device/v1/activity, never only the function.
"""
from __future__ import annotations

import asyncio
import time

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tinyagentos import device_agents
from tinyagentos.activity import bus as bus_mod
from tinyagentos.activity import view
from tinyagentos.activity.feed import ActivityFeed
from tinyagentos.activity.models import PREFIX
from tinyagentos.activity.model_switches import note_use

DEVICE = "/api/device/v1/activity"


class Rig:
    def __init__(self, app):
        self.app = app

    async def agent(self, handle, user_id="u1", shown=1, status="active"):
        rec = await self.app.state.agent_registry.register(
            framework="claude-code", display_name=handle, user_id=user_id, origin="external-selfjoin",
            handle="@" + handle, allow_reserved=True, allow_taos_team_prefix=True)
        cid = rec["canonical_id"]
        if rec["status"] != "active" and status == "active":
            await self.app.state.agent_registry.set_status(cid, "active")
        elif status != "active":
            await self.app.state.agent_registry.set_status(cid, status)
        db = self.app.state.agent_registry._db
        await db.execute("UPDATE agent_registry SET activity_shown = ? WHERE canonical_id = ?", (shown, cid))
        await db.commit()
        return cid

    async def device(self, user_id="u1", scopes=("agents:read", "activity:read")):
        d = await self.app.state.device_store.register(user_id=user_id, platform="ios")
        await self.app.state.device_store.set_scopes(d["device_id"], list(scopes))
        return d

    async def ask(self, device):
        async with AsyncClient(transport=ASGITransport(app=self.app), base_url="http://testserver:6969") as c:
            r = await c.get(DEVICE, params={"boot": self.app.state.activity_feed.boot, "after": "0"},
                            headers={"Authorization": f"Bearer {device['scoped_token']}"})
        assert r.status_code == 200, r.text
        return r.json()

    async def use(self, owner, cid, model, route="session", at=None):
        """One stored use, as a coding session would note it. Passes route only
        once note_use takes it, so the file is RED on dev for the behaviour, not
        for a call signature."""
        import inspect
        at = at if at is not None else time.time()
        if "route" in inspect.signature(note_use).parameters:
            await note_use(self.app.state, owner, cid, model, at, route)
        else:
            await note_use(self.app.state, owner, cid, model, at)
        tasks = list(self.app.state._background_tasks)
        if tasks:
            await asyncio.gather(*tasks)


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
    monkeypatch.setattr(bus_mod, "_get", seen)
    return r


def _models(data):
    return {n["id"]: n for n in data["nodes"] if n["kind"] == "model"}


@pytest.mark.asyncio
async def test_a_model_stays_two_hours_after_the_last_answer(rig):
    """A stored use of the last two hours still holds the node through its agent."""
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    await rig.use("u1", ann, "model:stay", "session", at=time.time() - 2 * 3600)
    data = await rig.ask(await rig.device())
    assert PREFIX + "model:stay" in _models(data), "the model left though its agent still uses it"


@pytest.mark.asyncio
async def test_a_model_stays_with_an_empty_feed_after_a_restart(rig):
    """After a controller restart the feed is empty; a stored use still holds the node."""
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    await rig.use("u1", ann, "model:restart", "session")
    rig.app.state.activity_feed = ActivityFeed()  # a restart: no pulses in memory
    data = await rig.ask(await rig.device())
    assert PREFIX + "model:restart" in _models(data), "the model left after a restart"


@pytest.mark.asyncio
async def test_a_changed_model_keeps_the_new_and_lets_the_old_go_after_its_hour(rig):
    """The newest model of the (agent, route) stays; an older one leaves after its hour."""
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    now = time.time()
    await rig.use("u1", ann, "model:old", "session", at=now - 2 * 3600)  # two hours ago, not newest
    await rig.use("u1", ann, "model:new", "session", at=now)
    data = await rig.ask(await rig.device())
    models = _models(data)
    assert PREFIX + "model:new" in models, "the newest model of the agent left"
    assert PREFIX + "model:old" not in models, "an older model stayed past its hour"


@pytest.mark.asyncio
async def test_a_review_model_and_the_agents_own_model_are_both_there(rig):
    """A review model does not push out the agent's own model: the route differs."""
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    await rig.use("u1", ann, "model:own", "session")
    await rig.use("u1", ann, "model:review", "review")
    data = await rig.ask(await rig.device())
    models = _models(data)
    assert PREFIX + "model:own" in models and PREFIX + "model:review" in models


@pytest.mark.asyncio
async def test_a_hidden_model_has_no_node(rig):
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    await rig.use("u1", ann, "model:hidden", "session")
    # hide it through the real switch table
    from tinyagentos.activity.model_switches import set_off
    await set_off(rig.app.state.agent_registry, "u1", "model:hidden", False)
    data = await rig.ask(await rig.device())
    assert PREFIX + "model:hidden" not in _models(data), "a hidden model still has a node"


@pytest.mark.asyncio
async def test_an_agent_switched_off_takes_its_model_with_it(rig):
    """Rule (b): a model whose agents are all switched off has no node."""
    ann = await rig.agent("ann", shown=0)  # not shown
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    await rig.use("u1", ann, "model:offagent", "session")
    data = await rig.ask(await rig.device())
    assert PREFIX + "model:offagent" not in _models(data), "a model of an unshown agent still has a node"


@pytest.mark.asyncio
async def test_another_owner_models_are_never_shown(rig):
    await rig.agent("ann", user_id="u1")
    await rig.agent("dan", user_id="u2")
    dan = (await rig.app.state.agent_registry.list_for_user("u2", status="active"))[0]["canonical_id"]
    rig.app.state.config.agents = [{"name": "dan", "user_id": "u2", "registry_canonical_id": dan}]
    await rig.use("u2", dan, "model:theirs", "session")
    data = await rig.ask(await rig.device())  # u1's device
    assert PREFIX + "model:theirs" not in _models(data), "another owner's model showed"


@pytest.mark.asyncio
async def test_the_reviewer_stays_while_a_review_use_is_stored(rig):
    """The Reviewer node stays while the owner has any route-'review' use for a
    shown agent; without a review in the last hour its facts are empty."""
    from tinyagentos.activity.feed import REVIEWER
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    await rig.use("u1", ann, "model:rev", "review", at=time.time() - 2 * 3600)
    data = await rig.ask(await rig.device())
    reviewer = [n for n in data["nodes"] if n["id"] == REVIEWER]
    assert reviewer, "the Reviewer node left though a review use is stored"
    assert reviewer[0]["facts"] == [], "a review older than the hour must have empty facts"


@pytest.mark.asyncio
async def test_an_old_table_is_upgraded_and_keeps_its_rows(rig):
    """A database made with the old table (no route column) is upgraded in place, no row lost."""
    db = rig.app.state.agent_registry._db
    await db.executescript("DROP TABLE IF EXISTS activity_model_use;")
    await db.executescript(
        "CREATE TABLE activity_model_use ("
        " user_id TEXT NOT NULL, model TEXT NOT NULL, canonical_id TEXT NOT NULL,"
        " last_at REAL NOT NULL, PRIMARY KEY (user_id, model, canonical_id));")
    await db.execute(
        "INSERT INTO activity_model_use (user_id, model, canonical_id, last_at) VALUES (?,?,?,?)",
        ("u1", "model:old", "cid-ann", 12345.0))
    await db.commit()
    from tinyagentos.activity.model_switches import ensure_tables
    await ensure_tables(db)  # upgrades in place
    cols = {r[1] for r in await (await db.execute("PRAGMA table_info(activity_model_use)")).fetchall()}
    assert "route" in cols, "the route column was not added"
    rows = [tuple(r) for r in (await (await db.execute(
        "SELECT user_id, model, canonical_id, last_at, route FROM activity_model_use")).fetchall())]
    assert ("u1", "model:old", "cid-ann", 12345.0, "") in rows, "the old row was lost"