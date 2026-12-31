"""People, agents and clients for the shared folder member tests."""
from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.agent_registry_store import mint_registry_token

BASE = "/api/shared-folders"


def add_person(app, name: str) -> str:
    auth = app.state.auth
    code = auth.add_user_invite(name, invited_by_username="admin")
    auth.complete_invite(username=name, invite_code=code, full_name=name,
                         email=f"{name}@t.local", password=f"{name}-pass-123")
    return auth.find_user(name)["id"]


def session(app, uid: str) -> AsyncClient:
    token = app.state.auth.create_session(user_id=uid, long_lived=True)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       cookies={"taos_session": token}, event_hooks=csrf_event_hooks())


def bearer(app, token: str) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       headers={"Authorization": f"Bearer {token}"})


def jwt_client(app, canonical_id: str, user_id: str) -> AsyncClient:
    private_pem, _public = app.state.agent_registry_keypair
    return bearer(app, mint_registry_token(canonical_id, private_pem, user_id=user_id))


async def add_agent(app, name: str, owner: str, handle: str | None = None) -> str:
    """An agent as deploy leaves it: a registry identity and a config entry."""
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    record = await registry.register(
        framework="openclaw", display_name=name,
        handle=name if handle is None else handle, user_id=owner)
    app.state.config.agents.append(
        {"name": name, "registry_canonical_id": record["canonical_id"],
         "framework": "openclaw", "framework_update_status": "idle"})
    return record["canonical_id"]


async def register_configured_agent(app, name: str = "test-agent") -> str:
    """Give an agent already in the config the registry identity deploy mints."""
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    owner = app.state.auth.find_user("admin")["id"]
    record = await registry.register(
        framework="openclaw", display_name=name, handle=name, user_id=owner)
    (entry,) = [a for a in app.state.config.agents if a["name"] == name]
    entry["registry_canonical_id"] = record["canonical_id"]
    return record["canonical_id"]


async def upload(client, ref, name: str, data: bytes = b"hello", **params):
    return await client.post(f"{BASE}/{ref}/upload", params=params,
                             files={"file": (name, data)})


async def add_member(client, folder_id: int, member_type: str, member_id: str,
                     permission: str = "view", **extra):
    return await client.post(f"{BASE}/{folder_id}/access", json={
        "member_type": member_type, "member_id": member_id,
        "permission": permission, **extra})


async def names(client, **params) -> list[str]:
    response = await client.get(BASE, params=params)
    assert response.status_code == 200, response.text
    return [row["name"] for row in response.json()]
