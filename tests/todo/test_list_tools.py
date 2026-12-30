"""tsk-2g3oow: the four list tools act on the SIGNED-IN agent's own list.

Care items under test (msg 17379):
1. The agent is ALWAYS the signed-in one. No argument names another agent, and
   a made-up extra argument is REFUSED, not ignored.
3. An item changed meanwhile is not overwritten (the version rule).
4. done needs proof and dropped needs a reason, through the tools too.

Every refusal has a control that succeeds beside it. The executors are driven
directly with a request stub whose credential carries the bound agent name
(``request.state.agent_name``), exactly the identity a bound local token sets;
identity resolves through the registry to the canonical id, never from an
argument. The store (the real AgentListStore) enforces proof/reason/version.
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
    """A request stub whose credential binds *agent_name* (a bound local token
    sets ``request.state.agent_name``; ``via`` marks it an agent caller)."""
    state = SimpleNamespace(via="local_token", agent_name=agent_name)
    return SimpleNamespace(state=state, app=SimpleNamespace(state=app.state))


async def _add(store, canonical, text, asked=""):
    return await store.add_item(agent_id=canonical, text=text, asked=asked,
                                added_by=canonical)


# ---------------------------------------------------------------------------
# list_show: the signed-in agent sees its OWN list, never another's.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_show_returns_only_the_signed_in_agents_items(env):
    store, cid_a, cid_b = env["store"], env["cid_a"], env["cid_b"]
    await _add(store, cid_a, "a task")
    await _add(store, cid_b, "b task")

    body = await execute_list_show({}, _request(env["app"], "agent-a"))
    texts = [i["text"] for i in body["items"]]
    assert "a task" in texts
    assert "b task" not in texts, "list_show leaked another agent's item"


@pytest.mark.asyncio
async def test_list_show_refuses_a_made_up_argument(env):
    """A made-up extra argument is refused, not ignored (care item 1)."""
    body = await execute_list_show({"nonsense": "x"}, _request(env["app"], "agent-a"))
    assert "error" in body, "a made-up argument must be refused, not ignored"


@pytest.mark.asyncio
async def test_list_show_control_succeeds_with_no_arguments(env):
    """The control beside the refusal: no arguments, it succeeds."""
    await _add(env["store"], env["cid_a"], "a task")
    body = await execute_list_show({}, _request(env["app"], "agent-a"))
    assert "items" in body and "error" not in body


@pytest.mark.asyncio
async def test_list_show_without_a_sign_in_is_refused(env):
    """No agent credential: refused, never a free-for-all over every list."""
    body = await execute_list_show({}, _request(env["app"], None))
    assert "error" in body


# ---------------------------------------------------------------------------
# list_add: records the person's own words; identity from the credential.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_add_records_the_persons_words(env):
    store, cid_a = env["store"], env["cid_a"]
    body = await execute_list_add(
        {"text": "fix the dock", "asked": "the dock vanishes"},
        _request(env["app"], "agent-a"),
    )
    assert body.get("ok") is True, body
    items = await store.list_items(agent_id=cid_a)
    assert any(i["text"] == "fix the dock" and i["asked"] == "the dock vanishes"
               for i in items)


@pytest.mark.asyncio
async def test_list_add_refuses_a_made_up_argument(env):
    body = await execute_list_add(
        {"text": "x", "project_id": "p"}, _request(env["app"], "agent-a")
    )
    assert "error" in body


@pytest.mark.asyncio
async def test_list_add_control_succeeds(env):
    body = await execute_list_add(
        {"text": "ok task"}, _request(env["app"], "agent-a")
    )
    assert body.get("ok") is True


@pytest.mark.asyncio
async def test_list_add_refuses_an_agent_naming_argument(env):
    """Care item 1: no argument may name another agent."""
    body = await execute_list_add(
        {"text": "x", "agent_id": env["cid_b"]}, _request(env["app"], "agent-a")
    )
    assert "error" in body, "an agent-naming argument must be refused"
    # and nothing landed on the other agent's list
    assert await env["store"].list_items(agent_id=env["cid_b"]) == []


# ---------------------------------------------------------------------------
# list_change: done needs proof, dropped needs a reason (care item 4).
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_change_done_without_proof_is_refused(env):
    store, cid_a = env["store"], env["cid_a"]
    item = await _add(store, cid_a, "task")
    body = await execute_list_change(
        {"item_id": item["id"], "state": "done", "base_version": item["version"]},
        _request(env["app"], "agent-a"),
    )
    assert "error" in body, "done without proof must be refused"
    again = await store.get_item(item["id"])
    assert again["state"] != "done"


@pytest.mark.asyncio
async def test_list_change_done_with_proof_succeeds(env):
    """The control beside the refusal: done WITH proof succeeds."""
    store, cid_a = env["store"], env["cid_a"]
    item = await _add(store, cid_a, "task")
    body = await execute_list_change(
        {"item_id": item["id"], "state": "done", "proof": "the test passed",
         "base_version": item["version"]},
        _request(env["app"], "agent-a"),
    )
    assert body.get("ok") is True, body
    again = await store.get_item(item["id"])
    assert again["state"] == "done" and again["proof"] == "the test passed"


@pytest.mark.asyncio
async def test_list_change_dropped_without_reason_is_refused(env):
    store, cid_a = env["store"], env["cid_a"]
    item = await _add(store, cid_a, "task")
    body = await execute_list_change(
        {"item_id": item["id"], "state": "dropped", "base_version": item["version"]},
        _request(env["app"], "agent-a"),
    )
    assert "error" in body, "dropped without a reason must be refused"


@pytest.mark.asyncio
async def test_list_change_dropped_with_reason_succeeds(env):
    store, cid_a = env["store"], env["cid_a"]
    item = await _add(store, cid_a, "task")
    body = await execute_list_change(
        {"item_id": item["id"], "state": "dropped", "reason": "no longer wanted",
         "base_version": item["version"]},
        _request(env["app"], "agent-a"),
    )
    assert body.get("ok") is True, body


@pytest.mark.asyncio
async def test_list_change_stale_version_is_refused(env):
    """Care item 3: an item changed meanwhile is not overwritten."""
    store, cid_a = env["store"], env["cid_a"]
    item = await _add(store, cid_a, "task")
    await store.change_item(item["id"], by=cid_a, base_version=item["version"],
                            text="changed by someone else")
    body = await execute_list_change(
        {"item_id": item["id"], "text": "my overwrite", "base_version": item["version"]},
        _request(env["app"], "agent-a"),
    )
    assert body.get("error") == "version conflict", body
    again = await store.get_item(item["id"])
    assert again["text"] == "changed by someone else", "the overwrite landed"


@pytest.mark.asyncio
async def test_list_change_cannot_touch_another_agents_item(env):
    """An item on another agent's list is not found here (care item 1)."""
    store, cid_b = env["store"], env["cid_b"]
    foreign = await _add(store, cid_b, "b task")
    body = await execute_list_change(
        {"item_id": foreign["id"], "state": "done", "proof": "x",
         "base_version": foreign["version"]},
        _request(env["app"], "agent-a"),
    )
    assert body.get("error") == "not found", body
    again = await store.get_item(foreign["id"])
    assert again["state"] != "done"


