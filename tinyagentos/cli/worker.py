"""`taos worker ...` subcommands.

Manage the local worker LXC on the controller host (the bare host this
CLI is running on). Three subcommands:

  taos worker convert-to-lxc <controller_url> [-y]
      Convert a flat-mode taOS install to worker-LXC mode. Drains
      existing flat-mode agents (memory dirs on shared cluster storage
      survive), runs install-worker.sh fresh to set up the worker LXC,
      and redeploys each agent inside the new worker LXC's nested incus.

  taos worker dedup enable|disable
      Toggle bees deduplication daemon inside the worker LXC.

  taos worker resize-storage --size SIZE
      Expand the worker LXC's btrfs loopback file. Stops the LXC,
      truncates the file to the new size, restarts the LXC, and
      grows the btrfs filesystem. SIZE is read by
      ``tinyagentos.size_units``: IEC (``1.5TiB``), SI (``2TB``), a bare
      unit letter (``500G``) or a raw byte count.

Invoked via the ``taos-worker-ctl`` console script or directly:

    python -m tinyagentos.cli.worker <subcommand> ...
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import subprocess
import sys
from pathlib import Path

from tinyagentos.app import resolve_data_dir
from tinyagentos.cli.taosctl.client import ApiError, TaosClient
from tinyagentos.cluster.convert_to_lxc import (
    drain_and_delete_agents,
    why_agents_cannot_return,
    list_flat_mode_agents,
    redeploy_agents,
)
from tinyagentos.config import load_config
from tinyagentos.llm_proxy import LLMProxy
from tinyagentos.size_units import parse_size_bytes

logger = logging.getLogger(__name__)


def _load_agents_json(path: Path = Path("data/agents.json")) -> list[dict]:
    """Load the controller's agents.json as a list of agent config dicts."""
    if not path.exists():
        return []
    return json.loads(path.read_text())


async def _get_verified_gateway_port() -> int:
    """Query the LOCAL controller for the verified LLM gateway agent-listener port.

    Uses the taosctl authenticated client (TAOS_TOKEN or ~/.config/taosctl/config.json).
    Returns 0 and exits non-zero when the local controller is unreachable, returns
    non-2xx, or reports the gateway as not running.
    """
    try:
        resp = await asyncio.to_thread(TaosClient().get, "/api/settings/llm-proxy")
    except ApiError as exc:
        if exc.status in (401, 403):
            print(
                f"ERROR: local controller rejected the token (HTTP {exc.status}): "
                "set TAOS_TOKEN or run taosctl login. "
                f"Detail: {exc.message}",
                file=sys.stderr,
            )
        else:
            print(
                f"ERROR: local controller returned HTTP {exc.status} for "
                f"/api/settings/llm-proxy: {exc.message}",
                file=sys.stderr,
            )
        return 0
    except Exception as exc:
        print(
            "ERROR: cannot reach local controller at http://127.0.0.1:6969 "
            "(TAOS_TOKEN or ~/.config/taosctl/config.json required). "
            f"Detail: {exc}",
            file=sys.stderr,
        )
        return 0
    if not isinstance(resp, dict) or not resp.get("running") or not resp.get("port"):
        print(
            "ERROR: local controller reports gateway not running or port missing. "
            "Ensure TAOS_TOKEN or ~/.config/taosctl/config.json is set and the "
            "controller is active.",
            file=sys.stderr,
        )
        return 0
    try:
        return int(resp["port"])
    except (TypeError, ValueError):
        print(
            "ERROR: local controller returned an invalid gateway port.",
            file=sys.stderr,
        )
        return 0


async def _get_agent_controller_port() -> int:
    """The LOCAL controller's verified agent controller listener port, or 0."""
    try:
        resp = await asyncio.to_thread(TaosClient().get, "/api/settings/llm-proxy")
        return int(resp.get("agent_controller_port") or 0)
    except Exception:
        return 0


