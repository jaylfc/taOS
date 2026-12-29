"""TinyAgentOS Worker — connects this machine to a TinyAgentOS controller."""
import argparse
import os
import sys


def _is_headless_env() -> bool:
    """Detect environments where a system tray is impossible.

    Headless when:
    - explicit --headless flag (handled by caller)
    - Linux without DISPLAY and without WAYLAND_DISPLAY (the systemd /
      docker / lxc / ssh -c case)
    - any platform when stdout isn't a TTY *and* there's no graphical
      session env hint (the curl|bash case)
    """
    if sys.platform == "linux":
        if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            return True
    return False


def _run_headless(controller: str, name: str | None) -> None:
    import asyncio

    from tinyagentos.worker.agent import WorkerAgent
    agent = WorkerAgent(controller, name)
    try:
        asyncio.run(agent.run())
    except KeyboardInterrupt:
        agent.stop()


def _run_join_in_place(
    controller: str,
    name: str | None,
    incus_port: int | None,
    incus_address: str | None,
    replace_incus_listener: bool,
    enroll_incus: bool = True,
    incus_project: str | None = None,
) -> None:
    """Join this machine as a worker in place (no worker LXC).

    Pairs over the manual-PIN flow, advertises the engines already running,
    and enrolls this machine's incus daemon as a controller remote. The PIN is
    printed; the controller owner types the address + PIN into
    taOS > Cluster > Add worker.
    """
    import asyncio

    from tinyagentos.worker.join_in_place import run_join_in_place_daemon

    kwargs = {}
    if incus_port is not None:
        kwargs["incus_port"] = incus_port
    if incus_address is not None:
        kwargs["incus_address"] = incus_address
    if replace_incus_listener:
        kwargs["replace_incus_listener"] = True
    if not enroll_incus:
        kwargs["enroll_incus"] = False
    if incus_project is not None:
        kwargs["incus_project"] = incus_project
    try:
        asyncio.run(run_join_in_place_daemon(controller, name, **kwargs))
    except KeyboardInterrupt:
        pass


def _run_pair_only(controller: str, name: str | None) -> None:
    """Pair in the foreground (PIN on this terminal), then exit 0."""
    import asyncio

    from tinyagentos.worker.join_in_place import run_pair_only

    try:
        asyncio.run(run_pair_only(controller, name))
    except KeyboardInterrupt:
        sys.exit(130)


def main():
    parser = argparse.ArgumentParser(description="TinyAgentOS Worker")
    parser.add_argument("controller", help="Controller URL (e.g. http://192.168.1.100:6969)")
    parser.add_argument("--name", help="Worker name (default: hostname)")
    parser.add_argument("--headless", action="store_true", help="Run without system tray (server mode)")
    parser.add_argument(
        "--join-in-place",
        action="store_true",
        help="Join this machine as a worker in place (no worker LXC): pair over "
        "the manual-PIN flow, advertise the engines already running, and enroll "
        "this machine's incus daemon as a controller remote",
    )
    parser.add_argument(
        "--incus-port",
        type=int,
        default=None,
        help="Safe-range port for the incus HTTPS listener (join-in-place only; "
        "default 30900)",
    )
    parser.add_argument(
        "--incus-address",
        default=None,
        help="Single address the incus listener binds (join-in-place only; "
        "default: the local address the controller reaches this machine on). "
        "Never a wildcard.",
    )
    parser.add_argument(
        "--replace-incus-listener",
        action="store_true",
        help="Replace an existing core.https_address listener instead of "
        "refusing (join-in-place only; an existing listener may serve other "
        "clients)",
    )
    parser.add_argument(
        "--no-incus-enroll",
        action="store_true",
        help="join-in-place only: register and heartbeat but leave this host's "
        "incus configuration alone and skip the incus remote enrollment",
    )
    parser.add_argument(
        "--incus-project",
        default=None,
        help="join-in-place only: the incus project the controller's trust key "
        "is limited to (created if missing; default taos)",
    )
    parser.add_argument(
        "--pair-only",
        action="store_true",
        help="Pair with the controller in the foreground (prints the PIN), "
        "then exit 0 without registering; exits at once when already paired",
    )
    args = parser.parse_args()

    if args.pair_only:
        _run_pair_only(args.controller, args.name)
        return

    if args.join_in_place:
        _run_join_in_place(
            args.controller, args.name, args.incus_port,
            args.incus_address, args.replace_incus_listener,
            not args.no_incus_enroll, args.incus_project,
        )
        return

    if args.headless or _is_headless_env():
        _run_headless(args.controller, args.name)
        return

    # Try the tray; fall back to headless if pystray (or its system deps)
    # aren't installed. The tray is a desktop convenience; the worker is
    # the load-bearing part.
    try:
        from tinyagentos.worker.tray import run_tray
    except ImportError as exc:
        print(
            f"[worker] tray dependencies unavailable ({exc}); running headless",
            file=sys.stderr,
        )
        _run_headless(args.controller, args.name)
        return

    run_tray(args.controller, args.name)


if __name__ == "__main__":
    main()