# ---------------------------------------------------------------------------
# list_order: reorder the signed-in agent's own items.
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_list_order_reorders_own_items(env):
    store, cid_a = env["store"], env["cid_a"]
    one = await _add(store, cid_a, "one")
    two = await _add(store, cid_a, "two")
    body = await execute_list_order(
        {"items": [two["id"], one["id"]]}, _request(env["app"], "agent-a")
    )
    assert body.get("ok") is True, body
    items = await store.list_items(agent_id=cid_a)
    assert [i["id"] for i in items] == [two["id"], one["id"]]


@pytest.mark.asyncio
async def test_list_order_refuses_another_agents_item(env):
    """An id that is not on this agent's list is refused, not skipped."""
    store, cid_b = env["store"], env["cid_b"]
    foreign = await _add(store, cid_b, "b task")
    body = await execute_list_order(
        {"items": [foreign["id"]]}, _request(env["app"], "agent-a")
    )
    assert "error" in body


@pytest.mark.asyncio
async def test_list_order_control_succeeds(env):
    store, cid_a = env["store"], env["cid_a"]
    one = await _add(store, cid_a, "one")
    await _add(store, cid_a, "two")
    body = await execute_list_order({"items": [one["id"]]}, _request(env["app"], "agent-a"))
    assert body.get("ok") is True