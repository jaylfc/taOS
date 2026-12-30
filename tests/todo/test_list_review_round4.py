"""Answered questions, partial reorders, the lock screen and the answer push
(tsk-2g3oow review round 4). Every call goes through a real route."""
from __future__ import annotations

import pytest

from tinyagentos.controller_service_identity import controller_token_path

SKILLS = ("list_show", "list_add", "list_change", "list_order", "request_decision")


async def _call(env, skill: str, args: dict) -> dict:
    await env["app"].state.skills.assign_skill("agent-a", skill)
    r = await env["a"].post(f"/api/skill-exec/{skill}/call", json={"args": args})
    assert r.status_code == 200, f"{r.status_code} {r.text}"
    return r.json()


async def _ask(env) -> str:
    asked = await _call(env, "request_decision", {"question": "q", "type": "free_text"})
    return asked["decision_id"]


async def _answer(env, decision_id: str) -> None:
    r = await env["owner_client"].post(
        f"/api/decisions/{decision_id}/answer", json={"value": "yes"})
    assert r.status_code == 200, r.text


async def _add(env, text: str, **extra) -> dict:
    return (await _call(env, "list_add", {"text": text, **extra}))["item"]


# -- an item linked to a question that is already answered ----------------------


@pytest.mark.asyncio
async def test_asking_on_an_answered_question_comes_back_open(env):
    item = await _add(env, "t")
    question = await _ask(env)
    await _answer(env, question)
    changed = await _call(env, "list_change", {
        "item_id": item["id"], "base_version": item["version"],
        "state": "asks", "question_id": question})
    assert changed["item"]["state"] == "open", changed
    assert (await env["store"].get_item(item["id"]))["state"] == "open"


@pytest.mark.asyncio
@pytest.mark.parametrize("asker, state", [("agent-a", "open"), ("agent-b", "asks")])
async def test_the_route_does_the_same_for_the_agents_own_question_only(env, asker, state):
    """``taosctl lists change`` uses the route. Somebody else's question must
    not show there whether it still waits."""
    item = await _add(env, "t")
    dstore = env["app"].state.decision_store
    question = (await dstore.create(
        from_agent=asker, question="q", type="approve_deny",
        user_id=env["owner_user"]["id"]))["id"]
    await _answer(env, question)
    resp = await env["a"].patch(
        f"/api/agents/{env['cid_a']}/list/items/{item['id']}",
        json={"base_version": item["version"], "state": "asks", "question_id": question})
    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == state
    assert (await env["store"].get_item(item["id"]))["state"] == state


async def _link_by_route(env, who, question):
    """An item on *who*'s own list that asks *question*, whoever asked it."""
    client, cid = env[who], env[f"cid_{who}"]
    made = await client.post(f"/api/agents/{cid}/list/items", json={"text": "t"})
    assert made.status_code == 200, made.text
    item = made.json()
    resp = await client.patch(f"/api/agents/{cid}/list/items/{item['id']}", json={
        "base_version": item["version"], "state": "asks", "question_id": question})
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_a_change_never_touches_the_list_of_another_agent(env):
    question = await _ask(env)
    await _answer(env, question)
    theirs = await _link_by_route(env, "b", question)
    mine = await _link_by_route(env, "a", question)
    assert mine["state"] == "open"
    assert await env["store"].get_item(theirs["id"]) == theirs


@pytest.mark.asyncio
async def test_the_tool_does_not_tell_whether_somebody_elses_question_waits(env):
    question = (await env["app"].state.decision_store.create(
        from_agent="agent-b", question="q", type="approve_deny",
        user_id=env["owner_user"]["id"]))["id"]
    item = await _link_by_route(env, "a", question)
    await _answer(env, question)
    now = await env["store"].change_item(item["id"], by="t", base_version=(
        await env["store"].get_item(item["id"]))["version"], state="asks")
    changed = await _call(env, "list_change", {
        "item_id": item["id"], "base_version": now["version"], "text": "u"})
    assert changed["item"]["state"] == "asks", changed


@pytest.mark.asyncio
async def test_an_earlier_link_counts_too(env):
    question = await _ask(env)
    item = await _add(env, "t", question_id=question)
    await _answer(env, question)
    changed = await _call(env, "list_change", {
        "item_id": item["id"], "base_version": item["version"], "state": "asks"})
    assert changed["item"]["state"] == "open", changed


