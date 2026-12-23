"""Deploy to another machine of the cluster: frameworks that sign in to their
own model provider, and the container's route back to the controller.

Such an agent gets no taOS gateway key. Inside its container the controller is
on 127.0.0.1, behind an incus proxy device that connects from the worker to the
controller's address. Nothing else of the controller's machine is forwarded: the
message bus is used through the controller's own /api/a2a/bus routes.

The traffic is plain http. Over the tailnet it is encrypted underneath; over a
private network it is not. A public address is refused.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import os

from tinyagentos.auth import _is_loopback
from tinyagentos.frameworks import FRAMEWORKS

CONTROLLER_DEVICE = "taos-proxy-taos"
CONTAINER_HOST = "127.0.0.1"
_TAILNET = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))


def own_model_sign_in(framework: str | None) -> bool:
    """True when the framework's manifest says it signs in to its own model."""
    return bool(FRAMEWORKS.get(framework or "", {}).get("own_model_sign_in"))


def own_sign_in_frameworks() -> list[str]:
    return sorted(name for name in FRAMEWORKS if own_model_sign_in(name))


def _not_reachable_from_a_worker(host: str) -> bool:
    return not host or _is_loopback(host) or host.strip("[]") in ("0.0.0.0", "::")


def _ip(host: str):
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


def address_problem(controller_host: str) -> str | None:
    """Why the worker cannot use this controller address, or None.

    A loopback address would also reach the controller looking like its own
    console, and a public one would carry the agent's token across the
    internet unencrypted, so both are refused rather than tried. A name is
    refused because what it resolves to on the worker is not known here.
    """
    ip = _ip(controller_host)
    if _not_reachable_from_a_worker(controller_host):
        why = "is loopback or unspecified"
    elif ip is None:
        why = "is a name, not an IP address"
    elif ip.is_global:
        why = "is public and the connection is not encrypted"
    else:
        return None
    return (
        f"the controller address a worker would use ({controller_host or 'none'}) {why}; "
        "set TAOS_CONTROLLER_CALLBACK_HOST to the controller's tailnet or private IP address"
    )


def _address_note(controller_host: str) -> str:
    ip = _ip(controller_host)
    how = (
        "tailnet, encrypted underneath" if any(ip in net for net in _TAILNET)
        else "private network, plain http, not encrypted"
    )
    return f"controller_address: {controller_host} ({how})"


def _tcp(host: str, port: int) -> str:
    return f"tcp:[{host}]:{port}" if ":" in host and "[" not in host else f"tcp:{host}:{port}"


async def attach_route(
    container: str, *, controller_host: str, controller_port: int, listen_port: int, add_device,
) -> list[str]:
    """Give the container its way to the controller; return the deploy steps.

    The one place that creates it, so another kind of route can replace this
    function. It changes nothing on the worker beyond the container itself.
    """
    res = await add_device(
        container, CONTROLLER_DEVICE, listen=f"tcp:{CONTAINER_HOST}:{listen_port}",
        connect=_tcp(controller_host, controller_port), bind_mode="instance",
    )
    if not res.get("success"):
        output = res.get("output") or ""
        worker = container.partition(":")[0]
        if "Proxy devices are forbidden" in output:
            raise RuntimeError(
                f"{worker} does not allow proxy devices for this container's project, so "
                f"the agent has no way to the controller. Nothing was changed on {worker}."
            )
        raise RuntimeError(f"failed to attach proxy device {CONTROLLER_DEVICE}: {output}")
    return [_address_note(controller_host), "proxy_devices_attached"]


async def _answer(container: str, url: str, run, *, attempts: int) -> str | None:
    """The body the container got from ``url``, or None."""
    for attempt in range(attempts):
        code, output = await run(container, ["curl", "-sS", "--max-time", "10", url], timeout=30)
        if code == 0:
            return output
        if attempt + 1 < attempts:
            await asyncio.sleep(2)
    return None


async def confirm_route(container: str, *, listen_port: int, run) -> list[str]:
    """The container itself must get the controller's version, or raise."""
    body = await _answer(
        container, f"http://{CONTAINER_HOST}:{listen_port}/api/version", run, attempts=5,
    )
    try:
        answered = "version" in json.loads(body or "")
    except (ValueError, TypeError):
        answered = False
    if not answered:
        raise RuntimeError(
            "the new container could not reach the controller (no answer from /api/version); "
            "check that the worker can reach the controller's address and port"
        )
    return ["controller_route_confirmed"]


def controller_main_port(config) -> int:
    server = getattr(config, "server", None) or {}
    return int(os.environ.get("TAOS_PORT") or server.get("port", 6969))
