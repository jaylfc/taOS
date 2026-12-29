"""RED tests for the agent list routes (tsk-gs5qe4), L1 fix round.

Rights, in the card's words:
- the agent by its own token changes its own list and reads no other;
- a person: lists of their own agents; in a project only that project's items
  of agents that belong to it; everybody else 404;
- done needs proof, dropped needs a reason (422);
- an event arrives for each change, only at the people who may see it;
- changes carry the version they are based on; an old one gets 409;
- the person's words cannot be changed by the agent (403);
- several items in one request, all or none.

Identity is the agent's OWN sign-in, never a name in the arguments. A configured
agent is attributed through its ``registry_canonical_id`` and nothing else: its
name is a slug any user can also mint as a registry display name or handle
(the ``resolve_agent_owner`` rule, point 2 of the fix round). The fixture binds
each agent's local token to its CONFIGURED name + canonical id, the way deploy
does, not to a handle.
"""

from __future__ import annotations

import pytest


# --------------------------------------------------------------- agent fencing

@pytest.mark.asyncio
async def test_agent_a_can_write_its_own_list(env):
    cid = env["cid_a"]
    resp = await env["a"].post(
        f"/api/agents/{cid}/list/items",
        json={"text": "task", "asked": "do the task"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["text"] == "task"


@pytest.mark.asyncio
async def test_agent_b_cannot_read_agent_as_list(env):
    cid = env["cid_a"]
    assert (await env["a"].get(f"/api/agents/{cid}/list")).status_code == 200
    resp = await env["b"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_agent_b_cannot_change_agent_as_item(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    change = {"state": "done", "proof": "ok", "base_version": 1}
    resp = await env["b"].patch(f"/api/agents/{cid}/list/items/{item_id}", json=change)
    assert resp.status_code == 404, resp.text
    resp = await env["a"].patch(f"/api/agents/{cid}/list/items/{item_id}", json=change)
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_person_sees_own_agents_list(env):
    cid = env["cid_a"]
    await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    resp = await env["owner_client"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 200, resp.text
    assert len(resp.json()["items"]) == 1


# --------------------------------------------------------------- proof / reason

@pytest.mark.asyncio
async def test_done_without_proof_is_422(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    change = {"state": "done", "base_version": created.json()["version"]}
    resp = await env["a"].patch(f"/api/agents/{cid}/list/items/{item_id}", json=change)
    assert resp.status_code == 422, resp.text
    assert "proof" in resp.json()["error"]
    listing = await env["a"].get(f"/api/agents/{cid}/list")
    assert listing.json()["items"] == [created.json()]
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}", json={**change, "proof": "said"}
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_dropped_without_reason_is_422(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    change = {"state": "dropped", "base_version": created.json()["version"]}
    resp = await env["a"].patch(f"/api/agents/{cid}/list/items/{item_id}", json=change)
    assert resp.status_code == 422, resp.text
    assert "reason" in resp.json()["error"]
    listing = await env["a"].get(f"/api/agents/{cid}/list")
    assert listing.json()["items"] == [created.json()]
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}", json={**change, "reason": "said"}
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_done_with_proof_succeeds(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}",
        json={"state": "done", "proof": "tested", "base_version": 1},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == "done"


# ---------------------------------------------------------------------- 409

@pytest.mark.asyncio
async def test_stale_version_is_409(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}",
        json={"state": "working", "base_version": 1},
    )
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}",
        json={"state": "done", "proof": "ok", "base_version": 1},
    )
    assert resp.status_code == 409, resp.text
    assert "item" in resp.json()


# ------------------------------------------------------------- asked immutable

@pytest.mark.asyncio
async def test_agent_cannot_change_asked(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items",
        json={"text": "task", "asked": "the person's words"},
    )
    item_id = created.json()["id"]
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}",
        json={"asked": "new words", "text": "new task", "base_version": 1},
    )
    assert resp.status_code == 403, resp.text
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}", json={"text": "new task", "base_version": 1}
    )
    assert (resp.status_code, resp.json()["asked"]) == (200, "the person's words")


# ---------------------------------------------------------------- all-or-none

@pytest.mark.asyncio
async def test_bulk_items_all_or_none(env):
    cid = env["cid_a"]
    resp = await env["a"].post(
        f"/api/agents/{cid}/list/items/bulk",
        json={"items": [
            {"text": "one", "asked": "a"},
            {"text": "", "asked": "b"},  # invalid: empty text
        ]},
    )
    assert resp.status_code in (400, 422), resp.text
    # all or none: nothing was written
    listing = await env["a"].get(f"/api/agents/{cid}/list")
    assert listing.json()["items"] == []


# P6: reorder is one transaction, carries the versions, emits an event per moved
# item, and records "who" for a person too.

