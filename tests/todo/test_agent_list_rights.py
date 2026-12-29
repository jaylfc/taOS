"""Who sees and changes which agent list (tsk-gs5qe4), first review round.

Every refusal stands beside the same call by the caller it is meant for, with
the same data, so a refusal for another reason cannot pass as the rule.
"""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from fastapi import HTTPException

from tinyagentos import agent_token_auth
from tinyagentos.auth_context import resolve_agent_owner
from tinyagentos.native_agent_identity import NATIVE_AGENT_ORIGIN


async def _register(app, name: str, user_id: str, **kw) -> str:
    record = await app.state.agent_registry.register(
        framework="none", display_name=name, user_id=user_id, **kw
    )
    return record["canonical_id"]


def _texts(resp) -> list[str]:
    assert resp.status_code == 200, resp.text
    return [i["text"] for i in resp.json()["items"]]


# ---------------------------------------------- an agent never becomes a person

@pytest.mark.asyncio
async def test_a_refused_agent_token_does_not_count_as_its_owner(
    env, as_person, as_registry_agent, monkeypatch
):
    app, store = env["app"], env["store"]
    person, user = await as_person(app, "member")
    native = await _register(app, "Native", user["id"], origin=NATIVE_AGENT_ORIGIN)
    other = await _register(app, "Other", user["id"])
    await store.add_item(agent_id=native, text="of native", added_by=native)
    await store.add_item(agent_id=other, text="of other", added_by=other)
    async with person, await as_registry_agent(app, native) as agent:
        assert _texts(await agent.get(f"/api/agents/{native}/list")) == ["of native"]
        assert _texts(await person.get(f"/api/agents/{other}/list")) == ["of other"]

        async def _refuse(_request):
            raise HTTPException(status_code=401, detail="token superseded")

        monkeypatch.setattr(agent_token_auth, "check_agent_identity", _refuse)
        for cid in (other, native):
            resp = await agent.get(f"/api/agents/{cid}/list")
            assert resp.status_code == 404, resp.text
        # The person's session does not depend on the agent's token.
        assert _texts(await person.get(f"/api/agents/{other}/list")) == ["of other"]


# ----------------------------------------------- the path names a canonical id

@pytest.mark.asyncio
async def test_a_canonical_id_in_the_path_wins_over_a_configured_name(
    env, as_registry_agent
):
    """Agent A's configured name is spelled like agent Y's canonical id."""
    app, store = env["app"], env["store"]
    y = await _register(app, "Agent Y", "another-person")
    app.state.config.agents[0]["name"] = y
    await store.add_item(agent_id=y, text="of y", added_by=y)
    await store.add_item(agent_id=env["cid_a"], text="of a", added_by="u1")
    async with await as_registry_agent(app, y) as agent_y:
        assert _texts(await agent_y.get(f"/api/agents/{y}/list")) == ["of y"]
    assert _texts(await env["owner_client"].get(f"/api/agents/{y}/list")) == ["of y"]
    # Every other spelling still goes through the configured name first.
    assert _texts(await env["owner_client"].get("/api/agents/agent-b/list")) == []

    # The routes keyed by the configured name keep their order: there the name
    # is agent A's, so its person is agent A's person.
    request = SimpleNamespace(app=app)
    assert await resolve_agent_owner(request, y) == env["owner_user"]["id"]
    assert await resolve_agent_owner(request, y, exact=True) == "another-person"


# ------------------------------------------------------------- the project view

@pytest.mark.asyncio
async def test_project_view_shows_a_person_only_their_own_agents(env, as_person):
    app, store = env["app"], env["store"]
    pstore = app.state.project_store
    person, user = await as_person(app, "member")
    mine = await _register(app, "Mine", user["id"])
    project = await pstore.create_project("Beta", "beta", user["id"], user_id=user["id"])
    pid = project["id"]
    for cid, text in ((mine, "of mine"), (env["cid_a"], "of the owner's agent")):
        await pstore.add_member(pid, cid, "native")
        await store.add_item(agent_id=cid, text=text, added_by=cid, project_id=pid)
    async with person:
        assert _texts(await person.get(f"/api/projects/{pid}/agent-lists")) == ["of mine"]
    admin = await env["owner_client"].get(f"/api/projects/{pid}/agent-lists")
    assert sorted(_texts(admin)) == ["of mine", "of the owner's agent"]


@pytest.mark.asyncio
async def test_project_view_answers_agents_as_documented(env, seat_client):
    """An agent's local token gets 404, a registry token 401; a person 200."""
    pid = env["project"]["id"]
    await env["app"].state.project_store.add_member(pid, env["cid_a"], "native")
    await env["store"].add_item(
        agent_id=env["cid_a"], text="of agent a", added_by="u1", project_id=pid
    )
    url = f"/api/projects/{pid}/agent-lists"
    assert _texts(await env["owner_client"].get(url)) == ["of agent a"]
    local = await env["a"].get(url)
    registry = await seat_client.get(url)
    assert (local.status_code, registry.status_code) == (404, 401)
    assert "of agent a" not in local.text + registry.text


@pytest_asyncio.fixture
async def seat_client(env, as_registry_agent):
    async with await as_registry_agent(env["app"], env["cid_a"]) as client:
        # The token itself works: the agent reads its own list with it.
        assert (await client.get(f"/api/agents/{env['cid_a']}/list")).status_code == 200
        yield client


# ------------------------------------------------------- the line to the memory

@pytest.mark.asyncio
@pytest.mark.parametrize("status, warned", [(200, False), (503, True)])
async def test_a_refused_memory_line_is_logged(env, monkeypatch, caplog, status, warned):
    from tinyagentos.routes import agent_list_support as support

    async def _answer(request):
        return httpx.Response(status, request=request)

    tasks: set = set()
    async with httpx.AsyncClient(transport=httpx.MockTransport(_answer)) as http:
        state = SimpleNamespace(http_client=http, _background_tasks=tasks, config=None)
        monkeypatch.setattr("tinyagentos.turn_ingest.taosmd_base_url", lambda _s: "http://memory")
        support._post_taosmd_later(
            SimpleNamespace(app=SimpleNamespace(state=state)), "agent-a",
            {"id": "ali-1", "version": 1, "text": "x"}, "added",
        )
        for task in list(tasks):
            await task
    assert ("taosmd line failed for ali-1" in caplog.text) is warned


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
