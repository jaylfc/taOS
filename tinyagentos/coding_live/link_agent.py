"""Link an agent to the managed container it runs on, as taOS does for a new one:

    python -m tinyagentos.coding_live.link_agent --data-dir DIR [--project NAME] AGENT_ID CONTAINER_ID

AGENT_ID is the agent's canonical id, CONTAINER_ID the id of the container's
record, NAME the folder of the agent's session when several agents share the
container. The agent and the container must have the same owner. A link the owner
set or removed stays as it is."""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

from tinyagentos.agent_registry_store import AgentRegistryStore
from tinyagentos.app_containers import AppContainersStore
from tinyagentos.auth import AuthManager
from tinyagentos.coding_live.agent_sessions import link_agent
from tinyagentos.coding_live.store import CodingLiveStore


async def run(data_dir: Path, agent: str, container: str, project: str = "") -> str:
    paths = [data_dir / n for n in ("agent_registry.db", "app_containers.db", "coding_sessions.db")]
    if not all(p.is_file() for p in paths):
        return f"{data_dir} is not the data folder of a taOS"
    stores = [kind(p) for kind, p in zip((AgentRegistryStore, AppContainersStore, CodingLiveStore), paths)]
    opened = []
    try:
        for store in stores:
            await store.init()
            opened.append(store)
        state = SimpleNamespace(agent_registry=stores[0], app_containers=stores[1],
                                coding_live_store=stores[2], auth=AuthManager(data_dir))
        return await link_agent(state, agent, container_id=container, project=project)
    finally:
        for store in opened:
            await store.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tinyagentos.coding_live.link_agent",
                                     description="Link an agent to its managed container.")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--project", default="", help="the folder name, as the list of sessions shows it")
    parser.add_argument("agent")
    parser.add_argument("container")
    args = parser.parse_args(argv)
    refused = asyncio.run(run(args.data_dir, args.agent, args.container, args.project))
    print(f"not linked: {refused}" if refused else "linked", file=sys.stderr if refused else sys.stdout)
    return 1 if refused else 0


if __name__ == "__main__":
    raise SystemExit(main())
