"""``python -m tinyagentos.session_collector (--controller URL | --controller-file PATH) --credential-file PATH``"""
from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

import httpx

from tinyagentos.session_collector.activity import Activities
from tinyagentos.session_collector.answers import Answers
from tinyagentos.session_collector.address import controller_address
from tinyagentos.session_collector.credential import read_credential
from tinyagentos.session_collector.limits_send import Limits
from tinyagentos.session_collector.pinning import pinned_context, shows_pin
from tinyagentos.session_collector.run import Collector
from tinyagentos.session_collector.text import TextAnswers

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
    parser.add_argument("--session-text", action="store_true",
                        help="let your devices read what was typed and written in your sessions; "
                             "without it only the list is sent")
    parser.add_argument("--no-activity", action="store_true",
                        help="do not say what a working session does (one word, such as command, "
                             "edit or web) and which model answered; both are read from its file")
    parser.add_argument("--session-steps", action="store_true",
                        help="like --session-text, and for one step at a time its command and output; "
                             "these often contain passwords")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        asyncio.run(_serve(args))
    except KeyboardInterrupt:
        pass


async def _serve(args) -> None:
    """Wait for the credential file, then run; a replaced file is taken up
    without starting again, so the rows and the last good address stay."""
    while not args.credential_file.exists():
        await asyncio.sleep(_LOOK_EVERY)
    await _run(args)


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_ino, found.st_mtime_ns


def _credential(args) -> tuple[str, str | None, int | None]:
    credential, pin, tls_port = read_credential(args.credential_file)
    if args.controller_file and pin is None:
        raise SystemExit("--controller-file needs the controller's certificate fingerprint "
                         "as the second line of the credential file")
    return credential, pin, tls_port


def _client(credential: str, context) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"Authorization": f"Bearer {credential}"},
        timeout=15.0, trust_env=False, follow_redirects=False,
        verify=context if context else True,
    )


async def _run(args) -> None:
    seen = _stamp(args.credential_file)
    credential, pin, tls_port = _credential(args)
    context = pinned_context(pin) if pin else None
    address = controller_address(args.controller, args.controller_file, args.allow_http,
                                 pinned=pin is not None, tls_port=lambda: tls_port)

    async def accepts(url: str) -> bool:
        return await shows_pin(url, context)

    clients = [_client(credential, context)]  # a replaced one may still be sending
    instances = [None, *args.instance] if args.instance else [None]
    collector = Collector(clients[0], tuiui=args.tuiui, instances=instances,
                          address=address, accepts=accepts if context else None,
                          limits=Limits(Path.home()))
    run = asyncio.ensure_future(collector.run())
    wants_text = args.session_text or args.session_steps
    text = asyncio.ensure_future(TextAnswers(collector, steps=args.session_steps).run()) if wants_text else None
    activity = None if args.no_activity else asyncio.ensure_future(Activities(collector).run())
    models = None if args.no_activity else asyncio.ensure_future(Answers(collector).run())
    try:
        while not run.done():
            await asyncio.wait({run}, timeout=_LOOK_EVERY)
            now = _stamp(args.credential_file)
            if now in (seen, None):
                continue
            seen = now
            try:
                new, new_pin, new_port = _credential(args)
                if (new_pin is None) != (pin is None):
                    raise SystemExit("the certificate fingerprint appeared or went away")
                if (new_pin, new_port) == (pin, tls_port):
                    clients[-1].headers["Authorization"] = f"Bearer {new}"
                    collector.renewed()
                else:
                    new_context = pinned_context(new_pin) if new_pin else None
                    pin, tls_port, context = new_pin, new_port, new_context
                    clients.append(_client(new, context))
                    collector.renewed(clients[-1])
            except SystemExit as exc:
                logging.getLogger(__name__).warning(
                    "%s; still using the credential read before", exc)
        run.result()
    finally:
        tasks = [t for t in (run, text, activity, models) if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for client in clients:
            await client.aclose()


if __name__ == "__main__":
    main()
