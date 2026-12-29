"""tsk-2g3oow: the list tools match the manual.

Five items, all in the tools:
1. question_id on list_add AND list_change; only a question THIS agent asked is
   accepted, any other id gets the SAME answer as a nonexistent id (no oracle).
2. list_show returns asked, project_id and card_id when set.
3. list_show filters by state; list_order takes the ids, top first.
4. base_version: true is refused (bool is an int in Python).
5. One test through the real caller for the whole circle: list_add -> question
   asked -> list_change to asks with question_id -> person answers -> list_show
   says open.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tinyagentos.tools.agent_list_tools import (
    execute_list_add,
    execute_list_change,
    execute_list_order,
    execute_list_show,
)


def _request(app, agent_name: str | None):
    state = SimpleNamespace(via="local_token", agent_name=agent_name)
    return SimpleNamespace(state=state, app=SimpleNamespace(state=app.state))


async def _add(store, canonical, text, asked=""):
    return await store.add_item(agent_id=canonical, text=text, asked=asked,
                                added_by=canonical)


# ---------------------------------------------------------------------------
# Item 1: question_id on list_add and list_change, same-agent only, no oracle.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_add_accepts_question_id(env):
    """list_add takes an optional question_id linking the item to a question
    this same agent asked (item 1)."""
    store, cid_a = env["store"], env["cid_a"]
    dstore = env["app"].state.decision_store
    dec = await dstore.create(
        from_agent="agent-a", question="which one?", type="approve_deny",
        user_id=env["owner_user"]["id"],
    )
    body = await execute_list_add(
        {"text": "the task", "question_id": dec["id"]},
        _request(env["app"], "agent-a"),
    )
    assert body.get("ok") is True, body
    items = await store.list_items(agent_id=cid_a)
    assert items[0]["question_id"] == dec["id"]


@pytest.mark.asyncio
async def test_list_add_question_from_another_agent_is_not_found(env):
    """A question another agent asked gets the SAME answer as a nonexistent id
    (no existence oracle) (item 1)."""
    dstore = env["app"].state.decision_store
    dec = await dstore.create(
        from_agent="agent-b", question="theirs", type="approve_deny",
        user_id=env["owner_user"]["id"],
    )
    body = await execute_list_add(
        {"text": "x", "question_id": dec["id"]},
        _request(env["app"], "agent-a"),
    )
    assert body.get("error") == "not found", body


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["display_name", "handle"])
async def test_a_name_anyone_can_take_does_not_make_a_question_mine(env, field):
    """Display names are not unique and a handle can change hands: an agent that
    carries another agent's name does not get that agent's questions."""
    dstore, registry = env["app"].state.decision_store, env["app"].state.agent_registry
    dec = await dstore.create(
        from_agent="agent-b", question="theirs", type="approve_deny",
        user_id=env["owner_user"]["id"],
    )
    assert await registry.update(env["cid_a"], **{field: "agent-b"})
    body = await execute_list_add(
        {"text": "x", "question_id": dec["id"]}, _request(env["app"], "agent-a"),
    )
    assert body.get("error") == "not found", body


@pytest.mark.asyncio
async def test_a_question_asked_under_the_canonical_id_is_mine(env):
    dec = await env["app"].state.decision_store.create(
        from_agent=env["cid_a"], question="mine", type="approve_deny",
        user_id=env["owner_user"]["id"],
    )
    body = await execute_list_add(
        {"text": "x", "question_id": dec["id"]}, _request(env["app"], "agent-a"),
    )
    assert body.get("ok") is True, body


@pytest.mark.asyncio
async def test_list_add_nonexistent_question_is_not_found(env):
    """The control beside the refusal: a nonexistent id gets the same answer."""
    body = await execute_list_add(
        {"text": "x", "question_id": "dec_does_not_exist"},
        _request(env["app"], "agent-a"),
    )
    assert body.get("error") == "not found", body


@pytest.mark.asyncio
async def test_list_add_control_succeeds_without_question_id(env):
    """The control beside the refusals: no question_id, it succeeds."""
    body = await execute_list_add({"text": "plain"}, _request(env["app"], "agent-a"))
    assert body.get("ok") is True, body


@pytest.mark.asyncio
async def test_list_change_accepts_question_id(env):
    """list_change takes an optional question_id (item 1)."""
    store, cid_a = env["store"], env["cid_a"]
    dstore = env["app"].state.decision_store
    dec = await dstore.create(
        from_agent="agent-a", question="which one?", type="approve_deny",
        user_id=env["owner_user"]["id"],
    )
    item = await _add(store, cid_a, "the task")
    body = await execute_list_change(
        {"item_id": item["id"], "state": "asks", "question_id": dec["id"],
         "base_version": item["version"]},
        _request(env["app"], "agent-a"),
    )
    assert body.get("ok") is True, body
    again = await store.get_item(item["id"])
    assert again["question_id"] == dec["id"] and again["state"] == "asks"


@pytest.mark.asyncio
async def test_list_change_question_from_another_agent_is_not_found(env):
    dstore = env["app"].state.decision_store
    dec = await dstore.create(
        from_agent="agent-b", question="theirs", type="approve_deny",
        user_id=env["owner_user"]["id"],
    )
    item = await _add(env["store"], env["cid_a"], "x")
    body = await execute_list_change(
        {"item_id": item["id"], "state": "asks", "question_id": dec["id"],
         "base_version": item["version"]},
        _request(env["app"], "agent-a"),
    )
    assert body.get("error") == "not found", body


# ---------------------------------------------------------------------------
# Item 2: list_show returns asked, project_id and card_id when set.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_show_returns_asked_project_and_card(env):
    """list_show returns the person's own words (asked) and project_id /
    card_id when set (item 2)."""
    store, cid_a = env["store"], env["cid_a"]
    item = await store.add_item(
        agent_id=cid_a, text="the task", asked="the person's words",
        added_by=cid_a, project_id="proj-1", card_id="card-9",
    )
    body = await execute_list_show({}, _request(env["app"], "agent-a"))
    shown = next(i for i in body["items"] if i["id"] == item["id"])
    assert shown.get("asked") == "the person's words"
    assert shown.get("project_id") == "proj-1"
    assert shown.get("card_id") == "card-9"


@pytest.mark.asyncio
async def test_list_show_omits_unset_project_and_card(env):
    """project_id / card_id are omitted when not set (no null noise)."""
    store, cid_a = env["store"], env["cid_a"]
    item = await _add(store, cid_a, "plain")
    body = await execute_list_show({}, _request(env["app"], "agent-a"))
    shown = next(i for i in body["items"] if i["id"] == item["id"])
    assert "project_id" not in shown
    assert "card_id" not in shown
    assert shown.get("asked") == ""


# ---------------------------------------------------------------------------
# Item 3: list_show filters by state; list_order takes id:position pairs.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_show_filters_by_state(env):
    """list_show filters with state (item 3)."""
    store, cid_a = env["store"], env["cid_a"]
    one = await _add(store, cid_a, "open item")
    two = await _add(store, cid_a, "working item")
    await store.change_item(two["id"], by=cid_a, base_version=two["version"],
                            state="working")
    body = await execute_list_show({"state": "working"}, _request(env["app"], "agent-a"))
    ids = [i["id"] for i in body["items"]]
    assert ids == [two["id"]]


@pytest.mark.asyncio
async def test_list_show_unknown_state_is_refused(env):
    """An unknown state is refused, not silently ignored."""
    body = await execute_list_show({"state": "nonsense"}, _request(env["app"], "agent-a"))
    assert "error" in body


# list_order is NOT changed here: the MCP tool keeps taking plain ids (item 3
# corrects the TEXT that wrongly says pairs, not the tool; taosctl keeps pairs).
# The plain-id order behaviour is already covered by test_list_tools.py.


# ---------------------------------------------------------------------------
# Item 4: base_version: true is refused (bool is an int in Python).
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_change_refuses_bool_base_version(env):
    """base_version: true is refused, not accepted as integer 1 (item 4)."""
    item = await _add(env["store"], env["cid_a"], "task")
    body = await execute_list_change(
        {"item_id": item["id"], "state": "working", "base_version": True},
        _request(env["app"], "agent-a"),
    )
    assert "error" in body, "base_version: true must be refused"


@pytest.mark.asyncio
async def test_list_change_control_integer_base_version(env):
    """The control beside the refusal: an integer base_version succeeds."""
    item = await _add(env["store"], env["cid_a"], "task")
    body = await execute_list_change(
        {"item_id": item["id"], "state": "working", "base_version": item["version"]},
        _request(env["app"], "agent-a"),
    )
    assert body.get("ok") is True, body


# ---------------------------------------------------------------------------
# Item 5: the whole circle through the real caller (skill-exec HTTP route).
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_the_whole_circle_through_the_real_caller(env):
    """list_add -> question asked -> list_change to asks with question_id ->
    person answers -> list_show says open (item 5).

    Driven through the REAL caller: the agent's tool calls go over the
    skill-exec HTTP route with its bound local token (the assignment fence and
    credential-injected identity included), and the person answers over the
    decisions route. This is the circle the manual describes.
    """
    app = env["app"]
    cid_a = env["cid_a"]
    owner = env["owner_user"]
    skills = app.state.skills

    # The agent may only run skills assigned to it (the fence in run_skill).
    for tool in ("list_add", "list_change", "list_show", "request_decision"):
        await skills.assign_skill("agent-a", tool)

    a = env["a"]  # agent-a's bound local-token client

    # 1. list_add through the real caller.
    r = await a.post("/api/skill-exec/list_add/call",
                     json={"args": {"text": "the task", "asked": "do it"}})
    assert r.status_code == 200, r.text
    item_id = r.json()["item"]["id"]

    # 2. The question is asked (agent-a asks, owner will answer).
    dstore = app.state.decision_store
    dec = await dstore.create(
        from_agent="agent-a", question="which option?", type="approve_deny",
        user_id=owner["id"],
    )
    dec_id = dec["id"]

    # 3. list_change to asks with question_id through the real caller.
    r = await a.post("/api/skill-exec/list_change/call",
                     json={"args": {"item_id": item_id, "state": "asks",
                                    "question_id": dec_id, "base_version": 1}})
    assert r.status_code == 200, r.text
    again = await app.state.agent_list_store.get_item(item_id)
    assert again["state"] == "asks" and again["question_id"] == dec_id

    # 4. The person answers the question through the real route.
    r = await env["owner_client"].post(
        f"/api/decisions/{dec_id}/answer", json={"value": "yes"},
    )
    assert r.status_code == 200, r.text

    # 5. list_show says the item is back to open.
    r = await a.post("/api/skill-exec/list_show/call", json={"args": {}})
    assert r.status_code == 200, r.text
    shown = next(i for i in r.json()["items"] if i["id"] == item_id)
    assert shown["state"] == "open", f"the answered question did not reopen: {shown}"