async def _convert_to_lxc(args) -> int:
    # Preflight: verify gateway port against the LOCAL controller before
    # touching anything. If this fails, exit non-zero having deleted nothing.
    print("Verifying gateway port on local controller...")
    gateway_port = await _get_verified_gateway_port()
    if gateway_port == 0:
        return 1
    agent_controller_port = await _get_agent_controller_port()
    if agent_controller_port == 0:
        print("ERROR: local controller reports the agent controller listener not running.",
              file=sys.stderr)
        return 1

    # Load config and build LLMProxy before touching anything. A bad
    # config.yaml must abort having deleted nothing.
    try:
        data_dir = resolve_data_dir()
        config = load_config(data_dir / "config.yaml")
    except (ValueError, OSError) as exc:
        print(f"ERROR: invalid config: {exc}", file=sys.stderr)
        return 1
    llm_proxy = LLMProxy(
        port=config.server.get("litellm_port", 7834),
        data_dir=data_dir,
    )

    print("Enumerating flat-mode agents...")
    agents = list_flat_mode_agents()
    if not agents:
        print("No flat-mode agents found; nothing to drain.")
    else:
        print(f"Found {len(agents)} flat-mode agents:")
        for a in agents:
            print(f"  {a['name']} ({a['state']})")
        problem = await why_agents_cannot_return(agents)
        if problem:
            print(f"ERROR: {problem}, so these agents could not be created again. "
                  "Nothing was deleted.", file=sys.stderr)
            return 1
        if not args.yes:
            try:
                resp = input("Delete these and continue? [y/N] ")
            except EOFError:
                resp = "n"
            if resp.strip().lower() != "y":
                print("Aborted.")
                return 1

        print("Stopping and deleting flat-mode agents...")
        await drain_and_delete_agents(agents)

    print("Running install-worker.sh fresh...")
    install_path = Path("scripts/install-worker.sh")
    if not install_path.exists():
        print(f"ERROR: {install_path} not found. Run from the repo root.", file=sys.stderr)
        return 2
    r = subprocess.run(
        ["bash", str(install_path), args.controller_url],
        check=False,
    )
    if r.returncode != 0:
        print(f"install-worker.sh failed with code {r.returncode}", file=sys.stderr)
        return r.returncode

    print("Redeploying agents into worker LXC...")
    agent_cfgs = _load_agents_json(data_dir / "agents.json")
    failed = await redeploy_agents(agent_cfgs, llm_proxy=llm_proxy, gateway_port=gateway_port,
                                    agent_controller_port=agent_controller_port,
                                    data_dir=data_dir)
    if failed:
        print(f"Redeploy failed for: {', '.join(failed)}", file=sys.stderr)
        return 1

    print("Convert-to-LXC complete.")
    return 0


def _dedup(args) -> int:
    """Toggle bees inside the worker LXC."""
    action = args.action  # "enable" or "disable"
    cmd = [
        "sudo", "incus", "exec", "taos-worker", "--",
        "systemctl", action, "--now", "bees.service",
    ]
    r = subprocess.run(cmd, check=False)
    if r.returncode != 0:
        print(f"systemctl {action} bees.service failed inside worker LXC", file=sys.stderr)
    else:
        print(f"bees {action}d in worker LXC")
    return r.returncode


def _parse_iec_bytes(s: str) -> int:
    """Parse a size string into integer bytes.

    Delegates to :mod:`tinyagentos.size_units`, so it accepts more than
    the truncate(1) set this used to handle: IEC suffixes (``KiB``..``PiB``,
    1024-based), SI suffixes (``kB``..``PB``, 1000-based), a bare unit
    letter (``500G``, ``512M`` -- 1024-based) and a raw byte count.
    Raises ``ValueError`` on anything else, including negative and
    non-finite values.
    """
    return parse_size_bytes(s)


