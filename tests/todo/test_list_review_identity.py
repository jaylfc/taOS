"""Who the list tools and request_decision act for (tsk-2g3oow review round 3).

Every call goes through the real skill-exec route with a real credential: a
bound local token or a registry JWT. Nothing about the caller is faked.
"""
from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_registry_store import mint_registry_token

from .conftest import bound_agent_client

LIST_SKILLS = ("list_show", "list_add", "list_change", "list_order", "request_decision")


async def _assign(app, name: str) -> None:
    for skill in LIST_SKILLS:
        await app.state.skills.assign_skill(name, skill)


async def _call(client, skill: str, args: dict, **extra) -> dict:
    r = await client.post(f"/api/skill-exec/{skill}/call", json={"args": args, **extra})
    assert r.status_code == 200, f"{r.status_code} {r.text}"
    return r.json()


def _jwt_client(app, canonical_id: str) -> AsyncClient:
    priv, _pub = app.state.agent_registry_keypair
    token = mint_registry_token(canonical_id, priv, framework="none")
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


async def _native(env) -> str:
    record = await env["app"].state.agent_registry.register(
        framework="none", display_name="Native one", origin="taos-native",
        user_id=env["owner_user"]["id"],
    )
    return record["canonical_id"]


# -- point 9: a natively signed-in agent ---------------------------------------


@pytest.mark.asyncio
async def test_a_native_agent_reaches_its_own_list(env):
    cid = await _native(env)
    async with _jwt_client(env["app"], cid) as client:
        added = await _call(client, "list_add", {"text": "native task"}, agent_name="agent-a")
        assert added.get("ok") is True, added
        shown = await _call(client, "list_show", {})
    assert [i["text"] for i in shown["items"]] == ["native task"]
    assert [i["text"] for i in await env["store"].list_items(agent_id=cid)] == ["native task"]
    assert await env["store"].list_items(agent_id=env["cid_a"]) == []


@pytest.mark.asyncio
async def test_a_person_and_the_host_token_still_get_no_agent(env):
    host = env["app"].state.auth.get_local_token()
    async with AsyncClient(
        transport=ASGITransport(app=env["app"]), base_url="http://test",
        headers={"Authorization": f"Bearer {host}"},
    ) as host_client:
        for client in (env["owner_client"], host_client):
            body = await _call(client, "list_add", {"text": "x"}, agent_name="agent-a")
            assert body == {"error": "list_add requires an agent sign-in"}
    assert await env["store"].list_items(agent_id=env["cid_a"]) == []


# -- point 10: a configured name that equals another agent's canonical id ------


@pytest.mark.asyncio
async def test_a_name_spelled_like_anothers_id_never_reaches_that_list(env):
    app, store, cid_b = env["app"], env["store"], env["cid_b"]
    owner = env["owner_user"]["id"]
    record = await app.state.agent_registry.register(
        framework="none", display_name="Clash", user_id=owner,
    )
    cid_x = record["canonical_id"]
    app.state.config.agents.append(
        {"name": cid_b, "registry_canonical_id": cid_x, "user_id": owner})
    await _assign(app, cid_b)
    theirs = await store.add_item(agent_id=cid_b, text="b task", added_by=cid_b)
    question = await app.state.decision_store.create(
        from_agent=cid_b, question="b asks", type="approve_deny", user_id=owner)
    async with await bound_agent_client(app, cid_b, cid_x) as client:
        assert (await _call(client, "list_show", {}))["items"] == []
        added = await _call(client, "list_add", {"text": "x task"})
        assert added.get("ok") is True, added
        changed = await _call(client, "list_change", {
            "item_id": theirs["id"], "state": "working", "base_version": theirs["version"]})
        assert changed == {"error": "not found"}
        linked = await _call(client, "list_add", {"text": "y", "question_id": question["id"]})
        assert linked == {"error": "not found"}
    assert [i["text"] for i in await store.list_items(agent_id=cid_b)] == ["b task"]
    assert (await store.get_item(theirs["id"]))["state"] == "open"
    assert [i["text"] for i in await store.list_items(agent_id=cid_x)] == ["x task"]
    # B's own token still reaches B's list and nothing of the other agent's.
    await _assign(app, "agent-b")
    async with _jwt_client(app, cid_b) as other:
        assert [i["text"] for i in (await _call(other, "list_show", {}))["items"]] == ["b task"]


