"""What the screensaver says of an agent whose coding session runs right now
(tsk-mkyz5b): its step while it works, that it waits, and its mood. Through the
real stores: a machine's list, the owner's link, the saver address."""
from __future__ import annotations

import json
import time

import pytest

from helpers.saver_rig import LOCK, rig_sessions, saver_rig  # noqa: F401

pytestmark = pytest.mark.asyncio


def _cards(body, kind=None):
    return [c for c in body["cards"] if kind in (None, c["kind"])]


def _moods(body):
    return {n["name"]: n["mood"] for n in body["nodes"] if n["kind"] == "agent"}


async def _body(rig, **params):
    r = await rig.get(rig.token, {"locked": "0", **params})
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_working_agent_shows_its_step(rig):
    began = time.time() - 30
    await rig_sessions(rig, [("ann", "working", "command", began)])
    body = await _body(rig)
    card, = _cards(body, "works")
    assert {k: card[k] for k in ("node", "text", "tool", "machine")} == {
        "node": "agent:ann", "text": "Running a command", "tool": "Claude", "machine": "bench-ann"}
    assert card["at"] == pytest.approx(began, abs=1) and card["seq"] == int(card["at"] * 1000)
    assert _moods(body)["ann"] == "working" and _moods(body)["ben"] == "idle"


async def test_every_step_has_words_and_an_unknown_one_still_works(rig):
    from tinyagentos.coding_live.wire import KNOWN_ACTIVITIES

    for step in sorted(KNOWN_ACTIVITIES) + [None]:
        await rig_sessions(rig, [("ann", "working", step, time.time())])
        card, = _cards(await _body(rig), "works")
        assert card["text"] and (step is None) == (card["text"] == "It is working"), step


async def test_a_waiting_session_needs_its_person(rig):
    await rig_sessions(rig, [("ann", "waiting", None, time.time() - 600)])
    body = await _body(rig)
    card, = _cards(body, "asks")
    assert card["text"] == "It waits for you in the terminal" and card["node"] == "agent:ann"
    assert _moods(body)["ann"] == "needs_you"


async def test_an_open_question_comes_before_the_session(rig):
    await rig.ask_owner("ann", "May I?")
    for state, step in (("waiting", None), ("working", "edit")):
        await rig_sessions(rig, [("ann", state, step, time.time())])
        body = await _body(rig)
        assert [c["text"] for c in _cards(body, "asks")] == ["May I?"]
        assert _cards(body, "works") == [] and _moods(body)["ann"] == "needs_you"


@pytest.mark.parametrize("state,mood", [("idle", "idle"), ("paused", "paused"), ("unknown", "idle")])
async def test_other_states_make_no_card(rig, state, mood):
    await rig_sessions(rig, [("ann", state, None, time.time())])
    body = await _body(rig)
    assert _cards(body) == [] and _moods(body)["ann"] == mood


async def test_a_machine_that_went_silent_says_nothing(rig):
    await rig_sessions(rig, [("ann", "working", "edit", time.time() - 500)], synced=time.time() - 400)
    body = await _body(rig)
    assert _cards(body) == [] and _moods(body)["ann"] == "idle"


async def test_two_sessions_of_one_agent_are_not_guessed(rig):
    await rig_sessions(rig, [("ann", "working", "edit", time.time()), ("ann", "idle", None, time.time())])
    body = await _body(rig)
    assert _cards(body) == [] and _moods(body)["ann"] == "idle"


async def test_a_registration_that_is_off_lends_nothing_to_one_of_the_same_name(rig):
    owner, registry = rig.hub.owner_user_id, rig.state.agent_registry
    for which, on in (("cora-on", 1), ("cora-off", 0)):
        rec = await registry.register(framework="claude-code", display_name="cora", user_id=owner,
                                      origin="taos-native")
        rig.ids[which] = rec["canonical_id"]
        await registry._db.execute("UPDATE agent_registry SET activity_shown = ? WHERE canonical_id = ?",
                                   (on, rec["canonical_id"]))
        await registry._db.commit()
    await rig_sessions(rig, [("cora-on", "working", "edit", time.time())])
    assert _cards(await _body(rig), "works"), "the one that is on speaks"
    await rig_sessions(rig, [("cora-off", "working", "edit", time.time())])
    body = await _body(rig)
    assert any("cora" in name for name in _moods(body)), "its row is there"
    assert _cards(body) == [] and "working" not in _moods(body).values()


