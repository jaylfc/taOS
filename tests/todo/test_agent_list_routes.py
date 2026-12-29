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
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import bound_csrf_token

from tinyagentos.app import create_app
from tinyagentos.agent_registry_store import mint_registry_token


def _make_config(tmp_path) -> dict:
    return {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }


async def _bound_agent_client(app, name: str, canonical_id: str) -> AsyncClient:
    """A client presenting *name*'s OWN bound local token (its sign-in).

    Minted WITH the canonical id, bound to the CONFIGURED name: the path the
    middleware takes for a configured agent (``find_agent`` + the canonical-id
    binding), exactly as deploy binds a seat.
    """
    token = app.state.auth.mint_agent_local_token(name, canonical_id=canonical_id)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


async def _registry_client(app, canonical_id: str) -> AsyncClient:
    """A client presenting *canonical_id*'s registry JWT (our own seats)."""
    priv, _pub = app.state.agent_registry_keypair
    token = mint_registry_token(canonical_id, priv, framework="none")
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


@pytest_asyncio.fixture
async def env(tmp_path):
    """A fresh app run through its REAL lifespan, with two owned agents and a
    project.

    The lifespan opens the agent list store (point 1 of the fix round), so this
    fixture does not init the store by hand. Each agent is a CONFIGURED agent
    (config.agents entry) with a ``registry_canonical_id``, and its local token
    is bound to the configured name + canonical id (the deploy path), not to a
    handle (point 2).
    """
    config = _make_config(tmp_path)
    (tmp_path / "config.yaml").write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()

    app = create_app(data_dir=tmp_path)

    registry = app.state.agent_registry
    auth = app.state.auth

    async with app.router.lifespan_context(app):
        auth.setup_user("owner", "Owner", "", "ownerpass")
        owner = auth.find_user("owner")
        owner_token = auth.create_session(user_id=owner["id"], long_lived=True)

        # Two agents owned by 'owner'; the registry mints each canonical id.
        agent_a = await registry.register(
            framework="none", display_name="Agent A", user_id=owner["id"],
        )
        agent_b = await registry.register(
            framework="none", display_name="Agent B", user_id=owner["id"],
        )
        cid_a = agent_a["canonical_id"]
        cid_b = agent_b["canonical_id"]

        # Configure both agents (the deploy path): a config entry per agent with
        # its registry_canonical_id, so identity resolves through the canonical
        # id only.
        app.state.config.agents.append(
            {"name": "agent-a", "registry_canonical_id": cid_a, "user_id": owner["id"]}
        )
        app.state.config.agents.append(
            {"name": "agent-b", "registry_canonical_id": cid_b, "user_id": owner["id"]}
        )

        # A project owned by 'owner'.
        pstore = app.state.project_store
        project = await pstore.create_project("Alpha", "alpha", owner["id"], user_id=owner["id"])

        app.state._startup_complete = True

        owner_csrf = bound_csrf_token(app, owner_token)
        transport = ASGITransport(app=app)

        owner_client = AsyncClient(
            transport=transport, base_url="http://test",
            cookies={"taos_session": owner_token, "csrf_token": owner_csrf},
            headers={"X-CSRF-Token": owner_csrf},
        )
        client_a = await _bound_agent_client(app, "agent-a", cid_a)
        client_b = await _bound_agent_client(app, "agent-b", cid_b)

        async with owner_client, client_a, client_b:
            yield {
                "owner_client": owner_client, "a": client_a, "b": client_b,
                "app": app, "store": app.state.agent_list_store,
                "owner_user": owner,
                "agent_a": agent_a, "agent_b": agent_b, "project": project,
                "cid_a": cid_a, "cid_b": cid_b,
            }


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
    resp = await env["b"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_agent_b_cannot_change_agent_as_item(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    resp = await env["b"].patch(
        f"/api/agents/{cid}/list/items/{item_id}",
        json={"state": "done", "proof": "ok"},
    )
    assert resp.status_code == 404, resp.text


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
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}", json={"state": "done"}
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_dropped_without_reason_is_422(env):
    cid = env["cid_a"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}", json={"state": "dropped"}
    )
    assert resp.status_code == 422, resp.text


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
        f"/api/agents/{cid}/list/items/{item_id}", json={"asked": "new words"}
    )
    assert resp.status_code == 403, resp.text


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