def _resize_storage(args) -> int:
    """Resize the worker LXC's btrfs loopback file in place.

    Sequence:
      1. Stop the worker LXC.
      2. truncate -s <new_size> the loopback image.
      3. Start the worker LXC.
      4. Grow the btrfs filesystem inside via ``btrfs filesystem resize max``.
    """
    pool_img = "/var/lib/incus/disks/taos-worker-pool.img"
    new_size_str = args.size

    try:
        new_bytes = _parse_iec_bytes(new_size_str)
    except ValueError as exc:
        print(f"Invalid --size: {exc}", file=sys.stderr)
        return 2

    # Pre-flight: refuse to shrink (would destroy data).
    try:
        current_bytes = int(subprocess.check_output(
            ["sudo", "stat", "-c", "%s", pool_img], text=True
        ).strip())
    except subprocess.CalledProcessError:
        print(f"Could not stat {pool_img}; is the worker installed?", file=sys.stderr)
        return 2
    if new_bytes <= current_bytes:
        print(
            f"Refusing to shrink: current size is {current_bytes} bytes, "
            f"requested {new_bytes} bytes ({new_size_str}). "
            f"Shrinking would destroy data.",
            file=sys.stderr,
        )
        return 2

    print("Stopping taos-worker...")
    subprocess.run(["sudo", "incus", "stop", "taos-worker"], check=True)

    print(f"Resizing {pool_img} to {new_size_str} ({new_bytes} bytes)...")
    # Hand truncate(1) the byte count, not the string the operator typed:
    # truncate has no IEC suffixes, so `--size 1.5TiB` -- which this CLI
    # now advertises and the pre-flight above already accepted -- would be
    # rejected by truncate after the worker had been stopped.
    subprocess.run(["sudo", "truncate", "-s", str(new_bytes), pool_img], check=True)

    print("Starting taos-worker...")
    subprocess.run(["sudo", "incus", "start", "taos-worker"], check=True)

    print("Resizing btrfs filesystem inside worker LXC...")
    subprocess.run(
        [
            "sudo", "incus", "exec", "taos-worker", "--",
            "btrfs", "filesystem", "resize", "max",
            "/var/lib/incus/storage-pools/default",
        ],
        check=True,
    )
    print(f"Resize to {new_size_str} complete.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse tree for ``taos worker ...``.

    Returned so the parent CLI dispatcher can attach this as a subparser
    group, and so tests can drive the parser directly without side-effects.
    """
    parser = argparse.ArgumentParser(
        prog="taos worker",
        description="Manage the local taOS worker LXC",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # --- convert-to-lxc ---
    p_convert = sub.add_parser(
        "convert-to-lxc",
        help="Convert flat-mode install to worker-LXC mode",
    )
    p_convert.add_argument("controller_url", help="Controller base URL, e.g. http://192.168.1.10:6969")
    p_convert.add_argument(
        "-y", "--yes", action="store_true",
        help="Skip confirmation prompt",
    )
    p_convert.set_defaults(func=lambda a: asyncio.run(_convert_to_lxc(a)))

    # --- dedup ---
    p_dedup = sub.add_parser(
        "dedup",
        help="Enable/disable bees deduplication daemon inside the worker LXC",
    )
    p_dedup.add_argument("action", choices=["enable", "disable"])
    p_dedup.set_defaults(func=_dedup)

    # --- resize-storage ---
    p_resize = sub.add_parser(
        "resize-storage",
        help="Resize the worker LXC's btrfs loopback file in place",
    )
    p_resize.add_argument(
        "--size", required=True,
        help=(
            "New size, e.g. 500G, 1.5TiB, 2TB or a raw byte count. "
            "IEC suffixes (KiB..PiB) and bare unit letters are 1024-based; "
            "SI suffixes (kB..PB) are 1000-based."
        ),
    )
    p_resize.set_defaults(func=_resize_storage)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    ns = parser.parse_args(argv)
    return ns.func(ns)


if __name__ == "__main__":
    sys.exit(main())
