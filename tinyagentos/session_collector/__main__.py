"""``python -m tinyagentos.session_collector (--controller URL | --controller-file PATH) --credential-file PATH``"""
from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

import httpx

from tinyagentos.session_collector.address import controller_address
from tinyagentos.session_collector.credential import read_credential
from tinyagentos.session_collector.pinning import pinned_context, shows_pin
from tinyagentos.session_collector.run import Collector

_LOOK_EVERY = 2.0  # seconds


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="taos-session-collector", description=__doc__)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--controller", help="the taOS controller's address")
    where.add_argument("--controller-file", type=Path,
                       help="a file holding the address, read again before each message")
    parser.add_argument("--credential-file", required=True, type=Path)
    parser.add_argument("--instance", action="append", metavar="DIR",
                        help="a further tuiui instance to watch (repeatable)")
    parser.add_argument("--tuiui", default="tuiui", help="the tuiui executable")
    parser.add_argument("--allow-http", action="store_true",
                        help="plain http, to a controller on this machine only")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        asyncio.run(_serve(args))
    except KeyboardInterrupt:
        pass


async def _serve(args) -> None:
    """Run with the credential file as it is now; wait for a missing one, and
    start over when it is replaced."""
    while True:
        while not args.credential_file.exists():
            await asyncio.sleep(_LOOK_EVERY)
        seen = _stamp(args.credential_file)
        run = asyncio.ensure_future(_run(args))
        while not run.done() and _stamp(args.credential_file) in (seen, None):
            await asyncio.wait({run}, timeout=_LOOK_EVERY)
        if run.done():
            return run.result()
        run.cancel()
        await asyncio.gather(run, return_exceptions=True)


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_ino, found.st_mtime_ns


async def _run(args) -> None:
    credential, pin, tls_port = read_credential(args.credential_file)
    if args.controller_file and pin is None:
        raise SystemExit("--controller-file needs the controller's certificate fingerprint "
                         "as the second line of the credential file")
    address = controller_address(args.controller, args.controller_file, args.allow_http,
                                 pinned=pin is not None, tls_port=tls_port)
    context = pinned_context(pin) if pin else None

    async def accepts(url: str) -> bool:
        return await shows_pin(url, context)

    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {credential}"},
        timeout=15.0, trust_env=False, follow_redirects=False,
        verify=context if context else True,
    ) as http:
        instances = [None, *args.instance] if args.instance else [None]
        await Collector(http, tuiui=args.tuiui, instances=instances,
                        address=address, accepts=accepts if context else None).run()


if __name__ == "__main__":
    main()
