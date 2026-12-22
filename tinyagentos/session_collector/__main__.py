"""``python -m tinyagentos.session_collector --controller URL --credential-file PATH``"""
from __future__ import annotations

import argparse
import asyncio
import ipaddress
import logging
import stat
from pathlib import Path
from urllib.parse import urlsplit

import httpx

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


def _loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_url(url: str, allow_http: bool) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SystemExit("--controller must be an http or https address")
    if parts.scheme == "http" and not allow_http and not _loopback(parts.hostname):
        raise SystemExit("plain http would send the credential in the clear; "
                         "use https, or pass --allow-http on a network you trust")
    return url.rstrip("/")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="taos-session-collector", description=__doc__)
    parser.add_argument("--controller", required=True, help="the taOS controller's address")
    parser.add_argument("--credential-file", required=True, type=Path)
    parser.add_argument("--instance", action="append", metavar="DIR",
                        help="a further tuiui instance to watch (repeatable)")
    parser.add_argument("--tuiui", default="tuiui", help="the tuiui executable")
    parser.add_argument("--allow-http", action="store_true")
    args = parser.parse_args(argv)
    url = check_url(args.controller, args.allow_http)
    credential = read_credential(args.credential_file)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    async def run() -> None:
        async with httpx.AsyncClient(
            base_url=url, headers={"Authorization": f"Bearer {credential}"},
            timeout=15.0, trust_env=False,
        ) as http:
            instances = [None, *args.instance] if args.instance else [None]
            await Collector(http, tuiui=args.tuiui, instances=instances).run()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
