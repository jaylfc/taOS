"""Remote agent actions target the machine the record names.

The controller used to build a bare ``taos-agent-<name>`` for every action, so
stop/start/restart/logs always hit the controller's own incus and never the
worker an agent was deployed to. The routes must resolve the container target
from the agent record (``<remote>:taos-agent-<name>``) and never touch the
local name for a remote agent.
"""
from __future__ import annotations

import pytest

from tinyagentos.containers.backend import ContainerInfo


def _install_remote_listing(monkeypatch, module, rows):
    """Make the agent listing return *rows* (local + remote) for this test."""

    async def _fake_list_agent_containers_all(config, local=None):
        from tinyagentos.routes.agent_listing import AgentContainerListing
        return AgentContainerListing(rows=list(rows), reachable=True, errors=[])

    monkeypatch.setattr(module, "list_agent_containers_all", _fake_list_agent_containers_all)


@pytest.mark.asyncio
async def test_stop_remote_agent_targets_remote_container_only(client, app, monkeypatch):
    """Stop on a remote agent calls <remote>:taos-agent-x, never the local name."""
    app.state.config.agents = [
        {"name": "x", "host": "10.0.0.9", "framework": "hermes", "remote": "gpu-box"}
    ]

    calls: list[tuple[str, dict]] = []

    async def _stop(name, force=False):
        calls.append((name, {"force": force}))
        return {"success": True, "output": ""}

    async def _list_all(config, local=None):
        from tinyagentos.routes.agent_listing import AgentContainer, AgentContainerListing
        # The running container lives on the worker, not locally.
        return AgentContainerListing(
            rows=[AgentContainer(
                name="taos-agent-x", agent_name="x", machine="gpu-box",
                project="default", status="Running", ip="10.0.0.9",
                memory_mb=512, cpu_cores=2,
            )],
            reachable=True, errors=[],
        )

    monkeypatch.setattr("tinyagentos.containers.stop_container", _stop)
    monkeypatch.setattr("tinyagentos.routes.agent_listing.list_agent_containers_all", _list_all)

    resp = await client.post("/api/agents/x/stop")
    assert resp.status_code == 200, resp.text

    targets = [name for name, _ in calls]
    assert "gpu-box:taos-agent-x" in targets
    assert "taos-agent-x" not in targets
