"""Shared by the account cleanup tests: a client with sign-in and a second person."""
from __future__ import annotations

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from taos_test_csrf import csrf_event_hooks


def user_id_of(app, username: str) -> str:
    for record in app.state.auth.list_users():
        if record["username"] == username:
            return record["id"]
    raise AssertionError(f"no such user: {username}")


async def make_user(client, admin_cookies, username):
    add = await client.post("/auth/users", json={"username": username}, cookies=admin_cookies)
    assert add.status_code == 200, add.text
    invite = add.json()["invite_code"]
    done = await client.post(
        "/auth/complete",
        json={
            "username": username,
            "invite_code": invite,
            "full_name": username.title(),
            "email": "",
            "password": f"{username}pass",
            "auto_login": False,
        },
    )
    assert done.status_code == 200, done.text
    return await client.post(
        "/auth/login",
        json={"username": username, "password": f"{username}pass", "auto_login": False},
    )


@pytest_asyncio.fixture(name="auth_client")
async def signed_client(app):
    """A client with the stores a route needs initialised and CSRF hooking on."""
    store = app.state.metrics
    if store._db is not None:
        await store.close()
    await store.init()
    notif_store = app.state.notifications
    if notif_store._db is not None:
        await notif_store.close()
    await notif_store.init()
    await app.state.qmd_client.init()
    secrets_store = app.state.secrets
    if secrets_store._db is not None:
        await secrets_store.close()
    await secrets_store.init()
    scheduler = app.state.scheduler
    if scheduler._db is not None:
        await scheduler.close()
    await scheduler.init()
    channel_store = app.state.channels
    if channel_store._db is not None:
        await channel_store.close()
    await channel_store.init()
    relationship_mgr = app.state.relationships
    if relationship_mgr._db is not None:
        await relationship_mgr.close()
    await relationship_mgr.init()
    agent_registry = app.state.agent_registry
    if agent_registry._db is not None:
        await agent_registry.close()
    await agent_registry.init()
    agent_grants = app.state.agent_grants
    if agent_grants._db is not None:
        await agent_grants.close()
    await agent_grants.init()
    await app.state.coding_live_store.init()
    device_store = app.state.device_store
    if device_store._db is not None:
        await device_store.close()
    await device_store.init()
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        event_hooks=csrf_event_hooks(),
    ) as c:
        yield c
    await app.state.coding_live_store.close()
    await relationship_mgr.close()
    await channel_store.close()
    await scheduler.close()
    await secrets_store.close()
    await notif_store.close()
    await store.close()
    await app.state.qmd_client.close()
    await app.state.http_client.aclose()
    await agent_grants.close()
    await agent_registry.close()
    await device_store.close()
