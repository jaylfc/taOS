"""The owner's switch per agent: shown to devices at work with others, or not."""
from __future__ import annotations

import sqlite3

import pytest
from httpx import ASGITransport, AsyncClient

from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.agent_registry_transfer import export_registry, import_registry
from tinyagentos.routes import activity_agents

LIST = "/api/activity/agents"


async def _agent(store, name, user_id):
    rec = await store.register(framework="claude-code", display_name=name, user_id=user_id,
                               origin="external-selfjoin", handle="@" + name.lower())
    if rec["status"] != "active":
        await store.set_status(rec["canonical_id"], "active")
    return rec["canonical_id"]


@pytest.mark.asyncio
async def test_only_the_signed_in_owner_switches_it(app, client, monkeypatch):
    store = app.state.agent_registry
    if store._db is None:
        await store.init()
    me = app.state.auth.find_user("admin")["id"]
    ann, theirs = await _agent(store, "Ann", me), await _agent(store, "Dan", "u2")
    said = []

    async def note(request, **what):
        said.append(what)

    monkeypatch.setattr(activity_agents, "_audit_governance", note)

    async def shown():
        return {a["canonical_id"]: a["shown"] for a in (await client.get(LIST)).json()["agents"]}

    assert (await shown())[ann] is False and theirs not in await shown()  # nobody said anything yet
    r = await client.put(f"{LIST}/{ann}", json={"shown": True})
    assert r.status_code == 200 and r.json() == {"canonical_id": ann, "name": "Ann", "shown": True}
    assert (await shown())[ann] is True and (await store.get(ann))["activity_shown"] == 1
    # The admin is no owner of another person's agent.
    assert (await client.put(f"{LIST}/{theirs}", json={"shown": True})).status_code == 404
    assert (await store.get(theirs))["activity_shown"] is None
    assert (await client.put(f"{LIST}/{ann}", json={"shown": "yes"})).status_code == 422
    assert [(w["canonical_id"], w["actor_user_id"], w["before_shown"], w["after_shown"]) for w in said] == [(ann, me, False, True)]

    device = await app.state.device_store.register(user_id=me, platform="ios")
    for bearer in (device["scoped_token"], app.state.auth.get_local_token()):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                               headers={"Authorization": f"Bearer {bearer}"}) as c:
            assert (await c.get(LIST)).status_code in (401, 403)
            assert (await c.put(f"{LIST}/{ann}", json={"shown": False})).status_code in (401, 403)
    assert (await store.get(ann))["activity_shown"] == 1
    await client.put(f"{LIST}/{ann}", json={"shown": False})
    assert (await store.get(ann))["activity_shown"] == 0


@pytest.mark.asyncio
async def test_an_old_database_gets_the_column_and_shows_nobody(tmp_path):
    path = tmp_path / "registry.db"
    store = AgentRegistryStore(path)
    await store.init()
    ann = await _agent(store, "Ann", "u1")
    await store.close()
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE agent_registry DROP COLUMN activity_shown")
    for _ in range(2):  # and a second start changes nothing
        store = AgentRegistryStore(path)
        await store.init()
        assert (await store.get(ann))["activity_shown"] is None
        await store.close()


@pytest.mark.asyncio
async def test_the_switch_does_not_move_to_another_controller(tmp_path):
    here, there = AgentRegistryStore(tmp_path / "a.db"), AgentRegistryStore(tmp_path / "b.db")
    await here.init()
    await there.init()
    ann = await _agent(here, "Ann", "u1")
    await here._db.execute("UPDATE agent_registry SET activity_shown = 1")
    await here._db.commit()
    document = await export_registry(here, "here")
    assert "activity_shown" not in document["agents"][0]
    await import_registry(there, document)
    assert (await there.get(ann))["activity_shown"] is None
    await here.close()
    await there.close()
