"""The deploy route keeps what the deployer says about the link."""
from __future__ import annotations

import asyncio
from unittest.mock import Mock

import pytest

from tinyagentos import deployer


async def _deploy_through_the_route(client, monkeypatch, record):
    app = client._transport.app
    app.state.registry = Mock(list_available=Mock(return_value=[]), get=Mock(return_value=None))
    app.state.hardware_profile = None
    app.state.cluster_manager = None

    async def deploy_agent(req):
        return {"success": True, "ip": "10.0.0.5", "llm_key": "sk-x", "record": record}

    monkeypatch.setattr(deployer, "deploy_agent", deploy_agent)
    reply = await client.post("/api/agents/deploy", json={"name": "linked", "framework": "none"})
    assert reply.status_code == 200, reply.text
    name = reply.json()["name"]
    for _ in range(100):
        agent = next(a for a in app.state.config.agents if a["name"] == name)
        if agent.get("status") == "running":
            return app, agent
        await asyncio.sleep(0.05)
    raise AssertionError(agent)


@pytest.mark.asyncio
async def test_the_record_says_network_and_is_saved(client, monkeypatch):
    app, agent = await _deploy_through_the_route(client, monkeypatch, {"link": "network"})
    assert agent["link"] == "network"
    await asyncio.sleep(0.2)
    assert "link: network" in app.state.config.config_path.read_text()
