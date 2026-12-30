"""Keeping agents that are already linked pointed at the bridge.

Only agents whose record says ``link: network`` are touched. Agents on proxy
devices, remote agents and other back ends are none of this module's business.
"""
from __future__ import annotations

import logging

from tinyagentos import containers
from tinyagentos.agent_link import forwarder

logger = logging.getLogger(__name__)


class NotReady(RuntimeError):
    """The container could not be asked yet; worth trying again."""


def is_linked(agent) -> bool:
    return (isinstance(agent, dict) and agent.get("link") == "network"
            and not agent.get("remote") and bool(agent.get("name")))


async def reapply_address_filter(container: str, project: str) -> None:
    """With ``ipv4_filtering`` Incus pins the address a running nic had, so a
    lease from a new bridge address is dropped. Setting the key again makes
    Incus build the rule for the current bridge. A nic without it is left so."""
    device = ["incus", "config", "device"]
    where = ["--project", project]
    code, output = await containers._run(
        [*device, "get", container, "eth0", "security.ipv4_filtering", *where], timeout=30)
    if code != 0 or output.strip() != "true":
        return
    for value in ("false", "true"):
        code, output = await containers._run(
            [*device, "set", container, "eth0", f"security.ipv4_filtering={value}", *where],
            timeout=60)
        if code != 0:
            logger.warning("agent link: address filter of %s not set to %s: %s",
                           container, value, output.strip()[-200:])


async def update_container(link, container: str) -> str | None:
    """Bring one linked container up to date. None when it is fine or not
    running (it gets the target when it starts); otherwise the problem.
    Raises ``NotReady`` or ``ForwarderError`` when nothing could be done in it."""
    state = await containers.get_container_state(container)
    if state is None:
        raise NotReady("Incus could not say whether it is running")
    if state["status"] != "Running":
        return None
    _, address = link._address()
    old = await forwarder.read_env(container)
    listen = old.get("TAOS_LINK_CTL_LISTEN") or "6969"
    if not (listen.isascii() and listen.isdigit() and 0 < int(listen) < 65536):
        return "the port saved in its link settings is not a port number"
    env = link.env_for(address, int(listen))
    if old == env and await link.check(container, env) is None:
        return None
    await reapply_address_filter(container, state["project"])
    if old:
        await forwarder.retarget(container, env)
    else:
        await forwarder.install(container, env)
    return await link.check(container, env)
