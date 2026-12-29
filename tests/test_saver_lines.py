"""What level "all" of the screensaver may hold (tsk-ygd2aw): the current line,
the open question and the mood, and everything that is never among them."""
from __future__ import annotations

import json

import pytest

from helpers import saver as h
from helpers.saver_rig import saver_rig  # noqa: F401
from helpers.two_nodes import node_env
from tinyagentos.activity import view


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
                                         ("Stopped", "offline"), ("", "offline"), ("Frozen", "paused"),
                                         ("Error", "offline")])
async def test_the_mood_of_an_agent(rig, status, mood):
    rig.status["ann"] = status
    body = (await rig.get(rig.token)).json()
    [ann] = [n for n in body["nodes"] if n.get("name") == "ann"]
    assert set(ann) == {"id", "kind", "name", "colour", "mood", "activity_shown", "facts", "last"}
    assert ann["mood"] == mood and ann["activity_shown"] is True and ann["id"] == "agent:ann"
    assert len(ann["colour"]) == 7 and ann["colour"].startswith("#")


@pytest.mark.asyncio
async def test_no_line_while_somebody_else_could_have_written_it(rig):
    """Any admin can post to any agent under any sender name, and the store
    keeps no person, so with a second admin no row says whose it is."""
    await rig.say("ann", "user", "ann line")
    await rig.say("ann", "ann", "ann note")
    assert (await _lines(rig))[0]
    with node_env(rig.hub.data_dir):
        auth = rig.state.auth
        data = auth._read_users()
        next(u for u in data["users"] if u["id"] == rig.bob)["is_admin"] = True
        auth._write_users(data)
        session = auth.create_session(user_id=rig.bob, long_lived=True)
    async with h.session_client(rig.hub, session) as c:  # the real route, as the second admin
        r = await c.post("/api/agents/ann/messages", json={"from_agent": "ann", "message": "forged-by-bob"})
    assert r.status_code == 200, r.text
    lines, text = await _lines(rig)
    assert lines == set() and "forged-by-bob" not in text


@pytest.mark.asyncio
async def test_no_line_when_another_person_has_an_agent_named_user(rig):
    await rig.say("ann", "user", "ann line")
    rig.state.config.agents.append({"name": "user", "host": "", "qmd_index": "user", "user_id": rig.bob})
    assert (await _lines(rig))[0] == set()


@pytest.mark.asyncio
@pytest.mark.parametrize("first,second", [("ann", "ann"), ("@ann", "ann"), ("ann", "@ANN"), ("id", "ann")])
async def test_the_question_shown_is_the_agents_oldest_by_any_of_its_names(rig, first, second):
    """An agent asks under its id, an app may ask with or without the @."""
    names = {"id": rig.ids["ann"]}
    await rig.ask_owner(names.get(first, first), "first question")
    await rig.ask_owner(names.get(second, second), "second question")
    body = (await rig.get(rig.token)).json()
    assert [c["text"] for c in body["cards"] if c["kind"] == "asks"] == ["first question"]


@pytest.mark.asyncio
async def test_many_newer_questions_of_another_agent_do_not_hide_an_older_one(rig):
    await rig.ask_owner("ann", "ann asks")
    for n in range(25):
        await rig.ask_owner("ben", f"ben asks {n}")
    body = (await rig.get(rig.token)).json()
    assert sorted(c["text"] for c in body["cards"] if c["kind"] == "asks") == ["ann asks", "ben asks 0"]


async def _rename(rig, name, new):
    """The registry's name of an agent changes, its registration time does not."""
    await rig.state.agent_registry.update(rig.ids[name], handle=new, display_name=new)
    view.forget(rig.state, rig.hub.owner_user_id)


@pytest.mark.asyncio
async def test_an_agent_with_a_long_name_has_its_line_too(rig):
    """The picture shows 48 characters of a name, the id is looked up with all of it."""
    name = "a-very-long-agent-name-" + "x" * 37
    assert len(name) == 60
    await rig.agent(name, rig.hub.owner_user_id)
    await rig.say(name, "user", "long name line")
    assert (await _lines(rig))[0] == {"long name line"}


@pytest.mark.asyncio
async def test_an_older_agent_never_gets_the_line_of_a_later_one_with_its_name(rig):
    """A restored agent keeps its registration, and meanwhile another agent may
    have had the name: its rows are newer than that registration."""
    registry = rig.state.agent_registry
    later = await registry.register(framework="none", display_name="ann", user_id=rig.hub.owner_user_id)
    await rig.say("ann", "user", "line of the later ann")
    await registry.revoke(later["canonical_id"])
    view.forget(rig.state, rig.hub.owner_user_id)
    await rig.say("ben", "user", "ben line")
    body = (await rig.get(rig.token)).json()
    assert "ann" in {n["name"] for n in body["nodes"]}  # it is there, only without a line
    assert {c["text"] for c in body["cards"] if c["kind"] == "says"} == {"ben line"}


