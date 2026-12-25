"""GET /api/saver/v1/activity (tsk-ygd2aw): the one address a screensaver key
opens, at its three levels, through the real app, middleware and stores."""
from __future__ import annotations

import json
import logging
import time

import pytest
import pytest_asyncio

from helpers import saver as h
from tinyagentos import containers, device_agents
from tinyagentos.activity import bus as bus_mod
from tinyagentos.activity import view
from tinyagentos.activity.feed import A2A, ANSWER, EXCHANGE, MEMORY, MESSAGE, REQUEST, REVIEWER
from tinyagentos.routes.cluster_sso import APPROVALS_PATH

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
        feed.record(EXCHANGE, "session:5e55", MODEL, owner=self.hub.owner_user_id)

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


@pytest_asyncio.fixture
async def rig(tmp_path, monkeypatch):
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


async def _full(rig):
    """Every kind of text there is to show or to hide."""
    await rig.say("ann", "user", LINE)
    await rig.ask_owner("ann", f"{TITLE}\n{MORE}", context=CONTEXT)
    await rig.say("ben", "ann", BODY)


def _secrets(rig):
    """Every string of the fixture that says who or what."""
    return ["ann", "ben", "heron", "badger", LINE, TITLE, MORE, CONTEXT, THREAD, BODY, "narwhal", "walrus",
            "pelican", "flamingo", "octopus", "zebra", "yak-provider", "review-1", "5e55", "Reviewer",
            "Memory", "A2A", "taosdesktop", rig.ids["ann"], rig.ids["ben"], rig.did, rig.hub.owner_user_id, "admin"]


def _names(body):
    return sorted(n["name"] for n in body["nodes"] if n["kind"] == "agent")


def _ends(body):
    return {p[k] for p in body["pulses"] for k in ("from", "to", "via") if k in p}


# ---- levels ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_new_row_shows_all_while_open_and_nothing_readable_while_locked(rig):
    await _full(rig)
    opened = (await rig.news(rig.token)).json()
    assert opened["level"] == "all"
    assert _names(opened) == ["ann", "ben"]
    locked = await rig.news(rig.token, locked="1", lock=LOCK)
    assert locked.json()["level"] == "none"
    assert locked.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("level", ["all", "names", "none"])
async def test_each_level_open_and_locked(rig, level, locked):
    await _full(rig)
    other = {"all": "none", "names": "all", "none": "all"}[level]
    await rig.set(**({"locked_level": level, "open_level": other} if locked
                     else {"open_level": level, "locked_level": other}))
    params = {"locked": "1" if locked else "0", "lock": LOCK}
    r = await rig.news(rig.token, **params)
    body, text = r.json(), r.text
    assert body["level"] == level
    assert body["pulses"], "the movement is there at every level"
    ids = {n["id"] for n in body["nodes"]}
    assert _ends(body) <= ids and len(ids) == len(body["nodes"])
    for gone in ("heron", "badger", MORE, CONTEXT, THREAD, BODY, "about"):
        assert gone not in text, gone
    if level == "none":
        for gone in _secrets(rig):
            assert gone not in text, gone
        assert set(body) == {"boot", "seq", "time", "level", "view", "nodes", "pulses"}
        assert body["view"] == "locked"
        assert all(set(n) == {"id", "kind"} for n in body["nodes"])
        assert {n["kind"] for n in body["nodes"]} == {"agent", "session", "service"}
        assert all(set(p) <= {"seq", "at", "kind", "from", "via", "to"} for p in body["pulses"])
        assert [n["id"] for n in body["nodes"]] == sorted(n["id"] for n in body["nodes"])
        return
    assert _names(body) == ["ann", "ben"]
    asks = [c for c in body["cards"] if c["kind"] == "asks"]
    [ann] = [n for n in body["nodes"] if n.get("name") == "ann"]
    assert [c["node"] for c in asks] == [ann["id"]] and ann["mood"] == "needs_you"
    if level == "names":
        assert LINE not in text and "narwhal" not in text
        assert all(set(c) == {"seq", "at", "node", "kind"} for c in body["cards"])
        assert all(n["facts"] == [] for n in body["nodes"])
    else:
        assert asks[0]["text"] == TITLE
        assert [c["text"] for c in body["cards"] if c["kind"] == "says"] == [LINE]
        assert "in the last hour" in text  # the facts of a model, as on the devices
    if locked:
        assert not any(i.startswith(("agent:", "session:", "model:")) for i in ids)
    else:
        assert {"agent:ann", "agent:ben", "session:5e55", MODEL, "a2a", "memory", "reviewer"} <= ids