@pytest.mark.asyncio
async def test_the_mcp_route_reaches_the_keys_own_list(env):
    """An agent's key over /mcp/agent is a bound name like any other."""
    from tinyagentos.llm_gateway.auth import mint_gateway_key

    app = env["app"]
    await _assign(app, "agent-a")
    key = mint_gateway_key(bound_to="agent-a", kind="agent", allowed_models=["m"],
                           data_dir=app.state.data_dir)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as bare:
        r = await bare.post(
            "/mcp/agent", headers={"Authorization": f"Bearer {key}"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                  "params": {"name": "list_add", "arguments": {"text": "over mcp"}}})
    assert r.status_code == 200, r.text
    assert r.json()["result"]["isError"] is False, r.text
    assert [i["text"] for i in await env["store"].list_items(agent_id=env["cid_a"])] == ["over mcp"]


# -- point 11: request_decision records who is signed in -----------------------


@pytest.mark.asyncio
async def test_ask_then_link_then_answer_through_the_real_producer(env):
    await _assign(env["app"], "agent-a")
    a = env["a"]
    asked = await _call(a, "request_decision", {"question": "blue?", "type": "approve_deny"})
    assert asked.get("ok") is True, asked
    decision = await env["app"].state.decision_store.get(asked["decision_id"])
    assert decision["from_agent"] == env["cid_a"]
    added = await _call(a, "list_add", {"text": "paint", "question_id": asked["decision_id"]})
    assert added.get("ok") is True, added
    item = added["item"]
    moved = await _call(a, "list_change", {
        "item_id": item["id"], "state": "asks", "base_version": item["version"]})
    assert moved["item"]["state"] == "asks", moved
    r = await env["owner_client"].post(
        f"/api/decisions/{asked['decision_id']}/answer", json={"value": "approve"})
    assert r.status_code == 200, r.text
    assert (await _call(a, "list_show", {}))["items"][0]["state"] == "open"


@pytest.mark.asyncio
@pytest.mark.parametrize("claimed", ["agent-b", "cid_b", "@someone"])
async def test_an_agent_cannot_ask_as_another(env, claimed):
    await _assign(env["app"], "agent-a")
    claimed = env["cid_b"] if claimed == "cid_b" else claimed
    asked = await _call(env["a"], "request_decision",
                        {"question": "q", "type": "free_text", "from_agent": claimed})
    decision = await env["app"].state.decision_store.get(asked["decision_id"])
    assert decision["from_agent"] == env["cid_a"]


@pytest.mark.asyncio
async def test_a_native_agent_asks_under_its_own_id(env):
    cid = await _native(env)
    async with _jwt_client(env["app"], cid) as client:
        asked = await _call(client, "request_decision", {"question": "q", "type": "free_text"})
    decision = await env["app"].state.decision_store.get(asked["decision_id"])
    assert decision["from_agent"] == cid


@pytest.mark.asyncio
async def test_a_person_keeps_the_name_they_give(env):
    asked = await _call(env["owner_client"], "request_decision",
                        {"question": "q", "type": "free_text", "from_agent": "@builder"})
    decision = await env["app"].state.decision_store.get(asked["decision_id"])
    assert decision["from_agent"] == "@builder"


@pytest.mark.asyncio
async def test_the_lock_screen_still_marks_the_agent_that_asked(env):
    """The stored asker is the canonical id; the row is named by configured name."""
    from types import SimpleNamespace

    from tinyagentos.lock_decisions import attach_pending_decisions

    await _assign(env["app"], "agent-a")
    asked = await _call(env["a"], "request_decision", {"question": "q", "type": "free_text"})
    rows = [{"name": "agent-a"}, {"name": "agent-b"}]
    await attach_pending_decisions(
        SimpleNamespace(app=env["app"]), rows, env["owner_user"]["id"])
    assert rows[0].get("decision", {}).get("id") == asked["decision_id"]
    assert "decision" not in rows[1]
