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

    async def device(self, user_id="u1", scopes=("agents:read", "activity:read", "sessions:read")):
        # sessions:read is in the default now: rule (b) keeps the session and ''
        # routes only with it (16786 point 1), so the stay tests that assert a
        # stored session model asks a device that may see it. The security tests
        # build an explicit device WITHOUT it.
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
async def test_an_old_database_is_copied_into_the_route_table_and_left_unchanged(rig):
    """16787(a): a database from dev (old table, no route column) opens; every row
    is there in activity_model_use_route as route '', and the old table is
    unchanged -- still three columns, still the same rows."""
    db = rig.app.state.agent_registry._db
    await db.executescript("DROP TABLE IF EXISTS activity_model_use; DROP TABLE IF EXISTS activity_model_use_route;")
    await db.executescript(
        "CREATE TABLE activity_model_use ("
        " user_id TEXT NOT NULL, model TEXT NOT NULL, canonical_id TEXT NOT NULL,"
        " last_at REAL NOT NULL, PRIMARY KEY (user_id, model, canonical_id));")
    await db.execute("INSERT INTO activity_model_use VALUES (?,?,?,?)", ("u1", "model:old", "cid-ann", 12345.0))
    await db.commit()
    from tinyagentos.activity.model_switches import ensure_tables
    await ensure_tables(db)
    old_cols = [r[1] for r in await (await db.execute("PRAGMA table_info(activity_model_use)")).fetchall()]
    assert old_cols == ["user_id", "model", "canonical_id", "last_at"], (
        f"the old table changed shape: {old_cols}")
    old_rows = [tuple(r) for r in await (await db.execute(
        "SELECT user_id, model, canonical_id, last_at FROM activity_model_use")).fetchall()]
    assert ("u1", "model:old", "cid-ann", 12345.0) in old_rows, "the old row was lost"
    new_rows = [tuple(r) for r in await (await db.execute(
        "SELECT user_id, model, canonical_id, route, last_at FROM activity_model_use_route")).fetchall()]
    assert ("u1", "model:old", "cid-ann", "", 12345.0) in new_rows, (
        "the old row was not copied into the route table as route ''")


@pytest.mark.asyncio
async def test_opening_twice_gives_the_same_rows(rig):
    """16787(b): two openers of the same old database do no harm -- the copy is
    idempotent, the rows are the same after the second start."""
    db = rig.app.state.agent_registry._db
    await db.executescript("DROP TABLE IF EXISTS activity_model_use; DROP TABLE IF EXISTS activity_model_use_route;")
    await db.executescript(
        "CREATE TABLE activity_model_use ("
        " user_id TEXT NOT NULL, model TEXT NOT NULL, canonical_id TEXT NOT NULL,"
        " last_at REAL NOT NULL, PRIMARY KEY (user_id, model, canonical_id));")
    await db.execute("INSERT INTO activity_model_use VALUES (?,?,?,?)", ("u1", "model:old", "cid-ann", 12345.0))
    await db.commit()
    from tinyagentos.activity.model_switches import ensure_tables
    await ensure_tables(db)
    first = [tuple(r) for r in await (await db.execute(
        "SELECT user_id, model, canonical_id, route, last_at FROM activity_model_use_route ORDER BY model")).fetchall()]
    await ensure_tables(db)  # a second start
    second = [tuple(r) for r in await (await db.execute(
        "SELECT user_id, model, canonical_id, route, last_at FROM activity_model_use_route ORDER BY model")).fetchall()]
    assert first == second, "opening twice changed the rows"
    assert len(first) == 1, f"the copy is not idempotent: {first}"


@pytest.mark.asyncio
async def test_an_old_program_row_written_afterwards_is_seen_at_the_next_start(rig):
    """16787(c): after the new program has run, an old program (brought back by a
    rollback) writes its upsert into the OLD table; the next start copies that row
    into the route table, so it is seen."""
    db = rig.app.state.agent_registry._db
    from tinyagentos.activity.model_switches import ensure_tables
    await ensure_tables(db)  # the new program's tables, fresh and empty
    # An old program's upsert, ON CONFLICT over the three old columns, into the OLD table.
    await db.execute(
        "INSERT INTO activity_model_use (user_id, model, canonical_id, last_at) VALUES (?,?,?,?) "
        "ON CONFLICT(user_id, model, canonical_id) DO UPDATE SET last_at = MAX(last_at, excluded.last_at)",
        ("u1", "model:rollback", "cid-ann", 999.0))
    await db.commit()
    cur = await db.execute(
        "SELECT COUNT(*) FROM activity_model_use_route WHERE model = 'model:rollback'")
    seen_before = (await cur.fetchone())[0]
    assert seen_before == 0, "the old table's row leaked into the route table without a start"
    await ensure_tables(db)  # the next start of the new program
    seen = [tuple(r) for r in await (await db.execute(
        "SELECT user_id, model, canonical_id, route, last_at FROM activity_model_use_route")).fetchall()]
    assert ("u1", "model:rollback", "cid-ann", "", 999.0) in seen, (
        "a row an old program wrote during a rollback was not seen after the next start")


