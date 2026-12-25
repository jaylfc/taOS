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
async def test_the_question_shown_is_the_one_the_devices_show(rig):
    await rig.ask_owner("ann", "first question")
    await rig.ask_owner("ann", "second question")
    body = (await rig.get(rig.token)).json()
    assert [c["text"] for c in body["cards"] if c["kind"] == "asks"] == ["first question"]