@pytest.mark.asyncio
async def test_reorder_one_transaction_event_per_item_and_who_for_person(env):
    cid = env["cid_a"]
    owner_uid = env["owner_user"]["id"]
    bus = env["app"].state.event_bus
    owner_q = await bus.subscribe(f"user:{owner_uid}")

    one = (await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "one", "asked": "a"}
    )).json()
    two = (await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "two", "asked": "a"}
    )).json()

    # A person reorders, carrying each item's version.
    resp = await env["owner_client"].put(
        f"/api/agents/{cid}/list/items/reorder",
        json={"items": [
            {"id": two["id"], "position": 0, "base_version": two["version"]},
            {"id": one["id"], "position": 1, "base_version": one["version"]},
        ]},
    )
    assert resp.status_code == 200, resp.text
    moved = resp.json()["items"]
    assert [i["id"] for i in moved] == [two["id"], one["id"]]
    assert [i["position"] for i in moved] == [0, 1]

    # An event per moved item reaches the owner.
    events = []
    while not owner_q.empty():
        events.append(owner_q.get_nowait())
    reordered = [e for e in events if e.payload.get("what") == "reordered"]
    assert len(reordered) == 2, f"expected one event per moved item, got {len(reordered)}"

    # "who" is recorded for a person too (the session user, not the agent).
    for item in moved:
        history = await env["store"].history_for_item(item["id"])
        move_rows = [h for h in history if h.get("position") is not None]
        assert move_rows, "the move must be in the history"
        assert move_rows[-1]["who"] == owner_uid, (
            "a person's reorder records the person, not the agent"
        )


@pytest.mark.asyncio
async def test_reorder_stale_version_is_409(env):
    cid = env["cid_a"]
    one = (await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "one", "asked": "a"}
    )).json()
    two = (await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "two", "asked": "a"}
    )).json()
    # Move two out from under the request, then reorder with the old version.
    await env["a"].patch(
        f"/api/agents/{cid}/list/items/{two['id']}",
        json={"state": "working", "base_version": 1},
    )
    resp = await env["a"].put(
        f"/api/agents/{cid}/list/items/reorder",
        json={"items": [
            {"id": two["id"], "position": 0, "base_version": 1},  # stale
            {"id": one["id"], "position": 1, "base_version": one["version"]},
        ]},
    )
    assert resp.status_code == 409, resp.text
    assert "item" in resp.json()


# ---------------------------------------------------------- project no-hint view

@pytest.mark.asyncio
async def test_project_view_shows_only_that_projects_items(env):
    cid = env["cid_a"]
    pid = env["project"]["id"]
    # The agent must be a member of the project to write into it (point 7);
    # reuse the project's own membership row, not a re-written owner check.
    await env["app"].state.project_store.add_member(pid, cid, "native")
    # one item in the project, one not
    await env["a"].post(
        f"/api/agents/{cid}/list/items",
        json={"text": "in-project", "asked": "a", "project_id": pid},
    )
    await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "outside", "asked": "a"}
    )
    resp = await env["owner_client"].get(f"/api/projects/{pid}/agent-lists")
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert [i["text"] for i in items] == ["in-project"]


# ------------------------------------------------------------------- migration

@pytest.mark.asyncio
async def test_data_folder_from_today_starts_and_gets_tables(env):
    store = env["store"]
    cur = await store._db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name="
        "'agent_list_items'"
    )
    row = await cur.fetchone()
    assert row is not None



# --------------------------------------------- found while reading before merge

@pytest.mark.asyncio
async def test_an_agent_cannot_read_the_project_view(env):
    """An agent's own token stands for its owner elsewhere; here it would show it every other agent's list."""
    pid = env["project"]["id"]
    await env["app"].state.project_store.add_member(pid, env["cid_a"], "native")
    await env["app"].state.project_store.add_member(pid, env["cid_b"], "native")
    r = await env["a"].post(
        f"/api/agents/{env['cid_a']}/list/items", json={"text": "of agent a", "project_id": pid}
    )
    assert r.status_code == 200, r.text
    resp = await env["b"].get(f"/api/projects/{pid}/agent-lists")
    assert resp.status_code == 404, resp.text
    assert "of agent a" not in resp.text
    allowed = await env["owner_client"].get(f"/api/projects/{pid}/agent-lists")
    assert [i["text"] for i in allowed.json()["items"]] == ["of agent a"]


@pytest.mark.asyncio
async def test_project_view_leaves_out_an_agent_that_left(env):
    pid, pstore = env["project"]["id"], env["app"].state.project_store
    for key in ("cid_a", "cid_b"):
        await pstore.add_member(pid, env[key], "native")
    for who, key in (("a", "cid_a"), ("b", "cid_b")):
        r = await env[who].post(
            f"/api/agents/{env[key]}/list/items", json={"text": f"item of {who}", "project_id": pid}
        )
        assert r.status_code == 200, r.text
    await pstore.remove_member(pid, env["cid_a"])
    resp = await env["owner_client"].get(f"/api/projects/{pid}/agent-lists")
    assert [i["text"] for i in resp.json()["items"]] == ["item of b"]
    # nothing is lost: the agent's own list still has it
    own = await env["a"].get(f"/api/agents/{env['cid_a']}/list")
    assert [i["text"] for i in own.json()["items"]] == ["item of a"]


@pytest.mark.asyncio
async def test_reorder_without_a_version_is_422(env):
    cid = env["cid_a"]
    one = (await env["a"].post(f"/api/agents/{cid}/list/items", json={"text": "one"})).json()
    resp = await env["a"].put(
        f"/api/agents/{cid}/list/items/reorder", json={"items": [{"id": one["id"], "position": 3}]}
    )
    assert resp.status_code == 422, resp.text
    resp = await env["a"].put(
        f"/api/agents/{cid}/list/items/reorder",
        json={"items": [{"id": one["id"], "position": 3, "base_version": 1}]},
    )
    assert resp.status_code == 200, resp.text