async def test_sessions_that_cannot_be_read_do_not_stop_the_answer(rig, monkeypatch):
    from tinyagentos import saver_cards

    async def broken(*_a, **_kw):
        raise RuntimeError("disk")

    await rig_sessions(rig, [("ann", "working", "edit", time.time())])
    monkeypatch.setattr(saver_cards, "sessions_with_agents", broken)
    assert _moods(await _body(rig)) == {"ann": "idle", "ben": "idle"}


async def test_unreadable_sessions_with_an_agent_off_refuse_the_whole_answer(rig, monkeypatch):
    """Which sessions belong to the agent that is off is not known then: no answer rather than one too many."""
    from tinyagentos.activity import view

    async def broken(*_a, **_kw):
        raise RuntimeError("disk")

    await rig_sessions(rig, [("hidden-heron", "working", "edit", time.time())])
    with monkeypatch.context() as patch:
        patch.setattr(view, "sessions_with_agents", broken)
        view.forget(rig.state, rig.hub.owner_user_id)
        r = await rig.get(rig.token, {"locked": "0"})
        assert r.status_code == 503 and r.json() == {"error": "unavailable"}
    assert "hidden-heron" not in _moods(await _body(rig)), "it recovers with the next answer"


async def test_an_agent_that_is_off_and_somebody_elses_say_nothing(rig):
    await rig_sessions(rig, [("hidden-heron", "working", "web", time.time())])
    await rig_sessions(rig, [("bobs-badger", "working", "read", time.time())], user_id=rig.bob, keep=True)
    r = json.dumps(await _body(rig))
    for word in ("heron", "badger", "Searching", "Reading", "works"):
        assert word not in r


async def test_switched_off_while_it_works_is_gone_with_the_next_answer(rig):
    from tinyagentos.activity import view

    await rig_sessions(rig, [("ann", "working", "edit", time.time())])
    assert _cards(await _body(rig), "works")
    db = rig.state.agent_registry._db
    await db.execute("UPDATE agent_registry SET activity_shown = 0 WHERE canonical_id = ?", (rig.ids["ann"],))
    await db.commit()
    view.forget(rig.state, rig.hub.owner_user_id)
    body = await _body(rig)
    assert _cards(body) == [] and "ann" not in _moods(body)


async def test_the_levels_open_and_locked(rig):
    await rig_sessions(rig, [("ann", "working", "command", time.time()), ("ben", "waiting", None, time.time())])
    for locked in (False, True):
        key = "locked_level" if locked else "open_level"
        ask = {"locked": "1", "lock": LOCK} if locked else {}
        await rig.set(**{key: "names"})
        body = await _body(rig, **ask)
        assert sorted(c["kind"] for c in body["cards"]) == ["asks", "works"]
        assert all(set(c) == {"seq", "at", "node", "kind"} for c in body["cards"])
        assert {c["node"] for c in body["cards"]} <= {n["id"] for n in body["nodes"]}
        await rig.set(**{key: "none"})
        text = json.dumps(await _body(rig, **ask))
        for word in ("cards", "mood", "works", "Claude", "bench", "command", "terminal"):
            assert word not in text, (locked, word)


async def test_a_second_admin_does_not_stop_the_steps(rig):
    """Unlike the message lines, a session has its person."""
    users = rig.state.auth.list_users()
    assert any(u["id"] == rig.bob for u in users)
    rig.state.auth.list_users = lambda: [{**u, "is_admin": True} for u in users]
    await rig_sessions(rig, [("ann", "working", "edit", time.time())])
    assert [c["text"] for c in _cards(await _body(rig))] == ["Editing a file"]


async def test_without_the_session_store_the_rest_still_answers(rig):
    rig.state.coding_live_store = None
    assert _moods(await _body(rig)) == {"ann": "idle", "ben": "idle"}
