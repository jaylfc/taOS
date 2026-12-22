"""Agent container listing across local and enrolled workers.

Provides a unified view of all agent containers by querying the local incus
and every enrolled worker in parallel. Results are cached for 10 seconds to
avoid hammering remotes. A worker that does not answer in time marks its
agents as ``unreachable`` without delaying the overall response.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Callable

from tinyagentos.containers import list_containers
from tinyagentos.containers.backend import ContainerInfo
from tinyagentos.routes.agent_targets import agent_container_name


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

UNREACHABLE = "unreachable"
WORKER_TIMEOUT_S = 2.0
CACHE_TTL_S = 10.0

# Module-level cache for worker listings
_listing_cache: dict[str, tuple[float, list]] = {}
_cache_lock = asyncio.Lock()


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class AgentContainer:
    """Container information enriched with agent and machine context."""
    name: str
    agent_name: str
    machine: str
    project: str | None
    status: str
    ip: str | None
    memory_mb: int
    cpu_cores: int
    memory_usage_mb: int | None = None
    cpu_usage: float | None = None
    storage_pool: str | None = None


@dataclass
class AgentContainerListing:
    """Result of listing agent containers across all machines."""
    rows: list[AgentContainer]
    reachable: bool
    errors: list[str]
    unreachable_workers: set[str] = field(default_factory=set)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _workers(config) -> list[str]:
    """Return enrolled worker names from the cluster manager.

    Returns an empty list when the cluster manager is not available or
    has no workers.
    """
    cluster = getattr(config, "cluster_manager", None)
    if cluster is None:
        return []
    try:
        return list(cluster.get_workers().keys())
    except Exception:
        return []


async def _remote_list_containers(worker: str) -> list[AgentContainer]:
    """List agent containers on an enrolled worker's incus.

    Queries the worker through its enrolled incus remote
    (``incus list <worker>: --all-projects --format=json``) and returns every
    ``taos-agent-*`` instance as an :class:`AgentContainer`. A worker that does
    not answer (incus down, remote not enrolled, timeout) raises, and the
    caller marks it unreachable.
    """
    from tinyagentos.containers.remote_instances import remote_list_instances

    instances = await remote_list_instances(worker)
    rows: list[AgentContainer] = []
    for inst in instances:
        name = inst.get("name", "") or ""
        if not name.startswith("taos-agent-"):
            continue
        rows.append(
            AgentContainer(
                name=name,
                agent_name=name.removeprefix("taos-agent-"),
                machine=worker,
                project=inst.get("project"),
                status=inst.get("status") or "Unknown",
                ip=None,
                memory_mb=0,
                cpu_cores=0,
            )
        )
    return rows


def _container_name(agent: dict) -> str:
    """The bare container name for an agent record (without remote prefix)."""
    return agent_container_name(agent)


def _record_container(agent: dict, unreachable_workers: set[str]) -> AgentContainer:
    """The container an agent record names, for a record with no live container.

    Status is ``unreachable`` when the record's machine did not answer and
    ``Unknown`` otherwise: the controller saw the machine but not that
    container, so it will not invent "stopped".
    """
    remote = agent.get("remote")
    dead = remote is not None and remote in unreachable_workers
    return AgentContainer(
        name=_container_name(agent),
        agent_name=agent["name"],
        machine=remote or "local",
        project=None,
        status=UNREACHABLE if dead else "Unknown",
        ip=None,
        memory_mb=0,
        cpu_cores=0,
    )


def _to_agent_container(info: ContainerInfo, machine: str, agent_name: str) -> AgentContainer:
    """Convert a ContainerInfo to an AgentContainer with machine context."""
    return AgentContainer(
        name=info.name,
        agent_name=agent_name,
        machine=machine,
        project=info.project,
        status=info.status,
        ip=info.ip,
        memory_mb=info.memory_mb,
        cpu_cores=info.cpu_cores,
        memory_usage_mb=info.memory_usage_mb,
        cpu_usage=info.cpu_usage,
        storage_pool=info.storage_pool,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def list_agent_containers_all(
    config,
    *,
    local: Callable | None = None,
) -> AgentContainerListing:
    """List all agent containers across local and enrolled workers.

    Args:
        config: The taOS config object containing agent definitions.
        local: Optional override for the local list_containers function
               (used by cluster_resources to pass its own list_containers).

    Returns:
        AgentContainerListing with rows for every agent record, reachable
        flag, errors list, and set of unreachable worker names.
    """
    local_func = local or list_containers

    # 1. Get local containers
    local_rows: list[AgentContainer] = []
    local_errors: list[str] = []
    local_reachable = True
    # Build set of expected (agent_name, machine) from config
    expected_agents: set[tuple[str, str]] = set()
    for agent in config.agents:
        if not isinstance(agent, dict):
            continue
        name = agent.get("name")
        if not name:
            continue
        remote = agent.get("remote")
        machine = remote or "local"
        expected_agents.add((name, machine))

    try:
        local_containers = await local_func(prefix="taos-agent-")
        for c in local_containers:
            # Extract agent name from container name
            agent_name = c.name.removeprefix("taos-agent-")
            # Only keep containers that have a matching agent record
            if (agent_name, "local") in expected_agents:
                local_rows.append(_to_agent_container(c, "local", agent_name))
    except Exception as exc:
        local_reachable = False
        local_errors.append(f"local: {exc}")

    # 2. Get enrolled workers
    workers = await _workers(config)

    # 3. Query each worker in parallel with timeout
    remote_rows: list[AgentContainer] = []
    remote_errors: list[str] = []
    unreachable_workers: set[str] = set()

    async def _query_worker(worker: str) -> tuple[str, list[AgentContainer] | Exception]:
        try:
            # Check cache first
            async with _cache_lock:
                cached = _listing_cache.get(worker)
                if cached:
                    cached_time, cached_rows = cached
                    if time.time() - cached_time < CACHE_TTL_S:
                        return worker, cached_rows

            # Query worker with timeout
            rows = await asyncio.wait_for(
                _remote_list_containers(worker),
                timeout=WORKER_TIMEOUT_S,
            )

            # Update cache
            async with _cache_lock:
                _listing_cache[worker] = (time.time(), rows)

            return worker, rows
        except asyncio.TimeoutError:
            return worker, asyncio.TimeoutError(f"worker {worker} timed out")
        except Exception as exc:
            return worker, exc

    if workers:
        results = await asyncio.gather(
            *[_query_worker(w) for w in workers],
            return_exceptions=False,
        )
        for worker, result in results:
            if isinstance(result, Exception):
                unreachable_workers.add(worker)
                remote_errors.append(str(result))
            else:
                # Only keep remote containers that have a matching agent record
                for c in result:
                    if (c.agent_name, worker) in expected_agents:
                        remote_rows.append(c)

    # 4. Merge: one row per agent record on its machine
    # Build a set of (agent_name, machine) that have live containers
    live_keys = {(c.agent_name, c.machine) for c in local_rows + remote_rows}

    # For each agent record, ensure a row exists
    all_rows = list(local_rows) + list(remote_rows)
    for agent in config.agents:
        if not isinstance(agent, dict):
            continue
        name = agent.get("name")
        if not name:
            continue
        remote = agent.get("remote")
        machine = remote or "local"
        key = (name, machine)
        if key not in live_keys:
            all_rows.append(_record_container(agent, unreachable_workers))

    # 5. Determine overall reachable flag
    reachable = local_reachable and not unreachable_workers
    errors = local_errors + remote_errors

    return AgentContainerListing(
        rows=all_rows,
        reachable=reachable,
        errors=errors,
        unreachable_workers=unreachable_workers,
    )
