"""What the deployer calls: link a new agent, or keep today's proxy devices."""
from __future__ import annotations

import asyncio
import contextlib
import functools
import logging

from tinyagentos import containers
from tinyagentos.agent_link import forwarder
from tinyagentos.agent_link import link as link_mod

logger = logging.getLogger(__name__)


def registers_deploy(deploy):
    """The sender check counts the container as ours while ``deploy`` runs."""

    @functools.wraps(deploy)
    async def wrapper(req):
        link = link_mod.current()
        ours = (link.directory.deploying(f"taos-agent-{req.name}", req.name)
                if link is not None and not req.remote else contextlib.nullcontext())
        with ours:
            return await deploy(req)

    return wrapper


async def _incus(command: list[str], timeout: float) -> tuple[int, str]:
    """Best effort: a command that hangs or cannot start is a refusal."""
    try:
        return await containers._run(command, timeout=timeout)
    except (OSError, asyncio.TimeoutError) as exc:
        return 1, type(exc).__name__


async def _project_get(project: str, key: str) -> str | None:
    code, output = await _incus(["incus", "project", "get", project, key], 30)
    return output.strip() if code == 0 else None


async def proxy_devices_allowed(project: str | None) -> bool:
    """Read only. False only when the project is read as forbidding them."""
    project = project or "default"
    restricted = await _project_get(project, "restricted")
    if restricted is None or restricted != "true":
        return True  # unrestricted, or unknown: Incus itself will say
    return await _project_get(project, "restricted.devices.proxy") in ("allow", None)


async def proxy_devices_problem(project: str | None) -> str | None:
    """For a caller that is about to delete agents: why they could not come
    back over proxy devices. A project that cannot be read is a reason too."""
    if project is None or await _project_get(project, "restricted") is None:
        return "Incus could not say whether its project allows proxy devices"
    if not await proxy_devices_allowed(project):
        return f"the Incus project {project} does not allow proxy devices"
    return None


async def apply_nic_filters(container: str, project: str | None) -> None:
    """No other address or card number from a new agent, where Incus takes it."""
    command = ["incus", "config", "device", "override", container, "eth0",
               "security.mac_filtering=true", "security.ipv4_filtering=true"]
    if project:
        command += ["--project", project]
    code, output = await _incus(command, 60)
    if code != 0:
        logger.warning("agent link: nic filters not applied to %s: %s",
                       container, output.strip()[-200:])


async def drop_address_filter(container: str, project: str | None) -> None:
    """A proxy-device agent has nobody to apply ``ipv4_filtering`` again after
    a new bridge address, and Incus would drop its new lease: take it off."""
    command = ["incus", "config", "device", "unset", container, "eth0", "security.ipv4_filtering"]
    if project:
        command += ["--project", project]
    code, output = await _incus(command, 60)
    if code != 0:
        logger.warning("agent link: address filter of %s not removed: %s",
                       container, output.strip()[-200:])


async def connect_agent(container: str, *, project: str | None, taos_port: int,
                        llm_host_port: int, ctl_host_port: int, add_device, steps: list) -> dict:
    """Give a new local agent its route to the controller.

    Returns the fields for its record. Raises with one plain sentence when
    neither the bridge link nor (already allowed) proxy devices can be had.
    Never changes an Incus project setting.
    """
    link = link_mod.current()
    reason = None
    if link is not None:
        await apply_nic_filters(container, project)
        try:
            await link.attach(container, taos_port=taos_port)
            steps.append("agent_link: network")
            return {"link": "network"}
        except link_mod.LinkError as exc:
            reason = str(exc)
        if not await proxy_devices_allowed(project):
            raise RuntimeError(
                f"{reason}, and this machine does not allow proxy devices in its Incus "
                "project, so the agent would have no way to reach taOS.")
        logger.warning("agent link: %s uses proxy devices instead, because %s", container, reason)
        await forwarder.remove(container)
        await drop_address_filter(container, project)
    for device, listen, target in (("taos-proxy-litellm", 4000, llm_host_port),
                                   ("taos-proxy-taos", taos_port, ctl_host_port)):
        result = await add_device(
            container, device, listen=f"tcp:127.0.0.1:{listen}",
            connect=f"tcp:127.0.0.1:{target}", bind_mode="instance",
            allow_project_change=False)
        if not result.get("success"):
            because = f" ({reason})" if reason else ""
            raise RuntimeError(
                f"failed to attach proxy device {device}: {result.get('output', '')}{because}")
    steps.append("proxy_devices_attached")
    return {"link": None}  # clears what an earlier deploy of this record said