@pytest.mark.asyncio
@pytest.mark.parametrize("locked", [None, "1", "", "false", "00", "no"])
async def test_anything_but_locked_0_is_locked(rig, locked):
    params = {"lock": LOCK} if locked is None else {"lock": LOCK, "locked": locked}
    r = await rig.get(rig.token, params)
    assert r.status_code == 200 and r.json()["level"] == "none", r.text


@pytest.mark.asyncio
async def test_locked_twice_is_locked(rig):
    r = await rig.get(rig.token, [("locked", "1"), ("locked", "0"), ("lock", LOCK)])
    assert r.json()["level"] == "none"


@pytest.mark.asyncio
@pytest.mark.parametrize("params", [
    {"locked": "1"}, {"locked": "1", "lock": "short"}, {"locked": "1", "lock": "g" * 32},
    {"locked": "0", "after": "-1"}, {"locked": "0", "after": "x"}, {"locked": "0", "boot": "b" * 33}])
async def test_a_bad_question_gets_400(rig, params):
    r = await rig.get(rig.token, params)
    assert r.status_code == 400, r.text


@pytest.mark.asyncio
async def test_no_row_and_an_unknown_level_show_nothing(rig):
    await rig.state.sso._db.execute("UPDATE sso_node_savers SET open_level = 'everything'")
    await rig.state.sso._db.commit()
    assert (await rig.get(rig.token)).json()["level"] == "none"
    await rig.state.sso._db.execute("DELETE FROM sso_node_savers")
    await rig.state.sso._db.commit()
    assert (await rig.get(rig.token)).json()["level"] == "none"


@pytest.mark.asyncio
async def test_behind_a_lock_the_ids_are_new_with_every_lock(rig):
    async def ids(lock):
        return {n["id"] for n in (await rig.news(rig.token, locked="1", lock=lock)).json()["nodes"]}

    one = await ids(LOCK)
    assert one == await ids(LOCK)
    assert not one & await ids("b2" * 16)


@pytest.mark.asyncio
async def test_only_answer_is_asked_and_nothing_new_of_it_passes(rig, monkeypatch):
    """B of the design: a stand-in for answer() with fields nobody knows."""
    from tinyagentos.routes import saver_activity

    def stand_in(feed, who, owner_id, rights, boot, after):
        extra = {"secret_extra": "quokka"}
        return {
            "boot": "0abc", "seq": 9, "time": 5.0, "shown": ["agent:ann"], **extra,
            "nodes": [{"id": "memory", "kind": "memory", "name": "quokka", "facts": ["quokka"], **extra},
                      {"id": "quokka-hub", "kind": "quokka", "name": "quokka"}],
            "pulses": [{"seq": 1, "at": 2.0, "kind": "request", "from": "agent:ann", "to": "memory", **extra},
                       {"seq": 2, "at": 2.0, "kind": "quokka", "from": "agent:ann", "to": "memory"},
                       {"seq": "quokka", "at": "quokka", "kind": "request", "from": "agent:ann", "to": "memory"},
                       {"seq": 3, "at": 2.0, "kind": "request", "from": "agent:quokka", "to": "memory"}],
        }

    def never(*a, **kw):
        raise AssertionError("the route asked the feed itself")

    monkeypatch.setattr(saver_activity, "answer", stand_in)
    monkeypatch.setattr(rig.state.activity_feed, "pulses", never)
    r = await rig.get(rig.token, {"locked": "1", "lock": LOCK})
    assert r.status_code == 200, r.text
    assert "quokka" not in r.text
    assert [(p["seq"], p["kind"]) for p in r.json()["pulses"]] == [(1, "request")]
    await rig.set(open_level="names")
    r = await rig.get(rig.token)
    assert "secret_extra" not in r.text
    assert "agent:quokka" not in r.text


