from __future__ import annotations

"""Browser-worker entrypoint.

Wires together a BrowserContainerRunner, the browser-worker FastAPI app, and
a WorkerAgent that advertises the 'browser' capability to the taOS controller.

Usage::

    python -m tinyagentos.worker.browser_main \\
        http://taos.local:6969 \\
        --node-ip 10.0.0.5 \\
        [--name my-browser-node] \\
        [--http-api-port 7080] \\
        [--gpu]

The secret this server and the controller share comes from the environment
variable ``TAOS_BROWSER_WORKER_TOKEN`` on both sides (``--auth-token`` still
works, but shows up in the process list). Without one the server starts only on
the loopback address. The secret is a long random one of plain ASCII letters and
digits. It crosses the network as plain HTTP, like other traffic between the
controller and its workers: use it on a trusted network or over a VPN.
"""

import argparse
import asyncio
import ipaddress
import logging
import os

from fastapi import FastAPI

from tinyagentos.worker.agent import WorkerAgent
from tinyagentos.worker.browser_container import BrowserContainerRunner
from tinyagentos.worker.browser_server import create_browser_worker_app

logger = logging.getLogger(__name__)

TOKEN_ENV = "TAOS_BROWSER_WORKER_TOKEN"


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.lower() == "localhost"


def server_config(app: FastAPI, *, node_ip: str, http_api_port: int, auth_token: str | None):
    """Listen on the address the controller calls and on no other one.

    Whoever reaches this server starts and stops containers, so without a
    shared secret it is for this machine only.
    """
    import uvicorn

    if not auth_token and not _is_loopback(node_ip):
        raise SystemExit(
            f"Set {TOKEN_ENV} to the same secret here and on the controller: "
            "without it anybody on the network could start browsers on this machine."
        )
    return uvicorn.Config(app, host=node_ip, port=http_api_port, log_level="info")


def build(
    controller_url: str,
    *,
    name: str | None = None,
    node_ip: str,
    http_api_port: int = 7080,
    gpu: bool = False,
    auth_token: str | None = None,
) -> tuple[FastAPI, WorkerAgent]:
    """Construct the app + agent pair for the browser-worker.

    Returns ``(app, agent)`` without starting any server or loop.  Callers
    use this for testing; ``serve()`` drives the actual runtime.
    """
    runner = BrowserContainerRunner(node_ip=node_ip, gpu=gpu)
    app = create_browser_worker_app(runner, auth_token=auth_token)
    agent = WorkerAgent(
        controller_url,
        name=name,
        worker_port=http_api_port,
        extra_capabilities=["browser"],
        advertise_url=f"http://{node_ip}:{http_api_port}",
    )
    return app, agent


async def serve(
    controller_url: str,
    *,
    name: str | None = None,
    node_ip: str,
    http_api_port: int = 7080,
    gpu: bool = False,
    auth_token: str | None = None,
) -> None:
    """Run the browser-worker: HTTP API + WorkerAgent heartbeat loop."""
    import uvicorn

    app, agent = build(
        controller_url,
        name=name,
        node_ip=node_ip,
        http_api_port=http_api_port,
        gpu=gpu,
        auth_token=auth_token,
    )

    config = server_config(app, node_ip=node_ip, http_api_port=http_api_port, auth_token=auth_token)
    server = uvicorn.Server(config)

    # Run the WorkerAgent registration + heartbeat loop concurrently with uvicorn.
    agent_task = asyncio.create_task(agent.run())
    try:
        await server.serve()
    finally:
        agent.stop()
        agent_task.cancel()
        try:
            await agent_task
        except asyncio.CancelledError:
            pass


def main() -> None:
    parser = argparse.ArgumentParser(description="taOS browser-worker")
    parser.add_argument("controller", help="Controller base URL, e.g. http://taos.local:6969")
    parser.add_argument("--name", default=None, help="Worker name (defaults to hostname)")
    parser.add_argument("--node-ip", required=True, help="Reachable IP of this node")
    parser.add_argument("--http-api-port", type=int, default=7080, help="Port for the worker HTTP API")
    parser.add_argument("--gpu", action="store_true", help="Use the GPU-accelerated Neko image")
    parser.add_argument("--auth-token", default=os.environ.get(TOKEN_ENV) or None, help=f"Shared secret (better: {TOKEN_ENV})")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    asyncio.run(
        serve(
            args.controller,
            name=args.name,
            node_ip=args.node_ip,
            http_api_port=args.http_api_port,
            gpu=args.gpu,
            auth_token=args.auth_token,
        )
    )


if __name__ == "__main__":
    main()
