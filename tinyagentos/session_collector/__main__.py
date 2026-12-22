"""``python -m tinyagentos.session_collector (--controller URL | --controller-file PATH) --credential-file PATH``"""
from __future__ import annotations

import argparse
import asyncio
import logging
import stat
from pathlib import Path

import httpx

from tinyagentos.session_collector.address import controller_address
from tinyagentos.session_collector.run import Collector


def read_credential(path: Path) -> str:
    """The credential, from a file only this OS user can read."""
    try:
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise SystemExit("the credential file is readable by others; chmod 600 it")
        credential = path.read_text().strip()
    except OSError as exc:
        raise SystemExit(f"cannot read the credential file: {exc.strerror}") from None
    if not credential.startswith("taoscol_"):
        raise SystemExit("the credential file does not hold a collector credential")
    return credential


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
    parser.add_argument("--allow-http", action="store_true")
    args = parser.parse_args(argv)
    address = controller_address(args.controller, args.controller_file, args.allow_http)
    credential = read_credential(args.credential_file)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    async def run() -> None:
        async with httpx.AsyncClient(
            headers={"Authorization": f"Bearer {credential}"},
            timeout=15.0, trust_env=False,
        ) as http:
            instances = [None, *args.instance] if args.instance else [None]
            await Collector(http, tuiui=args.tuiui, instances=instances,
                            address=address).run()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
