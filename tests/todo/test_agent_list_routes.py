"""RED tests for the agent list routes (tsk-gs5qe4).

Rights, in the card's words:
- the agent by its own token changes its own list and reads no other;
- a person: lists of their own agents; in a project only that project's items
  of agents that belong to it; everybody else 404;
- done needs proof, dropped needs a reason (422);
- an event arrives for each change, only at the people who may see it;
- changes carry the version they are based on; an old one gets 409;
- the person's words cannot be changed by the agent (403);
- several items in one request, all or none.

Identity is the agent's OWN sign-in: a bound local token minted for the agent
(``mint_agent_local_token``), which the middleware fences via
``require_agent_access``. The path id is the agent's registry canonical id.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import bound_csrf_token

from tinyagentos.app import create_app
from tinyagentos.todo.agent_list_store import AgentListStore


def _make_config(tmp_path) -> dict:
    return {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }


async def _agent_client(app, name: str) -> AsyncClient:
    """A client presenting *name*'s OWN bound local token (its sign-in).

    Minted without a canonical_id: the name-only binding the middleware
    accepts, which stamps ``request.state.agent_name`` to the bound name. The
    route then resolves the registry id from that sign-in, never from an
    argument.
    """
    token = app.state.auth.mint_agent_local_token(name)
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


@pytest_asyncio.fixture
async def env(tmp_path):
    """A fresh app with the agent list store wired, two owned agents, a project."""
    config = _make_config(tmp_path)
    (tmp_path / "config.yaml").write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()

    app = create_app(data_dir=tmp_path)
    store = AgentListStore(tmp_path / "todo.db")
    await store.init()
    app.state.todo_store = store
    app.state.agent_list_store = store

    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()

    auth = app.state.auth
    auth.setup_user("owner", "Owner", "", "ownerpass")
    owner = auth.find_user("owner")
    owner_token = auth.create_session(user_id=owner["id"], long_lived=True)

    # Two agents owned by 'owner'; the registry mints each canonical id.
    agent_a = await registry.register(
        framework="none", display_name="Agent A", handle="@agent-a",
        user_id=owner["id"],
    )
    agent_b = await registry.register(
        framework="none", display_name="Agent B", handle="@agent-b",
        user_id=owner["id"],
    )

    # A project owned by 'owner'.
    pstore = app.state.project_store
    if pstore._db is None:
        await pstore.init()
    project = await pstore.create_project("Alpha", "alpha", owner["id"])

    app.state._startup_complete = True

    owner_csrf = bound_csrf_token(app, owner_token)
    transport = ASGITransport(app=app)

    owner_client = AsyncClient(
        transport=transport, base_url="http://test",
        cookies={"taos_session": owner_token, "csrf_token": owner_csrf},
        headers={"X-CSRF-Token": owner_csrf},
    )
    client_a = await _agent_client(app, agent_a["handle"])
    client_b = await _agent_client(app, agent_b["handle"])

    async with owner_client, client_a, client_b:
        yield {
            "owner_client": owner_client, "a": client_a, "b": client_b,
            "app": app, "store": store, "owner_user": owner,
            "agent_a": agent_a, "agent_b": agent_b, "project": project,
        }

    await store.close()
    if registry._db is not None:
        await registry.close()


def _add(client, path, **body):
    return client.post(f"/api/agents/{path}/list/items", json=body)


# --------------------------------------------------------------- agent fencing

@pytest.mark.asyncio
async def test_agent_a_can_write_its_own_list(env):
    cid = env["agent_a"]["canonical_id"]
    resp = await env["a"].post(
        f"/api/agents/{cid}/list/items",
        json={"text": "task", "asked": "do the task"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["text"] == "task"


@pytest.mark.asyncio
async def test_agent_b_cannot_read_agent_as_list(env):
    cid = env["agent_a"]["canonical_id"]
    resp = await env["b"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_agent_b_cannot_change_agent_as_item(env):
    cid = env["agent_a"]["canonical_id"]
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
    cid = env["agent_a"]["canonical_id"]
    await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    resp = await env["owner_client"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 200, resp.text
    assert len(resp.json()["items"]) == 1


# --------------------------------------------------------------- proof / reason

@pytest.mark.asyncio
async def test_done_without_proof_is_422(env):
    cid = env["agent_a"]["canonical_id"]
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
    cid = env["agent_a"]["canonical_id"]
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
    cid = env["agent_a"]["canonical_id"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    resp = await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}",
        json={"state": "done", "proof": "tested"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["state"] == "done"


# ---------------------------------------------------------------------- 409

@pytest.mark.asyncio
async def test_stale_version_is_409(env):
    cid = env["agent_a"]["canonical_id"]
    created = await env["a"].post(
        f"/api/agents/{cid}/list/items", json={"text": "task", "asked": "a"}
    )
    item_id = created.json()["id"]
    await env["a"].patch(
        f"/api/agents/{cid}/list/items/{item_id}", json={"state": "working"}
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
    cid = env["agent_a"]["canonical_id"]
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
    cid = env["agent_a"]["canonical_id"]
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


# ---------------------------------------------------------- project no-hint view

@pytest.mark.asyncio
async def test_project_view_shows_only_that_projects_items(env):
    cid = env["agent_a"]["canonical_id"]
    pid = env["project"]["id"]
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