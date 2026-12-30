"""A paired phone shows the agents and messages of its own person only.

Agents are owned through the registry, as a real deploy records it: their
config entries carry no ``user_id``.
"""
from __future__ import annotations

import json

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from PIL import Image

from tinyagentos import agent_avatars
from tinyagentos.routes import device_state

STATE = "/api/device/v1/state"


def _member(app, name: str) -> str:
    auth = app.state.auth
    code = auth.add_user_invite(name, invited_by_username="admin")
    auth.complete_invite(username=name, invite_code=code, full_name=name,
                         email=f"{name}@t.local", password=f"{name}-pass-123")
    return auth.find_user(name)["id"]


async def _phone(app, uid: str) -> AsyncClient:
    device = await app.state.device_store.register(user_id=uid, platform="ios")
    await app.state.device_store.set_scopes(device["device_id"], ["agents:read"])
    return _bearer(app, device["scoped_token"])


def _bearer(app, token: str) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       headers={"Authorization": f"Bearer {token}"})


async def _agent(app, name: str, owner: str | None) -> str | None:
    entry = {"name": name, "framework": "openclaw"}
    if owner is not None:
        row = await app.state.agent_registry.register(
            framework="openclaw", display_name=name, handle=name, user_id=owner)
        entry["registry_canonical_id"] = row["canonical_id"]
    app.state.config.agents.append(entry)
    await app.state.agent_messages.send(name, "user", f"secret of {name}")
    return entry.get("registry_canonical_id")


@pytest_asyncio.fixture
async def home(client, tmp_path, monkeypatch):
    app = client._transport.app
    app.state.config.agents = []
    device_state._owner_buffers.clear()
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    ids = {n: _member(app, n) for n in ("alice", "bob")}
    ids["admin"] = app.state.auth.find_user("admin")["id"]
    for owner, uid in ids.items():
        await _agent(app, f"{owner}s-agent", uid)
    await _agent(app, "imported-agent", None)
    monkeypatch.setattr(agent_avatars, "LOCK_AVATAR_DIR", str(tmp_path))
    for entry in app.state.config.agents:
        slug = agent_avatars._avatar_slug(entry["name"])
        Image.new("RGB", (64, 64), (200, 10, 10)).save(tmp_path / f"{slug}.jpg")
    phones = {n: await _phone(app, uid) for n, uid in ids.items()}
    yield {"app": app, "ids": ids, "phones": phones}
    for one in phones.values():
        await one.aclose()


async def _seen(phone) -> dict[str, str]:
    r = await phone.get(STATE)
    assert r.status_code == 200, r.text
    return {a["name"]: a["last_recap"] for a in r.json()["agents"]}


SEES = [
    ("alice", {"alices-agent"}),
    ("bob", {"bobs-agent"}),
    # An administrator's phone also shows what nobody owns, not other people's.
    ("admin", {"admins-agent", "imported-agent"}),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("who, names", SEES)
async def test_state_shows_only_the_persons_own_agents(home, who, names):
    assert await _seen(home["phones"][who]) == {n: f"secret of {n}" for n in names}


class _Request:
    """What the event stream reads of a request (a real one never ends here)."""

    def __init__(self, app, phone):
        self.app = app
        self.headers = dict(phone.headers)

    async def is_disconnected(self):
        return True


@pytest.mark.asyncio
@pytest.mark.parametrize("who, names", SEES)
async def test_events_show_only_the_persons_own_agents(home, who, names):
    request = _Request(home["app"], home["phones"][who])
    frames = [f.decode() async for f in
              device_state._events_stream(request, {"user_id": home["ids"][who]})]
    sent = [json.loads(f.split("data: ", 1)[1]) for f in frames]
    assert {a["name"] for a in sent} == names
    assert {a["last_recap"] for a in sent} == {f"secret of {n}" for n in names}


@pytest.mark.asyncio
@pytest.mark.parametrize("who, names", SEES)
async def test_avatars_of_the_persons_own_agents_only(home, who, names):
    for entry in home["app"].state.config.agents:
        name = entry["name"]
        r = await home["phones"][who].get(f"/api/device/v1/agents/{name}/avatar?size=45")
        assert r.status_code == (200 if name in names else 404), name


@pytest.mark.asyncio
async def test_a_suspended_agent_leaves_its_owners_phone_and_no_other_gains_it(home):
    app = home["app"]
    entry = next(a for a in app.state.config.agents if a["name"] == "bobs-agent")
    await app.state.agent_registry.set_status(entry["registry_canonical_id"], "suspended")
    assert await _seen(home["phones"]["bob"]) == {}
    assert "bobs-agent" not in await _seen(home["phones"]["alice"])
    assert "bobs-agent" not in await _seen(home["phones"]["admin"])


@pytest.mark.asyncio
async def test_agent_tokens_and_strangers_do_not_reach_the_device_routes(home):
    app = home["app"]
    async with _bearer(app, app.state.auth.mint_agent_local_token("alices-agent")) as agent:
        assert (await agent.get(STATE)).status_code == 401
    async with _bearer(app, "taosdev_nothing") as nobody:
        assert (await nobody.get(STATE)).status_code == 401


@pytest.mark.asyncio
async def test_a_home_with_one_person_sees_every_agent(client):
    app = client._transport.app
    app.state.config.agents = []
    if app.state.agent_registry._db is None:
        await app.state.agent_registry.init()
    uid = app.state.auth.find_user("admin")["id"]
    await _agent(app, "deployed", uid)
    await _agent(app, "imported", None)
    # Rows from before owners were real accounts.
    await _agent(app, "older", "")
    await _agent(app, "oldest", "user")
    paused = await _agent(app, "paused", uid)
    await app.state.agent_registry.set_status(paused, "suspended")
    async with await _phone(app, uid) as phone:
        assert set(await _seen(phone)) == {"deployed", "imported", "older", "oldest", "paused"}
