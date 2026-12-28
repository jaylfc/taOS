"""A hub with two people, their agents and a paired computer with a running
screensaver key, for the tests of the activity address (tsk-ygd2aw)."""
from __future__ import annotations

import pytest_asyncio

from helpers import saver as h
from tinyagentos import containers, device_agents
from tinyagentos.activity import bus as bus_mod
from tinyagentos.activity import view
from tinyagentos.activity.feed import A2A, ANSWER, EXCHANGE, MEMORY, MESSAGE, REQUEST, REVIEWER

URL = "/api/saver/v1/activity"
LOCK = "a1" * 16
MODEL = "model:zebra-model-9"
LINE = "Line: I am tidying the walrus notes."
TITLE = "Title: may I order the narwhal board?"
MORE = "Second line with the pelican detail."
CONTEXT = "Context: the flamingo invoice."
THREAD = "octopus-thread"
BODY = "Body: the launch code is 0000."


class Rig:
    def __init__(self, hub):
        self.hub, self.state = hub, hub.app.state
        self.now = 1000.0
        self.ids: dict[str, str] = {}
        self.status: dict[str, str] = {}

    async def agent(self, name, user_id, shown=1):
        rec = await self.state.agent_registry.register(framework="none", display_name=name, user_id=user_id)
        cid = rec["canonical_id"]
        db = self.state.agent_registry._db
        await db.execute("UPDATE agent_registry SET activity_shown = ? WHERE canonical_id = ?", (shown, cid))
        await db.commit()
        self.state.config.agents.append(
            {"name": name, "host": "", "qmd_index": name, "user_id": user_id, "registry_canonical_id": cid})
        self.status[name] = "Running"
        self.ids[name] = cid
        view.forget(self.state, user_id)
        return cid

    async def key(self, pair_key, uid=h.UID):
        self.now += 2
        r = await h.ask_key(self.hub, pair_key, uid=uid)
        assert r.status_code == 200, r.text
        return r.json()["key"]

    async def get(self, token, params=None, **kw):
        self.now += 2  # past the two-a-second limit
        async with h.bare_client(self.hub) as c:
            return await c.get(URL, params={"locked": "0"} if params is None else params,
                               headers={"Authorization": f"Bearer {token}"}, **kw)

    async def set(self, **changes):
        assert await self.state.sso.set_saver(node_did=self.did, local_uid=h.UID, user_id=self.hub.owner_user_id,
                                              **changes)

    def happen(self):
        """One of each: message, question to a model, answer, review, session."""
        feed, ann, ben = self.state.activity_feed, self.ids["ann"], self.ids["ben"]
        feed.record(MESSAGE, ann, A2A, to=[ben], members=[ann, ben], about=THREAD)
        feed.record(REQUEST, ann, MEMORY)
        feed.record(REQUEST, ann, MODEL, detail="yak-provider")
        feed.record(ANSWER, ann, MODEL, detail="yak-provider")
        feed.record(REQUEST, ben, REVIEWER, about="review-1")
        feed.record(EXCHANGE, "session:sess-zzq", MODEL, owner=self.hub.owner_user_id)

    async def news(self, token, **params):
        first = (await self.get(token, {"locked": "0", **params})).json()
        self.happen()
        r = await self.get(token, {"locked": "0", "boot": first["boot"], "after": first["seq"], **params})
        assert r.status_code == 200, r.text
        return r

    async def say(self, sender, to, text, ts=None, **kw):
        store = self.state.agent_messages
        rowid = await store.send(sender, to, text, **kw)
        if ts is not None:
            await store._db.execute("UPDATE agent_messages SET timestamp = ? WHERE id = ?", (ts, rowid))
            await store._db.commit()

    async def ask_owner(self, agent, question, user_id=None, **kw):
        return await self.state.decision_store.create(
            from_agent=agent, question=question, type="approve_deny",
            user_id=self.hub.owner_user_id if user_id is None else user_id, **kw)


@pytest_asyncio.fixture(name="rig")
async def saver_rig(tmp_path, monkeypatch):
    hub = await h.make_hub(tmp_path)
    r = Rig(hub)
    state = hub.app.state
    for store in (state.agent_registry, state.agent_messages, state.device_store):
        if store._db is None:
            await store.init()
    state.config.agents = []

    async def no_bus(path, params=None):
        return {}

    async def seen(since, headers=None):
        return []

    async def running(prefix=""):
        from types import SimpleNamespace

        return [SimpleNamespace(name=f"taos-agent-{n}", status=s) for n, s in r.status.items()]

    monkeypatch.setattr(bus_mod, "_get", no_bus)
    monkeypatch.setattr(device_agents, "_fetch_bus", seen)
    monkeypatch.setattr(containers, "list_containers", running)
    monkeypatch.setattr(view, "_PEOPLE_TTL", 0.0)
    state.saver_tokens.clock = lambda: r.now
    try:
        r.bob, r.bob_session = h.second_person(hub)
        for name in ("ann", "ben"):
            await r.agent(name, hub.owner_user_id)
        await r.agent("hidden-heron", hub.owner_user_id, shown=0)
        await r.agent("bobs-badger", r.bob)
        r.pair = await h.pair(hub)
        r.did = await h.link(hub, r.pair, hub.owner_user_id)
        r.token = await r.key(r.pair)
        yield r
    finally:
        await h.close_hub(hub)


async def full(rig):
    """Every kind of text there is to show or to hide."""
    await rig.say("ann", "user", LINE)
    await rig.ask_owner("ann", f"{TITLE}\n{MORE}", context=CONTEXT)
    await rig.say("ben", "ann", BODY)


async def rig_sessions(rig, sessions, *, user_id=None, synced=None, keep=False):
    """The live coding sessions of one person: ``[(agent, state, step, since)]``,
    each agent alone on its own machine and linked to it by its owner."""
    import time

    user_id, now = user_id or rig.hub.owner_user_id, time.time()
    store = rig.state.coding_live_store
    if store._db is None:
        await store.init()
    if not keep:
        for table in ("coding_live_sessions", "coding_live_collectors", "coding_live_agent_links"):
            await store._db.execute(f"DELETE FROM {table}")
    for n, (agent, state, step, since) in enumerate(sessions):
        machine = f"bench-{agent}"
        await store._db.execute(
            "INSERT OR IGNORE INTO coding_live_collectors (collector_id, user_id, machine, token_hash, created_at, "
            "approved_at, last_sync_at, refused) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
            (machine, user_id, machine, machine, now, now, synced or now))
        await store._db.execute(
            "INSERT INTO coding_live_sessions (id, collector_id, user_id, machine, instance, run, tuiui_id, tool, "
            "project, first_project, state, state_since, activity, activity_since) "
            "VALUES (?, ?, ?, ?, 'i', 'r', ?, 'claude', 'walrus', 'walrus', ?, ?, ?, ?)",
            (f"s-{agent}-{n}", machine, user_id, machine, str(n), state, since, step, since if step else None))
        await store._db.commit()
        await store.set_agent_link(user_id, rig.ids[agent], container_id="", machine=machine, project="",
                                   by_owner=True, instead_of=())
