"""Deploy to another machine of the cluster: frameworks that sign in to their
own model provider, and the container's route back to the controller.

Such an agent gets no taOS gateway key. Inside its container the controller and
the message bus are on 127.0.0.1, each behind an incus proxy device that
connects from the worker to the controller's address.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from urllib.parse import urlparse

from tinyagentos.auth import _is_loopback
from tinyagentos.frameworks import FRAMEWORKS

logger = logging.getLogger("tinyagentos.deployer")

CONTROLLER_DEVICE = "taos-proxy-taos"
BUS_DEVICE = "taos-proxy-bus"
BUS_LISTEN_PORT = 7900
CONTAINER_HOST = "127.0.0.1"


def own_model_sign_in(framework: str | None) -> bool:
    """True when the framework's manifest says it signs in to its own model."""
    return bool(FRAMEWORKS.get(framework or "", {}).get("own_model_sign_in"))


def own_sign_in_frameworks() -> list[str]:
    return sorted(name for name in FRAMEWORKS if own_model_sign_in(name))


def _not_reachable_from_a_worker(host: str) -> bool:
    return not host or _is_loopback(host) or host.strip("[]") in ("0.0.0.0", "::")


def address_problem(controller_host: str) -> str | None:
    """Why the worker cannot use this controller address, or None.

    A loopback address would also reach the controller looking like its own
    console, so it is refused rather than tried.
    """
    if _not_reachable_from_a_worker(controller_host):
        return (
            f"the controller address a worker would use ({controller_host or 'none'}) is "
            "loopback or unspecified; set TAOS_CONTROLLER_CALLBACK_HOST to an address "
            "the worker can reach"
        )
    return None


def _tcp(host: str, port: int) -> str:
    return f"tcp:[{host}]:{port}" if ":" in host and "[" not in host else f"tcp:{host}:{port}"


def bus_connect(controller_host: str) -> tuple[str | None, str | None]:
    """``(connect address, None)`` or ``(None, why there is no bus route)``.

    The bus is the one the controller uses. A loopback address there means the
    bus runs on the controller machine, so the worker reaches it at the
    controller's address.
    """
    from tinyagentos.routes.a2a_bus import _bus_url

    parsed = urlparse(_bus_url())
    if parsed.scheme != "http" or not parsed.hostname:
        return None, "the controller's bus address is not plain http, which this route cannot forward"
    host = controller_host if _not_reachable_from_a_worker(parsed.hostname) else parsed.hostname
    return _tcp(host, parsed.port or 80), None


def container_env() -> dict[str, str]:
    return {"TAOS_A2A_BUS_URL": f"http://{CONTAINER_HOST}:{BUS_LISTEN_PORT}"}


async def attach_route(
    container: str, *, controller_host: str, controller_port: int, listen_port: int, add_device,
) -> list[str]:
    """Attach the proxy devices; return the deploy steps to record."""
    steps: list[str] = []
    devices = [(CONTROLLER_DEVICE, listen_port, _tcp(controller_host, controller_port))]
    connect, problem = bus_connect(controller_host)
    if connect:
        devices.append((BUS_DEVICE, BUS_LISTEN_PORT, connect))
    else:
        logger.warning("deploy %s: no message bus route: %s", container, problem)
        steps.append(f"bus: warning: {problem}")
    for name, port, target in devices:
        res = await add_device(
            container, name, listen=f"tcp:{CONTAINER_HOST}:{port}", connect=target,
            bind_mode="instance",
        )
        if not res.get("success"):
            raise RuntimeError(f"failed to attach proxy device {name}: {res.get('output', '')}")
    steps.append("proxy_devices_attached")
    return steps


async def _answer(container: str, url: str, run, *, attempts: int) -> str | None:
    """The body (or status code) the container got from ``url``, or None."""
    for attempt in range(attempts):
        code, output = await run(container, ["curl", "-sS", "--max-time", "10", *url.split()], timeout=30)
        if code == 0:
            return output
        if attempt + 1 < attempts:
            await asyncio.sleep(2)
    return None


async def confirm_route(container: str, *, listen_port: int, run) -> list[str]:
    """The container itself must get the controller's version, or raise.

    A silent bus does not fail the deploy; it is recorded as a warning step.
    """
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
    steps = ["controller_route_confirmed"]
    bus = f"-o /dev/null -w %{{http_code}} http://{CONTAINER_HOST}:{BUS_LISTEN_PORT}/a2a/channels"
    if await _answer(container, bus, run, attempts=2) is None:
        steps.append("bus: warning: the container got no answer from the message bus")
    return steps


def controller_main_port(config) -> int:
    server = getattr(config, "server", None) or {}
    return int(os.environ.get("TAOS_PORT") or server.get("port", 6969))
