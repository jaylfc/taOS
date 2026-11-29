"""Memory shelf grants must not outlive the agent they were issued for."""
from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_archiving_an_agent_revokes_its_shelf_and_person_read_grants(client, monkeypatch):
    app = client._transport.app

    async def ok(*a, **k):
        return {"success": True, "output": ""}

    async def yes(*a, **k):
        return True

    monkeypatch.setattr("tinyagentos.containers.stop_container", ok)
    monkeypatch.setattr("tinyagentos.containers.snapshot_create", ok)
    monkeypatch.setattr("tinyagentos.containers.container_exists", yes)

    registry = app.state.agent_registry
    grants = app.state.agent_grants
    if registry._db is None:
        await registry.init()
    if grants._db is None:
        await grants.init()
    rec = await registry.register(framework="none", display_name="Test Agent", user_id="owner-1")
    cid = rec["canonical_id"]
    for a in app.state.config.agents:
        if a["name"] == "test-agent":
            a["registry_canonical_id"] = cid
    await grants.add_shelf_grant(cid, "memory:shelf", "test-agent")
    await grants.add_shelf_grant("owner-1", "memory:read", "test-agent")
    assert await grants.list_shelf_grants(cid)

    resp = await client.delete("/api/agents/test-agent")
    assert resp.status_code == 200, resp.text

    assert await grants.list_shelf_grants(cid) == []
    assert await grants.list_shelf_grants("owner-1") == []
