"""Shared environments of the agent list tests (tsk-gs5qe4).

``env``, ``collision_env`` and ``seat_env`` run the app through its real
lifespan. ``owner`` is the first account and therefore an admin; ``as_person``
and ``as_registry_agent`` give the callers the ownership rules are about.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
import yaml
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import bound_csrf_token

from tinyagentos.agent_registry_store import mint_registry_token
from tinyagentos.app import create_app


def _make_config(tmp_path) -> dict:
    return {
        "server": {"host": "0.0.0.0", "port": 6969},
        "backends": [],
        "qmd": {"url": "http://localhost:7832"},
        "agents": [],
        "metrics": {"poll_interval": 30, "retention_days": 30},
    }


async def bound_agent_client(app, name: str, canonical_id: str) -> AsyncClient:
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


async def registry_client(app, canonical_id: str) -> AsyncClient:
    """A client presenting *canonical_id*'s registry JWT (our own seats)."""
    priv, _pub = app.state.agent_registry_keypair
    token = mint_registry_token(canonical_id, priv, framework="none")
    return AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


async def person_client(app, username: str) -> tuple[AsyncClient, dict]:
    """A signed-in person who is no admin, with the account record."""
    auth = app.state.auth
    code = auth.add_user_invite(username, "owner")
    user = auth.complete_invite(username, code, username.title(), "", "a-long-password")
    assert not user["is_admin"]
    token = auth.create_session(user_id=user["id"], long_lived=True)
    csrf = bound_csrf_token(app, token)
    client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        cookies={"taos_session": token, "csrf_token": csrf},
        headers={"X-CSRF-Token": csrf},
    )
    return client, user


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
        client_a = await bound_agent_client(app, "agent-a", cid_a)
        client_b = await bound_agent_client(app, "agent-b", cid_b)

        async with owner_client, client_a, client_b:
            yield {
                "owner_client": owner_client, "a": client_a, "b": client_b,
                "app": app, "store": app.state.agent_list_store,
                "owner_user": owner,
                "agent_a": agent_a, "agent_b": agent_b, "project": project,
                "cid_a": cid_a, "cid_b": cid_b,
            }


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
        # A collider that holds the slug AND handle "helper-2", owned by another person.
        stranger, stranger_user = await person_client(app, "stranger")
        collider = await registry.register(
            framework="none", display_name="helper 2", handle="helper-2", user_id=stranger_user["id"],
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
        client_x = await bound_agent_client(app, "helper-2", cid_x)

        async with owner_client, client_x, stranger:
            yield {
                "app": app, "store": app.state.agent_list_store,
                "owner_client": owner_client, "x": client_x, "stranger": stranger,
                "cid_x": cid_x, "collider": collider, "owner_user": owner,
            }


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
            await registry_client(app, a["canonical_id"]) as ca,
            await registry_client(app, b["canonical_id"]) as cb,
        ):
            yield {
                "app": app, "store": app.state.agent_list_store, "a": ca, "b": cb,
                "cid_a": a["canonical_id"], "cid_b": b["canonical_id"],
            }


@pytest.fixture
def as_person():
    """``client, user = await as_person(app, "name")``: a signed-in person, no admin."""
    return person_client


@pytest.fixture
def as_registry_agent():
    """``client = await as_registry_agent(app, canonical_id)``: a registry token."""
    return registry_client
