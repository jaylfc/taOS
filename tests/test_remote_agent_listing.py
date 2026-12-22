"""Agent listing merges local and enrolled workers into one per-record view.

The controller must list the local incus and every enrolled worker in parallel,
with a short per-worker timeout, and report one row per agent record on the
machine the record names. A worker that does not answer yields ``unreachable``
for its agents, never "stopped" and never a missing row. A container no record
claims is not an agent and must not appear.
"""
from __future__ import annotations

import asyncio
import time

import pytest

from tinyagentos.containers.backend import ContainerInfo


@pytest.mark.asyncio
async def test_dead_worker_does_not_delay_or_empty_listing(client, app, monkeypatch):
    """One dead worker does not delay or empty the list."""
    app.state.config.agents = [
        {"name": "local-a", "host": "127.0.0.1", "framework": "hermes"},
        {"name": "remote-a", "host": "10.0.0.9", "framework": "hermes", "remote": "deadbox"},
    ]

    async def _local(prefix="taos-agent-"):
        return [ContainerInfo(name="taos-agent-local-a", status="Running", ip="10.0.0.1", memory_mb=256, cpu_cores=1, project="default")]

    async def _workers(config):
        return ["deadbox"]

    async def _remote(worker):
        await asyncio.sleep(60)
        return []

    monkeypatch.setattr("tinyagentos.routes.agent_listing.list_containers", _local)
    monkeypatch.setattr("tinyagentos.routes.agent_listing._workers", _workers)
    monkeypatch.setattr("tinyagentos.routes.agent_listing._remote_list_containers", _remote)
    monkeypatch.setattr("tinyagentos.routes.agent_listing.WORKER_TIMEOUT_S", 0.05)

    start = time.monotonic()
    resp = await client.get("/api/agents/containers")
    elapsed = time.monotonic() - start

    assert resp.status_code == 200, resp.text
    assert elapsed < 2.0
    rows = {r["agent_name"]: r for r in resp.json()}
    assert rows["local-a"]["status"] == "Running"
    assert rows["remote-a"]["status"] == "unreachable"
    assert rows["remote-a"]["machine"] == "deadbox"


@pytest.mark.asyncio
async def test_resources_row_carries_worker_name(client, app, monkeypatch):
    """The resources row carries the worker name for a remote agent."""
    app.state.config.agents = [
        {"name": "remote-a", "host": "10.0.0.9", "framework": "hermes", "remote": "gpu-box"}
    ]

    async def _local(prefix="taos-agent-"):
        return []

    async def _list_all(config, local=None):
        from tinyagentos.routes.agent_listing import AgentContainer, AgentContainerListing
        return AgentContainerListing(rows=[
            AgentContainer(name="taos-agent-remote-a", agent_name="remote-a", machine="gpu-box",
                           project="default", status="Running", ip="10.0.0.9", memory_mb=512, cpu_cores=2),
        ], reachable=True, errors=[])

    monkeypatch.setattr("tinyagentos.routes.cluster_resources.list_containers", _local)
    monkeypatch.setattr("tinyagentos.routes.agent_listing.list_agent_containers_all", _list_all)
    monkeypatch.setattr("tinyagentos.routes.cluster_resources.list_agent_containers_all", _list_all)

    # Stub installed apps to avoid side effects
    async def _list_installed():
        return []
    app.state.installed_apps.list_installed = _list_installed

    resp = await client.get("/api/cluster/resources")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    agent_rows = [r for r in data["resources"] if r["type"] == "agent"]
    assert len(agent_rows) == 1
    row = agent_rows[0]
    assert row["name"] == "remote-a"
    assert row["worker"] == "gpu-box"


@pytest.mark.asyncio
async def test_same_name_on_two_machines_gives_two_correct_rows(client, app, monkeypatch):
    """Same name on two machines gives two correct rows."""
    app.state.config.agents = [
        {"name": "shared", "host": "127.0.0.1", "framework": "hermes"},
        {"name": "shared", "host": "10.0.0.9", "framework": "hermes", "remote": "gpu-box"},
    ]

    async def _local(prefix="taos-agent-"):
        return [ContainerInfo(name="taos-agent-shared", status="Running", ip="10.0.0.1", memory_mb=256, cpu_cores=1, project="default")]

    async def _workers(config):
        return ["gpu-box"]

    async def _remote(worker):
        from tinyagentos.routes.agent_listing import AgentContainer
        return [AgentContainer(name="taos-agent-shared", agent_name="shared", machine="gpu-box",
                               project="default", status="Stopped", ip=None, memory_mb=512, cpu_cores=2)]

    monkeypatch.setattr("tinyagentos.routes.agent_listing.list_containers", _local)
    monkeypatch.setattr("tinyagentos.routes.agent_listing._workers", _workers)
    monkeypatch.setattr("tinyagentos.routes.agent_listing._remote_list_containers", _remote)

    resp = await client.get("/api/agents/containers")
    assert resp.status_code == 200, resp.text
    rows = resp.json()
    shared = [r for r in rows if r["agent_name"] == "shared"]
    assert len(shared) == 2
    by_machine = {r["machine"]: r for r in shared}
    assert by_machine["local"]["status"] == "Running"
    assert by_machine["gpu-box"]["status"] == "Stopped"


@pytest.mark.asyncio
async def test_unmanaged_stopped_container_gives_no_agent_row(client, app, monkeypatch):
    """A stopped old copy that has no agent record is never listed as an agent."""
    app.state.config.agents = [
        {"name": "real", "host": "127.0.0.1", "framework": "hermes"},
    ]

    async def _local(prefix="taos-agent-"):
        return [
            ContainerInfo(name="taos-agent-real", status="Running", ip="10.0.0.1", memory_mb=256, cpu_cores=1, project="default"),
            ContainerInfo(name="taos-agent-orphan", status="Stopped", ip=None, memory_mb=0, cpu_cores=0, project="default"),
        ]

    async def _workers(config):
        return []

    monkeypatch.setattr("tinyagentos.routes.agent_listing.list_containers", _local)
    monkeypatch.setattr("tinyagentos.routes.agent_listing._workers", _workers)

    resp = await client.get("/api/agents/containers")
    assert resp.status_code == 200, resp.text
    rows = resp.json()
    names = [r["agent_name"] for r in rows]
    assert "real" in names
    assert "orphan" not in names
