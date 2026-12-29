"""Keeping agents that are already linked pointed at the bridge.

Only agents whose record says ``link: network`` are touched. Agents on proxy
devices, remote agents and other back ends are none of this module's business.
"""
from __future__ import annotations

from tinyagentos import containers
from tinyagentos.agent_link import forwarder
from tinyagentos.agent_link.directory import container_of


def is_linked(agent) -> bool:
    return (isinstance(agent, dict) and agent.get("link") == "network"
            and not agent.get("remote") and bool(agent.get("name")))


async def update_container(link, container: str) -> str | None:
    """Bring one linked container up to date. None when it is fine or not
    running (it gets the target when it starts); otherwise the problem."""
    state = await containers.get_container_state(container)
    if state is None or state["status"] != "Running":
        return None
    _, address = link._address()
    old = await forwarder.read_env(container)
    env = link.env_for(address, int(old.get("TAOS_LINK_CTL_LISTEN") or 6969))
    if old == env and await link.check(container, env) is None:
        return None
    if old:
        await forwarder.retarget(container, env)
    else:
        await forwarder.install(container, env)
    return await link.check(container, env)
