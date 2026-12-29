"""GET /api/saver/v1/activity (tsk-ygd2aw): the one address a screensaver key
opens, at its three levels, through the real app, middleware and stores."""
from __future__ import annotations

import asyncio
import logging
import time

import pytest

from helpers import saver as h
from helpers.saver_rig import (
    BODY, CONTEXT, LINE, LOCK, MODEL, MORE, THREAD, TITLE, URL, full, saver_rig,  # noqa: F401
)
from tinyagentos.activity import view  # noqa: F401
from tinyagentos.activity.feed import ActivityFeed
from tinyagentos.activity.model_switches import note_use
from tinyagentos.activity.models import PREFIX
from tinyagentos.routes.cluster_sso import APPROVALS_PATH


# ---- levels ----------------------------------------------------------------


def _secrets(rig):
    """Every string of the fixture that says who or what."""
    return ["ann", "ben", "heron", "badger", LINE, TITLE, MORE, CONTEXT, THREAD, BODY, "narwhal", "walrus",
            "pelican", "flamingo", "octopus", "zebra", "yak-provider", "review-1", "sess-zzq", "Reviewer",
            "Memory", "A2A", "taosdesktop", rig.ids["ann"], rig.ids["ben"], rig.did, rig.hub.owner_user_id, "admin"]


def _names(body):
    return sorted(n["name"] for n in body["nodes"] if n["kind"] == "agent")


def _ends(body):
    return {p[k] for p in body["pulses"] for k in ("from", "to", "via") if k in p}



@pytest.mark.asyncio
async def test_a_new_row_shows_all_while_open_and_while_locked(rig):
    await full(rig)
    opened = (await rig.news(rig.token)).json()
    assert opened["level"] == "all"
    assert _names(opened) == ["ann", "ben"]
    locked = await rig.news(rig.token, locked="1", lock=LOCK)
    assert locked.json()["level"] == "all"
    assert _names(locked.json()) == ["ann", "ben"]
    assert locked.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("level", ["all", "names", "none"])
async def test_each_level_open_and_locked(rig, level, locked):
    await full(rig)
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
        assert {"agent:ann", "agent:ben", "session:sess-zzq", MODEL, "a2a", "memory", "reviewer"} <= ids


@pytest.mark.asyncio
@pytest.mark.parametrize("locked", [None, "1", "", "false", "00", "no"])
async def test_anything_but_locked_0_is_locked(rig, locked):
    await rig.set(locked_level="none")
    params = {"lock": LOCK} if locked is None else {"lock": LOCK, "locked": locked}
    r = await rig.get(rig.token, params)
    assert r.status_code == 200 and r.json()["level"] == "none", r.text


@pytest.mark.asyncio
async def test_locked_twice_is_locked(rig):
    await rig.set(locked_level="none")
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
    await rig.set(locked_level="none")
    r = await rig.get(rig.token, {"locked": "1", "lock": LOCK})
    assert r.status_code == 200, r.text
    assert "quokka" not in r.text
    assert [(p["seq"], p["kind"]) for p in r.json()["pulses"]] == [(1, "request")]
    await rig.set(open_level="names")
    r = await rig.get(rig.token)
    assert "secret_extra" not in r.text
    assert "agent:quokka" not in r.text


# ---- the key at the address ------------------------------------------------


async def _break(rig, monkeypatch, case):
    state = rig.state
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
    await full(rig)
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


# ---- a model stays as long as the agent that uses it (tsk-5bddp2) -----------


@pytest.mark.asyncio
async def test_a_model_of_two_hours_ago_is_still_on_the_screensaver_after_a_restart(rig):
    """The screensaver address keeps the newest model of a shown agent, with an
    empty feed as after a restart, and never the one of an agent not shown."""
    owner, store = rig.hub.owner_user_id, rig.state.agent_registry
    heron = next(r["canonical_id"] for r in await store.list_all() if r["display_name"] == "hidden-heron")
    at = time.time() - 2 * 3600
    await note_use(rig.state, owner, rig.ids["ann"], "model:walrus-stays", at, "session")
    await note_use(rig.state, owner, heron, "model:heron-only", at, "session")
    await asyncio.gather(*list(rig.state._background_tasks))
    rig.state.activity_feed = ActivityFeed()
    view.forget(rig.state, owner)
    r = await rig.get(rig.token)
    assert r.status_code == 200, r.text
    models = {n["id"] for n in r.json()["nodes"] if n["kind"] == "model"}
    assert PREFIX + "model:walrus-stays" in models, "the model left the screensaver though its agent is shown"
    assert PREFIX + "model:heron-only" not in models, "a model of an agent that is not shown"
