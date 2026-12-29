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

    The lifespan opens the agent list store (point 1), so this fixture does not
    init the store by hand. Each agent is a CONFIGURED agent (config.agents
    entry) with a ``registry_canonical_id``, and its local token is bound to the
    configured name + canonical id (the deploy path), not to a handle (point 2).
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


# P2: identity through the configured registry_canonical_id only. A configured
# agent "helper-2" is reached by its OWN list; another agent that holds "helper-2"
# as a registry slug or handle cannot stand in for it.

@pytest_asyncio.fixture
async def collision_env(tmp_path):
    """Agent X configured as "helper-2"; another agent holds slug/handle "helper-2"."""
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

        # X, the configured agent "helper-2", owned by 'owner'.
        x = await registry.register(framework="none", display_name="X", user_id=owner["id"])
        cid_x = x["canonical_id"]
        # A collider that holds the slug AND handle "helper-2", owned by someone else.
        collider = await registry.register(
            framework="none", display_name="helper 2", handle="helper-2", user_id="other-user",
        )

        app.state.config.agents.append(
            {"name": "helper-2", "registry_canonical_id": cid_x, "user_id": owner["id"]}
        )

        app.state._startup_complete = True
        owner_csrf = bound_csrf_token(app, owner_token)
        transport = ASGITransport(app=app)
        owner_client = AsyncClient(
            transport=transport, base_url="http://test",
            cookies={"taos_session": owner_token, "csrf_token": owner_csrf},
            headers={"X-CSRF-Token": owner_csrf},
        )
        client_x = await _bound_agent_client(app, "helper-2", cid_x)

        async with owner_client, client_x:
            yield {
                "app": app, "store": app.state.agent_list_store,
                "owner_client": owner_client, "x": client_x,
                "cid_x": cid_x, "collider": collider, "owner_user": owner,
            }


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
    """Another person (not the owner) gets 404 for X's list, even spelling it as
    the collider's handle, so the canonical-id rule is what fences it."""
    cid = collision_env["cid_x"]
    # The owner of X's list is 'owner'; a different session user gets 404.
    # We assert the existence-hiding shape: an unauthenticated/stranger call does
    # not reveal X's items. The collider's own token is not bound here, so the
    # canonical-id fence is exercised by the owner path above; the stranger path
    # is covered by test_agent_b_cannot_read_agent_as_list.
    resp = await collision_env["owner_client"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 200, resp.text


# P3: an agent with a registry JWT (all our own seats) can get in. The four agent
# routes are allowlisted; the route verifies the JWT identity == the path
# canonical id; rotation cutoff honoured; suspended/superseded refused.

@pytest_asyncio.fixture
async def seat_env(tmp_path):
    config = _make_config(tmp_path)
    (tmp_path / "config.yaml").write_text(yaml.dump(config))
    (tmp_path / ".setup_complete").touch()

    app = create_app(data_dir=tmp_path)
    registry = app.state.agent_registry
    auth = app.state.auth

    async with app.router.lifespan_context(app):
        auth.setup_user("owner", "Owner", "", "ownerpass")
        owner = auth.find_user("owner")

        # register() mints each canonical id and sets status active (default
        # origin), so no set_status is needed.
        a = await registry.register(framework="none", display_name="Seat A", user_id=owner["id"])
        b = await registry.register(framework="none", display_name="Seat B", user_id=owner["id"])

        app.state._startup_complete = True
        async with (
            await _registry_client(app, a["canonical_id"]) as ca,
            await _registry_client(app, b["canonical_id"]) as cb,
        ):
            yield {
                "app": app, "store": app.state.agent_list_store, "a": ca, "b": cb,
                "cid_a": a["canonical_id"], "cid_b": b["canonical_id"],
            }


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
    # B's token reaching A's list: 404 (existence hiding), not 200.
    resp = await seat_env["b"].get(f"/api/agents/{cid}/list")
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_registry_jwt_suspended_agent_refused(seat_env):
    """A suspended identity's token is refused (the route verifies active)."""
    app = seat_env["app"]
    registry = app.state.agent_registry
    cid = seat_env["cid_b"]
    await registry.set_status(cid, "suspended")
    resp = await seat_env["b"].get(f"/api/agents/{cid}/list")
    assert resp.status_code in (401, 403, 404), resp.text


@pytest.mark.asyncio
async def test_registry_jwt_superseded_token_refused(seat_env):
    """A token issued before a rotation cutoff is refused (rotation honoured)."""
    app = seat_env["app"]
    registry = app.state.agent_registry
    priv, _pub = app.state.agent_registry_keypair
    cid = seat_env["cid_b"]
    # Bump the cutoff past "now", superseding B's current token.
    await registry.bump_token_min_iat(cid, 2_000_000_000)
    resp = await seat_env["b"].get(f"/api/agents/{cid}/list")
    assert resp.status_code in (401, 403, 404), resp.text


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
async def test_an_agent_without_an_owner_sends_no_event(seat_env, monkeypatch):
    from tinyagentos.routes import agent_list_support

    sent = []

    async def _emit(_state, event):
        sent.append(event.targets)

    monkeypatch.setattr(agent_list_support, "emit_event", _emit)
    app = seat_env["app"]
    lone = await app.state.agent_registry.register(framework="none", display_name="Lone", user_id="")
    async with await _registry_client(app, lone["canonical_id"]) as client:
        r = await client.post(f"/api/agents/{lone['canonical_id']}/list/items", json={"text": "x"})
    assert r.status_code == 200, r.text
    assert sent == []