@pytest.mark.asyncio
async def test_an_answer_that_lands_during_the_change_is_not_lost(env, monkeypatch):
    item = await _add(env, "t")
    question = await _ask(env)
    store = env["store"]
    write = store.change_item

    async def answered_just_before_the_write(*args, **kwargs):
        await _answer(env, question)  # the question was still pending when read
        return await write(*args, **kwargs)

    monkeypatch.setattr(store, "change_item", answered_just_before_the_write)
    changed = await _call(env, "list_change", {
        "item_id": item["id"], "base_version": item["version"],
        "state": "asks", "question_id": question})
    assert changed["item"]["state"] == "open", changed
    assert (await store.get_item(item["id"]))["state"] == "open"


@pytest.mark.asyncio
async def test_a_waiting_question_still_keeps_the_item_asking(env):
    item = await _add(env, "t")
    question = await _ask(env)
    changed = await _call(env, "list_change", {
        "item_id": item["id"], "base_version": item["version"],
        "state": "asks", "question_id": question})
    assert changed["item"]["state"] == "asks", changed


# -- a partial order ------------------------------------------------------------


async def _order(env) -> list[tuple[str, int]]:
    items = (await _call(env, "list_show", {}))["items"]
    return [(i["text"], i["position"]) for i in items]


@pytest.mark.asyncio
async def test_a_partial_order_leaves_no_two_items_in_one_place(env):
    ids = [(await _add(env, text))["id"] for text in "ABCD"]
    result = await _call(env, "list_order", {"items": [ids[2]]})
    assert result.get("ok") is True, result
    assert await _order(env) == [("C", 0), ("A", 1), ("B", 2), ("D", 3)]
    # D did not move, so its version did not either.
    assert (await env["store"].get_item(ids[3]))["version"] == 1


@pytest.mark.asyncio
async def test_an_id_sent_twice_is_refused_and_nothing_moves(env):
    ids = [(await _add(env, text))["id"] for text in "AB"]
    result = await _call(env, "list_order", {"items": [ids[1], ids[1]]})
    assert result == {"error": f"item listed twice: {ids[1]}"}
    assert await _order(env) == [("A", 0), ("B", 1)]


# -- the lock screen ------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_name_that_is_another_agents_id_does_not_show_its_question(env, monkeypatch):
    # The lock page is served to the device's own screen only.
    monkeypatch.setattr("tinyagentos.routes.auth._request_is_console", lambda _r: True)
    registry = env["app"].state.agent_registry
    x = (await registry.register(
        framework="none", display_name="X", user_id=env["owner_user"]["id"],
    ))["canonical_id"]
    env["app"].state.config.agents.append(
        {"name": env["cid_b"], "registry_canonical_id": x})
    theirs = await env["app"].state.decision_store.create(
        from_agent=env["cid_b"], question="b asks", type="free_text",
        user_id=env["owner_user"]["id"])

    async def shown() -> dict:
        r = await env["owner_client"].get("/auth/lock-widgets")
        assert r.status_code == 200, r.text
        return {a["name"]: (a.get("decision") or {}).get("id") for a in r.json()["agents"]}

    rows = await shown()
    assert rows["agent-b"] == theirs["id"]
    assert rows[env["cid_b"]] is None, rows
    # X's own canonical id still finds X's question.
    mine = await env["app"].state.decision_store.create(
        from_agent=x, question="x asks", type="free_text",
        user_id=env["owner_user"]["id"])
    assert (await shown())[env["cid_b"]] == mine["id"]


# -- the answer push ------------------------------------------------------------


class _Bus:
    bodies: list[str] = []

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, json=None, headers=None, **k):
        if url.endswith("/a2a/send"):
            _Bus.bodies.append(json["body"])


@pytest.mark.asyncio
async def test_an_agent_without_a_handle_is_still_told_the_answer(env, monkeypatch):
    registry = env["app"].state.agent_registry
    assert not (await registry.get(env["cid_a"]))["handle"]
    controller = await registry.register(
        framework="taos", display_name="controller", allow_reserved=True,
        origin="internal", handle="@taos-controller", allow_service_handle=True)
    from tinyagentos.agent_registry_store import mint_registry_token

    path = controller_token_path(env["app"].state.data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(mint_registry_token(
        controller["canonical_id"], env["app"].state.agent_registry_keypair[0],
        framework="taos"), encoding="utf-8")

    # A name the agent claims must never steer the push.
    asked = await _call(env, "request_decision", {
        "question": "q", "type": "free_text", "from_agent": "@somebody-else"})
    _Bus.bodies = []
    monkeypatch.setattr("tinyagentos.routes.decisions.httpx.AsyncClient", _Bus)
    await _answer(env, asked["decision_id"])
    assert [b.split(" ")[0] for b in _Bus.bodies] == [f"@{env['cid_a']}"]