@pytest.mark.asyncio
async def test_a_fresh_database_has_both_tables_and_no_rows(rig):
    """16788(b): a fresh install gets the old table (dev shape) AND the route
    table, both empty; the copy of nothing changes nothing."""
    db = rig.app.state.agent_registry._db
    names = {r[0] for r in await (await db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'activity_model_use%'")).fetchall()}
    assert {"activity_model_use", "activity_model_use_route"} <= names, f"missing a table: {names}"
    old_cols = [r[1] for r in await (await db.execute("PRAGMA table_info(activity_model_use)")).fetchall()]
    assert "route" not in old_cols, "the fresh old table must keep the dev shape (no route column)"
    for table in ("activity_model_use", "activity_model_use_route"):
        n = (await (await db.execute(f"SELECT COUNT(*) FROM {table}")).fetchone())[0]
        assert n == 0, f"{table} is not empty on a fresh install: {n} rows"


@pytest.mark.asyncio
async def test_thirteen_agents_show_twelve_models_the_oldest_gone(rig):
    """16786 point 6: at most 12 model nodes. Thirteen agents each the newest of
    their own (agent, route); the oldest model leaves, the twelve ids stay sorted."""
    names = [f"a{i:02d}" for i in range(13)]
    agents = [await rig.agent("a-" + n) for n in names]
    rig.app.state.config.agents = [
        {"name": "a-" + n, "user_id": "u1", "registry_canonical_id": c} for n, c in zip(names, agents)
    ]
    now = time.time()
    for i, (name, cid) in enumerate(zip(names, agents)):
        await rig.use("u1", cid, f"model:{name}", "session", at=now - i)  # a00 newest ... a12 oldest
    data = await rig.ask(await rig.device())
    ids = [n["id"] for n in data["nodes"] if n["kind"] == "model"]
    assert len(ids) == 12, f"expected twelve model nodes, got {len(ids)}: {ids}"
    assert PREFIX + "model:a12" not in ids, "the oldest model did not leave"
    assert ids == sorted(ids), f"the model nodes are not sorted by id: {ids}"


@pytest.mark.asyncio
async def test_a_sessions_read_device_keeps_the_model_a_plain_device_must_not(rig):
    """16786 point 1 (SECURITY): rule (b) needs SESSIONS_READ for the session and
    '' routes. A device without it must not see a stored session model's node;
    one with it does."""
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    await rig.use("u1", ann, "model:secret", "session", at=time.time())
    plain = await rig.device(scopes=("agents:read", "activity:read"))  # no sessions:read
    with_sessions = await rig.device(scopes=("agents:read", "activity:read", "sessions:read"))
    assert PREFIX + "model:secret" not in _models(await rig.ask(plain)), (
        "a device without sessions:read kept a stored session model's node")
    assert PREFIX + "model:secret" in _models(await rig.ask(with_sessions)), (
        "a device with sessions:read lost the model it should keep")


@pytest.mark.asyncio
async def test_a_gateway_model_is_kept_without_sessions_read(rig):
    """16786 point 1: the gateway and review routes are NOT gated by SESSIONS_READ
    -- only session and '' are. A gateway model stays for a plain device."""
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    await rig.use("u1", ann, "model:gw", "gateway", at=time.time())
    plain = await rig.device(scopes=("agents:read", "activity:read"))
    assert PREFIX + "model:gw" in _models(await rig.ask(plain)), (
        "a gateway model was dropped though its route is not session or ''")


@pytest.mark.asyncio
async def test_the_twelve_are_returned_sorted_by_model_id(rig):
    """MUST 1: the picture's nodes must not change places on every answer. The
    old code returned sorted(short_names(...).items()), always the same order;
    the recency pick must not leak into the order. Choose the 12 by recency,
    then return them sorted by model id.

    Nine agents, each the newest of its own (agent, route), asked in an order
    that is NOT alphabetical, so rule (b) holds all nine and the picture shows
    nine nodes whose order must not depend on who was asked last."""
    names = ["zeta", "alpha", "mike", "bravo", "yankee", "charlie", "delta", "foxtrot", "golf"]
    agents = [await rig.agent("a-" + n) for n in names]
    rig.app.state.config.agents = [
        {"name": "a-" + n, "user_id": "u1", "registry_canonical_id": c} for n, c in zip(names, agents)
    ]
    now = time.time()
    for i, (name, cid) in enumerate(zip(names, agents)):
        await rig.use("u1", cid, f"model:{name}", "session", at=now - i)
    data = await rig.ask(await rig.device())
    ids = [n["id"] for n in data["nodes"] if n["kind"] == "model"]
    assert len(ids) == 9, f"expected nine model nodes, got {len(ids)}: {ids}"
    assert ids == sorted(ids), f"the model nodes are not sorted by id: {ids}"


@pytest.mark.asyncio
async def test_an_empty_route_row_stops_counting_once_a_real_route_row_exists(rig):
    """MUST 2: a '' row from before the upgrade may count for rule (b) only while
    that agent has no row with a real route. Once ann has a 'session' row, the
    old '' row of the same (agent, '') must not hold a model forever."""
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    now = time.time()
    # An old '' row (pre-upgrade shape) for model:legacy, two hours ago.
    await rig.use("u1", ann, "model:legacy", "", at=now - 2 * 3600)
    # A real 'session' row for model:current, now. Same agent.
    await rig.use("u1", ann, "model:current", "session", at=now)
    data = await rig.ask(await rig.device())
    models = _models(data)
    assert PREFIX + "model:current" in models, "the agent's current model left"
    assert PREFIX + "model:legacy" not in models, (
        "the '' row still counts for rule (b) though the agent has a real-route row")


@pytest.mark.asyncio
async def test_hiding_the_newest_does_not_promote_last_weeks_model(rig):
    """MUST 3: the hidden check must stand AFTER the choice of the newest. Hide
    the agent's current model and last week's model must NOT come back in its
    place."""
    ann = await rig.agent("ann")
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    now = time.time()
    await rig.use("u1", ann, "model:lastweek", "session", at=now - 7 * 24 * 3600)
    await rig.use("u1", ann, "model:current", "session", at=now)
    from tinyagentos.activity.model_switches import set_off
    await set_off(rig.app.state.agent_registry, "u1", "model:current", False)
    data = await rig.ask(await rig.device())
    models = _models(data)
    assert PREFIX + "model:current" not in models, "the hidden model still has a node"
    assert PREFIX + "model:lastweek" not in models, (
        "hiding the newest promoted last week's model into its place")


@pytest.mark.asyncio
async def test_stored_last_ignores_agents_that_are_not_shown(rig):
    """SMALL 4: stored_last must not read uses of agents that are not shown, so
    their time cannot leak into `last`. Take qualify[model]."""
    ann = await rig.agent("ann", shown=1)
    bob = await rig.agent("bob", shown=0)  # not shown
    rig.app.state.config.agents = [{"name": "ann", "user_id": "u1", "registry_canonical_id": ann}]
    now = time.time()
    # ann's own model, asked two hours ago (no pulse), so its `last` comes from
    # storage. bob (unshown) used the SAME model far more recently; that must not
    # leak into ann's node `last`.
    await rig.use("u1", ann, "model:shared", "session", at=now - 2 * 3600)
    await rig.use("u1", bob, "model:shared", "session", at=now - 60)
    rig.app.state.activity_feed = ActivityFeed()  # no pulses in memory
    data = await rig.ask(await rig.device())
    models = _models(data)
    node = models.get(PREFIX + "model:shared")
    assert node is not None, "the shown agent's model left"
    # `last` must be ann's stored time (two hours ago), not bob's newer one.
    assert node["last"] <= now - 2 * 3600 + 5, (
        f"an unshown agent's use leaked into last: {node['last']}")


@pytest.mark.asyncio
async def test_the_reviewer_sends_its_stored_last_at_not_a_null(rig):
    """16786 point 6 + SMALL 6: the Reviewer node sends its stored last_at (the
    NEWEST stored review use over the shown agents), not None, so the web, the
    native saver and Slate all read a real time."""
    from tinyagentos.activity.feed import REVIEWER
    ann = await rig.agent("ann")
    ben = await rig.agent("ben")  # a second shown agent, with a newer review
    rig.app.state.config.agents = [
        {"name": "ann", "user_id": "u1", "registry_canonical_id": ann},
        {"name": "ben", "user_id": "u1", "registry_canonical_id": ben},
    ]
    older = time.time() - 3 * 3600
    newest = time.time() - 2 * 3600
    await rig.use("u1", ann, "model:rev", "review", at=older)
    await rig.use("u1", ben, "model:rev", "review", at=newest)
    data = await rig.ask(await rig.device())
    reviewer = [n for n in data["nodes"] if n["id"] == REVIEWER]
    assert reviewer, "the Reviewer node left though a review use is stored"
    assert reviewer[0]["facts"] == [], "a review older than the hour must have empty facts"
    assert reviewer[0]["last"] is not None, (
        "the Reviewer reports last None; it must send its stored last_at so the "
        "web, native saver and Slate do not read a null")
    assert reviewer[0]["last"] == newest, (
        f"the Reviewer's last is not the newest stored review use: {reviewer[0]['last']} != {newest}")
