"""Proxy devices: a container reaching a host service on its own localhost."""
from __future__ import annotations

import logging
import re

from tinyagentos import containers

logger = logging.getLogger("tinyagentos.containers")


async def add_proxy_device(
    name: str, device_name: str, listen: str, connect: str,
    bind_mode: str | None = None,
    allow_project_change: bool = True,
) -> dict:
    """Attach an incus proxy device so the container can reach a host
    service via its own localhost.

    `listen` is the container-side bind (e.g. ``tcp:127.0.0.1:4000``);
    `connect` is where incus forwards to on the host (e.g. the same
    host-local address). Stable device names let the deployer upgrade
    the target port later without device-name collisions.

    `bind_mode`: when set to ``'instance'``, incus binds the listen
    address inside the container rather than on the host.  Use this
    when the host service already owns the port (e.g. litellm on 4000)
    so incus does not try to re-bind it on the host side.

    `allow_project_change`: False on the path of creating an agent, which may
    never change an Incus project setting; a refusal is then just a failure.
    """
    cmd = [
        "incus", "config", "device", "add", name, device_name, "proxy",
        f"listen={listen}",
        f"connect={connect}",
    ]
    if bind_mode:
        cmd.append(f"bind={bind_mode}")
    code, output = await containers._run(cmd)
    if code != 0 and allow_project_change and "Proxy devices are forbidden" in (output or ""):
        # Multi-user installs put agent containers in a restricted incus
        # project (e.g. user-999) which blocks proxy devices by default. taOS
        # needs proxy devices to wire the container's localhost to host
        # services (LiteLLM, the controller). Only the trusted controller adds
        # devices, never the agent inside the container, so relaxing this one
        # restriction is safe; the isolation that matters (idmap, disk paths,
        # network) stays. Self-heal: allow proxy devices on the project named
        # in the error and retry once, so deploys work regardless of how the
        # per-user project was provisioned (the provisioning is outside taOS).
        m = re.search(r'project "([^"]+)"', output or "")
        if m:
            project = m.group(1)
            allow_code, _ = await containers._run([
                "incus", "project", "set", project,
                "restricted.devices.proxy", "allow",
            ])
            if allow_code == 0:
                logger.warning(
                    "add_proxy_device: project %r forbade proxy devices; set "
                    "restricted.devices.proxy=allow and retried %s",
                    project, device_name,
                )
                code, output = await containers._run(cmd)
    return {"success": code == 0, "output": output}