# ---- what "all" may hold ---------------------------------------------------


async def _lines(rig):
    body = (await rig.get(rig.token)).json()
    return {c["text"] for c in body["cards"] if c["kind"] == "says"}, json.dumps(body)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "from another agent", "to another agent", "to a group", "system", "from the person", "json object",
    "json list", "cut json", "code block", "tool call", "tool result", "event", "empty"])
async def test_what_is_never_the_current_line(rig, case):
    mark = "Kakapo-text"
    rows = {
        "from another agent": ("ben", "ann", mark), "to another agent": ("ann", "ben", mark),
        "to a group": ("ann", "everybody", mark), "system": ("system", "ann", mark),
        "from the person": ("user", "ann", mark), "json object": ("ann", "user", json.dumps({"a": mark})),
        "json list": ("ann", "user", json.dumps([mark])), "cut json": ("ann", "user", '{"a": "' + mark),
        "code block": ("ann", "user", f"```\n{mark}\n```"), "tool call": ("ann", "user", mark),
        "tool result": ("ann", "user", mark), "event": ("ann", "user", mark), "empty": ("ann", "user", "  \n "),
    }
    extra = {"tool call": {"tool_calls": [{"name": "x"}]}, "tool result": {"tool_results": [{"ok": 1}]},
             "event": {"metadata": {"kind": "task.done"}}}.get(case, {})
    await rig.say("ann", "user", "older plain line")
    await rig.say(*rows[case], **extra)
    lines, text = await _lines(rig)
    assert mark not in text
    assert lines == {"older plain line"}  # the next older one


@pytest.mark.asyncio
async def test_the_line_is_cleaned_cut_and_looked_for_in_twenty_rows_only(rig):
    await rig.say("ann", "ann", "far\x07 away " + "x" * 400)
    lines, _ = await _lines(rig)
    [line] = lines
    assert line.startswith("far away x") and len(line) == 180 and "\x07" not in line
    for _ in range(20):
        await rig.say("ben", "ann", "noise")
    assert (await _lines(rig))[0] == set()


@pytest.mark.asyncio
async def test_a_line_of_another_person_never_shows(rig):
    await rig.say("bobs-badger", "user", "badger line")
    await rig.say("hidden-heron", "user", "heron line")
    # a row written under this name before the agent was made: somebody else's
    await rig.say("ben", "user", "ancient line", ts=1000.0)
    await rig.say("ann", "user", "ann line")
    lines, text = await _lines(rig)
    assert lines == {"ann line"}
    assert "badger" not in text and "heron" not in text and "ancient" not in text
    # bob makes an agent with the same name: nobody can say whose the rows are
    await rig.state.agent_registry.register(framework="none", display_name="ann", user_id=rig.bob)
    view.forget(rig.state, rig.hub.owner_user_id)
    lines, text = await _lines(rig)
    assert "ann line" not in text


