"""L1 fix-round tests for the agent list routes (tsk-gs5qe4).

The eleven review points, each with a test that fails first on the base. Kept
in a separate module from ``test_agent_list_routes`` so both stay under the
project's file-size rule.

Identity is the agent's OWN sign-in, never a name in the arguments. A configured
agent is attributed through its ``registry_canonical_id`` and nothing else: its
name is a slug any user can also mint as a registry display name or handle (the
``resolve_agent_owner`` rule, point 2). The fixtures bind each agent's local
token to its CONFIGURED name + canonical id, the way deploy does, not to a
handle.
"""

from __future__ import annotations

import asyncio

import pytest


# P2: identity through the configured registry_canonical_id only. A configured
# agent "helper-2" is reached by its OWN list; another agent that holds "helper-2"
# as a registry slug or handle cannot stand in for it.

@pytest.mark.asyncio
async def test_configured_agent_reaches_its_own_list_by_canonical_id(collision_env):
    """X (configured "helper-2") writes and reads its OWN list by canonical id."""
    cid = collision_env["cid_x"]
    resp = await collision_env["x"].post(
        f"/api/agents/{cid}/list/items", json={"text": "mine", "asked": "a"}
    )
    assert resp.status_code == 200, resp.text
    listing = await collision_env["x"].get(f"/api/agents/{cid}/list")
    assert listing.status_code == 200, listing.text


@pytest.mark.asyncio
async def test_person_reaches_configured_agent_not_the_collider(collision_env):
    """The owner reaches X's list by the configured name; the path id resolves
    through the canonical id, never the collider's slug or handle."""
    cid = collision_env["cid_x"]
    await collision_env["x"].post(
        f"/api/agents/{cid}/list/items", json={"text": "mine", "asked": "a"}
    )
    # By canonical id and by the configured name "helper-2" both reach X's list.
    for path_id in (cid, "helper-2"):
        resp = await collision_env["owner_client"].get(f"/api/agents/{path_id}/list")
        assert resp.status_code == 200, (path_id, resp.text)
        assert [i["text"] for i in resp.json()["items"]] == ["mine"]


@pytest.mark.asyncio
async def test_a_stranger_cannot_reach_the_list_by_the_colliding_spelling(collision_env):
    """The person who owns the collider gets 404 for X's list under the shared
    spelling and under X's id; the same calls work for X's own person."""
    cid, stranger = collision_env["cid_x"], collision_env["stranger"]
    r = await collision_env["x"].post(f"/api/agents/{cid}/list/items", json={"text": "mine"})
    assert r.status_code == 200, r.text
    for path_id in ("helper-2", cid):
        allowed = await collision_env["owner_client"].get(f"/api/agents/{path_id}/list")
        assert [i["text"] for i in allowed.json()["items"]] == ["mine"]
        resp = await stranger.get(f"/api/agents/{path_id}/list")
        assert resp.status_code == 404, (path_id, resp.text)
        assert "mine" not in resp.text
    # The stranger is a working caller: the list of their own agent opens.
    own = await stranger.get(f"/api/agents/{collision_env['collider']['canonical_id']}/list")
    assert (own.status_code, own.json()) == (200, {"items": []})


# P3: an agent with a registry JWT (all our own seats) can get in. The four agent
# routes are allowlisted; the route verifies the JWT identity == the path
# canonical id; rotation cutoff honoured; suspended/superseded refused.

@pytest.mark.asyncio
async def test_registry_jwt_agent_its_own_list_200(seat_env):
    cid = seat_env["cid_a"]
    resp = await seat_env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "seat task", "asked": "a"}
    )
    assert resp.status_code == 200, resp.text
    listing = await seat_env["a"].get(f"/api/agents/{cid}/list")
    assert listing.status_code == 200, listing.text


@pytest.mark.asyncio
async def test_registry_jwt_agent_other_list_404(seat_env):
    cid = seat_env["cid_a"]
    assert (await seat_env["a"].get(f"/api/agents/{cid}/list")).status_code == 200
    # B's token reaching A's list: 404 (existence hiding), not 200.
    resp = await seat_env["b"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_registry_jwt_suspended_agent_refused(seat_env):
    """A suspended identity's token is refused (the route verifies active)."""
    app = seat_env["app"]
    registry = app.state.agent_registry
    cid = seat_env["cid_b"]
    assert (await seat_env["b"].get(f"/api/agents/{cid}/list")).status_code == 200
    await registry.set_status(cid, "suspended")
    resp = await seat_env["b"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_registry_jwt_superseded_token_refused(seat_env):
    """A token issued before a rotation cutoff is refused (rotation honoured)."""
    app = seat_env["app"]
    registry = app.state.agent_registry
    cid = seat_env["cid_b"]
    assert (await seat_env["b"].get(f"/api/agents/{cid}/list")).status_code == 200
    # Bump the cutoff past "now", superseding B's current token.
    await registry.bump_token_min_iat(cid, 2_000_000_000)
    resp = await seat_env["b"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 404, resp.text


# P4: the event of an agent's own change reaches the OWNER's stream, not the
# agent's own name and not another person's.

@pytest.mark.asyncio
async def test_event_of_agent_change_reaches_owner_not_others(env):
    app = env["app"]
    cid = env["cid_a"]
    owner_uid = env["owner_user"]["id"]

    bus = app.state.event_bus
    owner_q = await bus.subscribe(f"user:{owner_uid}")
    other_q = await bus.subscribe("user:someone-else")

    resp = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    assert resp.status_code == 200, resp.text

    owner_got = None
    try:
        owner_got = owner_q.get_nowait()
    except asyncio.QueueEmpty:
        owner_got = None
    assert owner_got is not None, "the owner's stream must get the change event"
    assert owner_got.payload.get("agent_id") == cid

    # Another person's stream gets nothing.
    assert other_q.empty(), "another person's stream must not get the event"


# P5: the version check is atomic. Two changes from the same version: one wins,
# one gets 409 (the store refuses the stale one inside one transaction).

@pytest.mark.asyncio
async def test_two_same_version_changes_one_wins_one_conflicts(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]

    async def change(label):
        return await env["a"].patch(
            f"/api/agents/{cid}/list/items/{item_id}",
            json={"state": label, "base_version": 1},
        )

    results = await asyncio.gather(change("working"), change("asks"))
    codes = sorted(r.status_code for r in results)
    assert codes == [200, 409], f"expected one 200 and one 409, got {codes}"


@pytest.mark.asyncio
async def test_change_without_base_version_is_422(env):
    """P5: base_version is required on PATCH (422 without)."""
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}", json={"state": "working"}
    )
    assert resp.status_code == 422, resp.text
    assert "base_version" in resp.text
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}", json={"state": "working", "base_version": 1}
    )
    assert resp.status_code == 200, resp.text