@pytest.mark.asyncio
@pytest.mark.parametrize("gone_first", [False, True])
async def test_an_older_agent_that_has_the_name_meanwhile_counts_too(rig, gone_first):
    """Registered before this one, but it took the name afterwards."""
    registry, owner = rig.state.agent_registry, rig.hub.owner_user_id
    older = await registry.register(framework="none", display_name="carl", user_id=owner, origin="taos-internal")
    await registry._db.execute("UPDATE agent_registry SET created_ts = '2020-01-01T00:00:00+00:00' "
                               "WHERE canonical_id = ?", (older["canonical_id"],))
    await registry._db.commit()
    await registry.update(older["canonical_id"], display_name="ann")
    await rig.say("ann", "user", "line of carl as ann")
    if gone_first:
        await registry.revoke(older["canonical_id"])
    view.forget(rig.state, owner)
    lines, text = await _lines(rig)
    assert lines == set() and "carl as ann" not in text


@pytest.mark.asyncio
@pytest.mark.parametrize("old,lines", [
    ("revoked", {"line of the new ann"}), ("deleted", {"line of the new ann"}),
    ("archived before", {"line of the new ann"}), ("archived after", set())])
async def test_a_new_agent_keeps_its_line_unless_the_older_one_had_the_name_since(rig, old, lines):
    """Neither the archive nor a deletion for good revokes the old registration.
    One that was archived after the new one came was restored in between."""
    registry, config = rig.state.agent_registry, rig.state.config
    config.agents = [a for a in config.agents if a["name"] != "ann"]
    cid = rig.ids["ann"]
    await registry._db.execute("UPDATE agent_registry SET created_ts = '2020-01-01T00:00:00+00:00' "
                               "WHERE canonical_id = ?", (cid,))
    await registry._db.commit()
    if old == "revoked":
        await registry.revoke(cid)
    if old.startswith("archived"):
        config.archived_agents = [{"id": "x", "archived_slug": "ann", "original": {"registry_canonical_id": cid},
                                   "archived_at": "20210101T000000" if old == "archived before" else "20990101T000000"}]
    await rig.agent("ann", rig.hub.owner_user_id)
    await rig.say("ann", "user", "line of the new ann")
    assert (await _lines(rig))[0] == lines


@pytest.mark.asyncio
async def test_a_second_agent_with_the_same_shown_name_does_not_silence_the_first(rig):
    """A second "ann" is deployed as "ann-2", the registry says "ann" for both."""
    rec = await rig.state.agent_registry.register(framework="none", display_name="ann",
                                                  user_id=rig.hub.owner_user_id)
    rig.state.config.agents.append({"name": "ann-2", "host": "", "qmd_index": "ann-2",
                                    "user_id": rig.hub.owner_user_id,
                                    "registry_canonical_id": rec["canonical_id"]})
    view.forget(rig.state, rig.hub.owner_user_id)
    await rig.say("ann", "user", "line of the first ann")
    assert (await _lines(rig))[0] == {"line of the first ann"}


@pytest.mark.asyncio
async def test_a_numbered_name_that_a_later_agent_had_has_no_line(rig):
    await rig.agent("ann-2", rig.hub.owner_user_id)
    later = await rig.state.agent_registry.register(framework="none", display_name="ann",
                                                    user_id=rig.hub.owner_user_id)
    await rig.state.agent_registry.revoke(later["canonical_id"])
    await rig.say("ann-2", "user", "line of the later ann-2")
    view.forget(rig.state, rig.hub.owner_user_id)
    assert (await _lines(rig))[0] == set()


@pytest.mark.asyncio
async def test_an_outside_agent_that_took_a_name_has_no_line(rig, monkeypatch):
    """The name of an agent from outside can change without a trace of when, so
    a row under its name can be from whoever had the name before."""
    from tinyagentos import device_agents

    registry, owner = rig.state.agent_registry, rig.hub.owner_user_id
    rec = await registry.register(framework="none", display_name="carl", handle="carl", user_id=owner,
                                  origin="external-selfjoin")
    rig.ids["carl"] = rec["canonical_id"]
    await registry.set_status(rec["canonical_id"], "active")
    await registry._db.execute("UPDATE agent_registry SET activity_shown = 1 WHERE canonical_id = ?",
                               (rec["canonical_id"],))
    await registry._db.commit()
    await rig.say("dora", "user", "line of the first dora")
    await _rename(rig, "carl", "dora")

    async def seen(app_state, headers=None):
        return {"dora": device_agents._clock()}

    monkeypatch.setattr(device_agents, "_last_seen", seen)
    body = (await rig.get(rig.token)).json()
    assert "dora" in {n["name"] for n in body["nodes"]}  # it is in the picture
    assert [c for c in body["cards"] if c["kind"] == "says"] == []