@pytest.mark.asyncio
async def test_only_this_persons_open_questions_and_only_their_first_line(rig):
    await rig.ask_owner("ann", "Emu question of bob", user_id=rig.bob)
    await rig.ask_owner("ann", "Emu question of nobody", user_id="")
    await rig.ask_owner("hidden-heron", "Emu question of an agent that is off")
    done = await rig.ask_owner("ben", "Emu question already answered")
    await rig.state.decision_store.answer(done["id"], "approve", rig.hub.owner_user_id)
    body = (await rig.get(rig.token)).json()
    assert body["cards"] == [] and "Emu" not in json.dumps(body)
    assert {n["mood"] for n in body["nodes"] if n["kind"] == "agent"} == {"idle"}
    await rig.ask_owner("@ben", "T" * 300 + "\nsecond")
    [card] = (await rig.get(rig.token)).json()["cards"]
    assert card["kind"] == "asks" and card["text"].startswith("TTT") and len(card["text"]) == 96


@pytest.mark.asyncio
@pytest.mark.parametrize("status,mood", [("Running", "idle"), ("idle", "idle"), ("Paused", "paused"),
                                         ("Stopped", "offline"), ("", "offline"), ("Frozen", "offline")])
async def test_the_mood_of_an_agent(rig, status, mood):
    rig.status["ann"] = status
    body = (await rig.get(rig.token)).json()
    [ann] = [n for n in body["nodes"] if n.get("name") == "ann"]
    assert set(ann) == {"id", "kind", "name", "colour", "mood", "activity_shown", "facts", "last"}
    assert ann["mood"] == mood and ann["activity_shown"] is True and ann["id"] == "agent:ann"
    assert len(ann["colour"]) == 7 and ann["colour"].startswith("#")


# ---- the key at the address ------------------------------------------------


async def _break(rig, monkeypatch, case):
    state, owner = rig.state, rig.hub.owner_user_id
    if case in ("revoke", "block"):
        async with h.admin_client(rig.hub) as c:
            r = await c.post(f"/api/cluster/workers/taosdesktop/{case}")
        assert r.status_code < 500, r.text
    elif case == "unregister":
        async with h.admin_client(rig.hub) as c:
            await c.delete("/api/cluster/workers/taosdesktop")
    elif case == "re-pair":
        await h.pair(rig.hub)
    elif case in ("store revoke", "store block"):  # without the hook that forgets the link
        await getattr(state.cluster_pairing, case.split()[1])("taosdesktop")
    elif case == "not a worker":
        await state.cluster_pairing._db.execute("UPDATE cluster_pairings SET kind = 'device'")
        await state.cluster_pairing._db.commit()
    elif case == "opt-out":
        async with h.admin_client(rig.hub) as c:
            r = await c.delete(f"{APPROVALS_PATH}/{rig.did}")
        assert r.status_code == 200, r.text
    elif case == "unlink":
        await state.sso._db.execute("DELETE FROM sso_node_links")
        await state.sso._db.commit()
    elif case == "linked to another":
        await state.sso.set_node_link(node_did=rig.did, local_uid=h.UID, user_id=rig.bob)
        await state.sso.approve_device(user_id=rig.bob, node_did=rig.did)
    elif case == "person gone":
        monkeypatch.setattr(state.auth, "get_user_by_id", lambda user_id: None)
    elif case == "switch off":
        async with h.admin_client(rig.hub) as c:
            r = await c.put(f"{h.SETTINGS}/{rig.did}/{h.UID}", json={"shown": False})
        assert r.status_code == 200, r.text
    elif case == "expired":
        rig.now += 3600
    elif case == "hub restarted":
        from tinyagentos.saver_tokens import SaverTokenStore

        state.saver_tokens = SaverTokenStore()
    else:  # a check that cannot be made
        target = state.cluster_pairing if case in ("get_signing_key", "get_kind") else state.sso

        async def broken(*a, **kw):
            raise RuntimeError("disk-is-gone")

        monkeypatch.setattr(target, case, broken)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "revoke", "block", "unregister", "re-pair", "store revoke", "store block", "not a worker", "opt-out",
    "unlink", "linked to another", "person gone", "switch off", "expired", "hub restarted",
    "get_signing_key", "get_kind", "get_node_link", "is_device_approved", "get_saver"])