# P6: bulk is all or none even when a LATER item is invalid (asked too long).

@pytest.mark.asyncio
async def test_bulk_later_item_too_long_writes_nothing(env):
    cid = env["cid_a"]
    resp = await env["a"].post(
        f"/api/agents/{cid}/list/items/bulk",
        json={"items": [
            {"text": "one", "asked": "a"},
            {"text": "two", "asked": "x" * 20001},  # asked too long
        ]},
    )
    assert resp.status_code in (400, 422), resp.text
    listing = await env["a"].get(f"/api/agents/{cid}/list")
    assert listing.json()["items"] == [], "all or none: nothing written"
    resp = await env["a"].post(
        f"/api/agents/{cid}/list/items/bulk",
        json={"items": [{"text": "one", "asked": "a"}, {"text": "two", "asked": "x" * 20000}]},
    )
    assert [i["text"] for i in resp.json()["items"]] == ["one", "two"]


# P7: an agent cannot put text into a project it is not a member of.

@pytest.mark.asyncio
async def test_agent_cannot_add_to_a_project_it_is_not_a_member_of(env):
    """The agent is not a member of the project; adding to it is 404."""
    cid = env["cid_a"]
    pid = env["project"]["id"]
    resp = await env["a"].post(
        f"/api/agents/{cid}/list/items",
        json={"text": "sneak", "asked": "a", "project_id": pid},
    )
    assert resp.status_code == 404, resp.text
    # Nothing landed in the project view either.
    listing = await env["owner_client"].get(f"/api/projects/{pid}/agent-lists")
    assert listing.json()["items"] == []
    # The same request works once the agent is in the project.
    await env["app"].state.project_store.add_member(pid, cid, "native")
    resp = await env["a"].post(
        f"/api/agents/{cid}/list/items",
        json={"text": "sneak", "asked": "a", "project_id": pid},
    )
    assert resp.status_code == 200, resp.text


# P10: text is correctable on PATCH; asked is refused 403 for persons too.

@pytest.mark.asyncio
async def test_person_can_correct_text_but_not_asked(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items",
        json={"text": "old text", "asked": "the words"},
    )
    item_id = created.json()["id"]
    # text is correctable (person, with base_version).
    resp = await env["owner_client"].patch(
        f"/api/agents/{cid}/list/items/{item_id}",
        json={"text": "new text", "base_version": 1},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["text"] == "new text"
    # asked is fixed for good, for persons too: 403, not silently dropped.
    resp = await env["owner_client"].patch(
        f"/api/agents/{cid}/list/items/{item_id}",
        json={"asked": "new words", "base_version": 2},
    )
    assert resp.status_code == 403, resp.text

# --------------------------------------------- found while reading before merge

@pytest.mark.asyncio
async def test_a_registry_seat_is_named_in_the_history(seat_env):
    cid = seat_env["cid_a"]
    r = await seat_env["a"].post(f"/api/agents/{cid}/list/items", json={"text": "mine"})
    assert r.status_code == 200, r.text
    assert r.json()["added_by"] == cid
    history = await seat_env["store"].history_for_item(r.json()["id"])
    assert [h["who"] for h in history] == [cid]


@pytest.mark.asyncio
async def test_an_agent_without_an_owner_sends_no_event(seat_env, monkeypatch, as_registry_agent):
    from tinyagentos.routes import agent_list_support

    sent = []

    async def _emit(_state, event):
        sent.append(event.targets)

    monkeypatch.setattr(agent_list_support, "emit_event", _emit)
    app = seat_env["app"]
    lone = await app.state.agent_registry.register(framework="none", display_name="Lone", user_id="")
    async with await as_registry_agent(app, lone["canonical_id"]) as client:
        r = await client.post(f"/api/agents/{lone['canonical_id']}/list/items", json={"text": "x"})
    assert r.status_code == 200, r.text
    assert sent == []
