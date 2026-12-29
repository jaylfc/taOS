"""tsk-2g3oow care item 3: an answered question reopens its item.

An item asked from a question (state ``asks``, ``question_id`` set) is set
back to ``open`` when that question is answered. An item changed meanwhile is
NOT overwritten: the reopen carries the item's current version, so a change
that happened after the question was raised is kept, and only the state goes
back to open (the version rule of step 1).

RED first: ``reopen_asked_for_question`` does not exist on the store yet.
"""
from __future__ import annotations

import pytest
import pytest_asyncio

from tinyagentos.todo.agent_list_store import AgentListStore

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def store(tmp_path):
    s = AgentListStore(tmp_path / "todo.db")
    await s.init()
    yield s
    await s._db.close()


async def _asks_item(s: AgentListStore, agent: str = "a1", question_id: str = "q1") -> dict:
    """Add an item then move it to ``asks`` carrying ``question_id``."""
    item = await s.add_item(
        agent_id=agent,
        text="decide the thing",
        asked="should the widget be blue?",
        added_by=agent,
        question_id=question_id,
    )
    asked = await s.change_item(item["id"], by=agent, base_version=item["version"], state="asks")
    return asked


async def test_an_answered_question_sets_the_item_back_to_open(store):
    asked = await _asks_item(store)
    assert asked["state"] == "asks"

    reopened = await store.reopen_asked_for_question("q1")

    assert len(reopened) == 1
    assert reopened[0]["id"] == asked["id"]
    assert reopened[0]["state"] == "open"
    # The person's words survive the reopen.
    assert reopened[0]["asked"] == "should the widget be blue?"
    # The reopen is a real change: the version advanced.
    assert reopened[0]["version"] == asked["version"] + 1


async def test_an_item_changed_meanwhile_is_not_overwritten(store):
    asked = await _asks_item(store)
    # The agent moved the item on while the question was pending.
    moved = await store.change_item(
        asked["id"], by="a1", base_version=asked["version"], state="working", text="working on it",
    )
    assert moved["state"] == "working"
    assert moved["text"] == "working on it"

    # The answer arrives. The item is no longer in ``asks``, so the reopen
    # leaves it exactly as it is: not overwritten back to open, text kept.
    reopened = await store.reopen_asked_for_question("q1")

    assert reopened == []
    now = await store.get_item(asked["id"])
    assert now["state"] == "working"
    assert now["text"] == "working on it"
    assert now["version"] == moved["version"]


async def test_a_question_with_no_item_reopens_nothing(store):
    assert await store.reopen_asked_for_question("no-such-question") == []


async def test_the_reopen_keeps_the_history(store):
    asked = await _asks_item(store, question_id="q9")
    await store.reopen_asked_for_question("q9")
    # The reopen is recorded in the history like any other change.
    history = await store.history_for_item(asked["id"])
    # Creation already wrote an "open" row, so only the reopened version counts.
    assert (asked["version"] + 1, "open") in [
        (row["version"], row.get("state")) for row in history
    ]


async def test_only_the_asked_item_of_that_question_is_reopened(store):
    a = await _asks_item(store, agent="a1", question_id="qA")
    b = await _asks_item(store, agent="a2", question_id="qB")
    reopened = await store.reopen_asked_for_question("qA")
    assert [r["id"] for r in reopened] == [a["id"]]
    # The other question's item is untouched.
    other = await store.get_item(b["id"])
    assert other["state"] == "asks"