async def test_it_ends_a_running_key_at_the_next_request(rig, monkeypatch, case):
    await _full(rig)
    assert (await rig.get(rig.token)).status_code == 200
    await _break(rig, monkeypatch, case)
    r = await rig.get(rig.token)
    assert r.status_code in (401, 403, 503), r.text
    assert "ann" not in r.text and "disk-is-gone" not in r.text
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
async def test_a_source_that_cannot_be_read_gives_no_answer(rig, monkeypatch):
    async def broken(*a, **kw):
        raise RuntimeError("disk-is-gone")

    monkeypatch.setattr(rig.state.decision_store, "list", broken)
    r = await rig.get(rig.token)
    assert r.status_code == 503 and "disk-is-gone" not in r.text and "ann" not in r.text, r.text


@pytest.mark.asyncio
async def test_two_requests_a_second(rig):
    async with h.bare_client(rig.hub) as c:
        rig.now += 5
        codes = [(await c.get(URL, params={"locked": "0"}, headers={"Authorization": f"Bearer {rig.token}"}))
                 .status_code for _ in range(3)]
    assert codes == [200, 200, 429]


@pytest.mark.asyncio
async def test_no_other_credential_opens_the_address(rig):
    state, owner = rig.state, rig.hub.owner_user_id
    device = await state.device_store.register(user_id=owner, platform="ios")
    await state.device_store.set_scopes(device["device_id"], ["agents:read", "activity:read"])
    agent_key = state.auth.mint_agent_local_token("ann", rig.ids["ann"])
    async with h.admin_client(rig.hub) as c:  # the owner's own session
        assert (await c.get(URL, params={"locked": "0"})).status_code == 401
    async with h.bare_client(rig.hub) as c:
        assert (await c.get(URL, params={"locked": "0"})).status_code == 401
        for token in (state.auth.get_local_token(), agent_key, device["scoped_token"], rig.hub.session_cookie,
                      "tsaver_" + "a" * 43, ""):
            r = await c.get(URL, params={"locked": "0"}, headers={"Authorization": f"Bearer {token}"})
            assert r.status_code == 401, (token, r.text)
        # the key counts in the header only
        for params in ({"key": rig.token}, {"token": rig.token}, {"authorization": f"Bearer {rig.token}"}):
            assert (await c.get(URL, params={"locked": "0", **params})).status_code == 401
        assert (await c.get(URL, params={"locked": "0"},
                            headers={"X-Api-Key": rig.token, "Cookie": f"taos_session={rig.token}"})).status_code == 401
        auth = {"Authorization": f"Bearer {rig.token}"}
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            assert (await c.request(method, URL, headers=auth)).status_code in (401, 403, 405)
        assert (await c.post(URL, headers=auth)).status_code == 401  # only GET is open


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [
    "/api/decisions", "/api/device/v1/state", "/api/device/v1/activity", "/api/device/v1/events",
    "/api/device/v1/alerts", "/api/activity/agents", "/api/settings/cluster-sso/savers", "/api/agents",
    "/api/agents/ann/messages", "/api/a2a/bus/messages", "/api/cluster/workers", "/api/desktop/screenshot",
    "/api/notifications", "/auth/users"])
async def test_the_key_is_refused_everywhere_else(rig, path):
    async with h.bare_client(rig.hub) as c:
        headers = {"Authorization": f"Bearer {rig.token}"}
        r = await c.get(path, headers=headers)
        anonymous = await c.get(path)
    if anonymous.status_code == 200:  # open to anybody: the key must add nothing
        assert r.json() == anonymous.json()
    else:
        assert r.status_code in (401, 403), (path, r.status_code, r.text)


@pytest.mark.asyncio
async def test_the_key_is_never_logged(rig, caplog):
    caplog.set_level(logging.DEBUG)
    token = await rig.key(rig.pair)
    await rig.get(token)
    await rig.get(token, {"locked": "1"})
    await rig.set(shown=False)
    await rig.get(token)
    assert token[len("tsaver_"):] not in caplog.text
