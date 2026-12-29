"""A project member may be stored under any spelling of the agent (tsk-gs5qe4).

Older projects hold a registry handle, a configured name or the configured hex
id. The agent list routes find the agent behind each spelling; the add route
stores a registry agent under its canonical id.
"""

from __future__ import annotations

import pytest

HEX_ID = "91a640130122"


async def _add(env, client, cid: str, text: str = "in the project"):
    return await client.post(
        f"/api/agents/{cid}/list/items",
        json={"text": text, "project_id": env["project"]["id"]},
    )


async def _view(env) -> list[str]:
    resp = await env["owner_client"].get(f"/api/projects/{env['project']['id']}/agent-lists")
    assert resp.status_code == 200, resp.text
    return [i["text"] for i in resp.json()["items"]]


async def _join(env, agent_id: str) -> dict:
    resp = await env["owner_client"].post(
        f"/api/projects/{env['project']['id']}/members",
        json={"mode": "native", "agent_id": agent_id},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.asyncio
@pytest.mark.parametrize("spelling", ["agent-a", HEX_ID, "a-handle", "canonical"])
async def test_a_stored_member_is_found_under_every_spelling(env, spelling):
    app, cid = env["app"], env["cid_a"]
    app.state.config.agents[0]["id"] = HEX_ID
    await app.state.agent_registry.update(cid, handle="a-handle")
    assert (await _add(env, env["a"], cid)).status_code == 404
    await app.state.project_store.add_member(
        env["project"]["id"], cid if spelling == "canonical" else spelling, "native"
    )
    resp = await _add(env, env["a"], cid)
    assert resp.status_code == 200, resp.text
    assert await _view(env) == ["in the project"]
    # The membership is this agent's, not everybody's.
    assert (await _add(env, env["b"], env["cid_b"])).status_code == 404


@pytest.mark.asyncio
async def test_a_configured_name_is_not_the_agent_with_that_handle(collision_env, as_registry_agent):
    app, cid = collision_env["app"], collision_env["cid_x"]
    owner = collision_env["owner_user"]["id"]
    pstore = app.state.project_store
    env = {**collision_env, "project": await pstore.create_project("P", "p", owner, user_id=owner)}
    await pstore.add_member(env["project"]["id"], "helper-2", "native")
    collider = env["collider"]["canonical_id"]
    async with await as_registry_agent(app, collider) as other:
        assert (await _add(env, other, collider)).status_code == 404
    assert (await _add(env, env["x"], cid)).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["human", "clone"])
async def test_only_a_native_member_stands_for_the_agent(env, kind):
    """A contact, or the copy of another agent, that is spelled like agent A."""
    pid, pstore = env["project"]["id"], env["app"].state.project_store
    await pstore.add_member(pid, "agent-a", kind)
    assert (await _add(env, env["a"], env["cid_a"])).status_code == 404
    await pstore.add_member(pid, env["cid_a"], "native")
    assert (await _add(env, env["a"], env["cid_a"])).status_code == 200


@pytest.mark.asyncio
async def test_a_handle_that_went_to_a_new_agent_brings_no_membership(env, as_registry_agent):
    app, registry = env["app"], env["app"].state.agent_registry
    owner = env["owner_user"]["id"]
    old = await registry.register(
        framework="none", display_name="Old", handle="helper", user_id=owner
    )
    await app.state.project_store.add_member(env["project"]["id"], "helper", "native")
    async with await as_registry_agent(app, old["canonical_id"]) as client:
        assert (await _add(env, client, old["canonical_id"])).status_code == 200
    await registry.revoke(old["canonical_id"])
    new = await registry.register(
        framework="none", display_name="New", handle="helper", user_id=owner
    )
    async with await as_registry_agent(app, new["canonical_id"]) as client:
        assert (await _add(env, client, new["canonical_id"])).status_code == 404
        # Added by the person, the new agent is in under its own id.
        assert (await _join(env, "helper"))["member_id"] == new["canonical_id"]
        assert (await _add(env, client, new["canonical_id"])).status_code == 200


@pytest.mark.asyncio
async def test_the_add_route_stores_a_registry_agent_under_its_canonical_id(
    env, as_registry_agent
):
    app, pid = env["app"], env["project"]["id"]
    seat = await app.state.agent_registry.register(
        framework="none", display_name="Seat", handle="seat", user_id=env["owner_user"]["id"]
    )
    cid = seat["canonical_id"]
    assert (await _join(env, "seat"))["member_id"] == cid
    async with await as_registry_agent(app, cid) as client:
        assert (await _add(env, client, cid)).status_code == 200
    assert await _view(env) == ["in the project"]
    # The spelling a caller added is also the one it may name afterwards.
    lead = await env["owner_client"].patch(
        f"/api/projects/{pid}/lead", json={"member_id": "seat"}
    )
    assert (lead.status_code, lead.json()["lead_member_id"]) == (200, cid)
    gone = await env["owner_client"].delete(f"/api/projects/{pid}/members/seat")
    assert gone.status_code == 200, gone.text
    assert await app.state.project_store.list_members(pid) == []


@pytest.mark.asyncio
async def test_adding_an_agent_again_makes_no_second_member(env):
    app, pid = env["app"], env["project"]["id"]
    app.state.config.agents[0]["id"] = HEX_ID
    # A configured agent keeps its hex id: tasks, routines and the a2a channel
    # of a project are keyed by it.
    assert (await _join(env, HEX_ID))["member_id"] == HEX_ID
    for spelling in ("agent-a", env["cid_a"], HEX_ID):
        assert (await _join(env, spelling))["member_id"] == HEX_ID
    # An id nobody knows is kept as it was given.
    assert (await _join(env, "unknown-agent"))["member_id"] == "unknown-agent"
    members = await app.state.project_store.list_members(pid)
    assert [m["member_id"] for m in members] == [HEX_ID, "unknown-agent"]
