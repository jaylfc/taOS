"""CLI for managing device-link peer links and mirroring toggles.

Link management is an owner decision, so the CLI authenticates as a signed-in
session, never with a local or agent token. ``TAOS_SESSION_FILE`` names a file
(mode 0600) whose first line is the ``taos_session`` cookie value and whose
second line is the ``csrf_token`` cookie value. Bundles are read from and
written to files or stdin; no secret is ever taken from the command line.

Usage:
  python -m tinyagentos.device_link_cli identity
  python -m tinyagentos.device_link_cli peers
  python -m tinyagentos.device_link_cli offer --base-url URL [--out bundle.json]
  python -m tinyagentos.device_link_cli redeem --my-base-url URL [--bundle bundle.json | -] [--name NAME]
  python -m tinyagentos.device_link_cli toggle <peer_did> [--send on|off] [--receive on|off]
  python -m tinyagentos.device_link_cli unlink <peer_did>
  python -m tinyagentos.device_link_cli flush
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path


def _base_url(args: argparse.Namespace) -> str:
    return (args.api or os.environ.get("TAOS_API") or "http://127.0.0.1:6969").rstrip("/")


def _session() -> tuple[str, str]:
    path = os.environ.get("TAOS_SESSION_FILE", "")
    if not path:
        raise SystemExit("set TAOS_SESSION_FILE to a file with the session cookie and csrf cookie on two lines")
    p = Path(path)
    if p.stat().st_mode & 0o077:
        raise SystemExit("TAOS_SESSION_FILE must not be readable by other users (chmod 600)")
    lines = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(lines) < 2:
        raise SystemExit("TAOS_SESSION_FILE needs the session cookie on line 1 and the csrf cookie on line 2")
    return lines[0], lines[1]


def _req(method: str, url: str, body: dict | None = None) -> dict:
    session, csrf = _session()
    headers = {
        "Accept": "application/json",
        "Cookie": f"taos_session={session}; csrf_token={csrf}",
        "X-CSRF-Token": csrf,
    }
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage taOS device-link peers and mirroring")
    parser.add_argument("--api", default="", help="Controller base URL (default http://127.0.0.1:6969)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("identity", help="Print local device_id and Ed25519 pubkey")
    sub.add_parser("peers", help="List linked controllers")

    p_offer = sub.add_parser("offer", help="Create a single-use link bundle (10 minutes)")
    p_offer.add_argument("--base-url", required=True, help="This controller's address as the peer will reach it")
    p_offer.add_argument("--out", default="", help="Write the bundle to this file (mode 0600) instead of stdout")

    p_red = sub.add_parser("redeem", help="Redeem a bundle from another controller (toggles start OFF)")
    p_red.add_argument("--my-base-url", required=True, help="This controller's address as the peer will reach it")
    p_red.add_argument("--bundle", default="-", help="Bundle file, or - for stdin")
    p_red.add_argument("--name", default="")

    p_tog = sub.add_parser("toggle", help="Enable or disable send/receive mirroring for a peer")
    p_tog.add_argument("peer_did")
    p_tog.add_argument("--send", choices=("on", "off"), default=None)
    p_tog.add_argument("--receive", choices=("on", "off"), default=None)

    p_un = sub.add_parser("unlink", help="Remove a link and its mirrored notifications")
    p_un.add_argument("peer_did")

    sub.add_parser("flush", help="Flush queued outbox notifications immediately")

    args = parser.parse_args(argv)
    base = _base_url(args)
    root = f"{base}/api/settings/device-link"

    if args.cmd == "identity":
        out = _req("GET", f"{root}/identity")
    elif args.cmd == "peers":
        out = _req("GET", f"{root}/peers")
    elif args.cmd == "offer":
        out = _req("POST", f"{root}/bundles", {"base_url": args.base_url})
        if args.out:
            fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(out["bundle"], fh)
            out = {"ok": True, "written": args.out, "expires_in_secs": out.get("expires_in_secs")}
    elif args.cmd == "redeem":
        raw = sys.stdin.read() if args.bundle == "-" else Path(args.bundle).read_text(encoding="utf-8")
        out = _req("POST", f"{root}/peers", {"bundle": json.loads(raw), "my_base_url": args.my_base_url, "name": args.name})
    elif args.cmd == "toggle":
        patch: dict[str, object] = {}
        if args.send is not None:
            patch["send_enabled"] = args.send == "on"
        if args.receive is not None:
            patch["receive_enabled"] = args.receive == "on"
        out = _req("PATCH", f"{root}/peers/{args.peer_did}", patch)
    elif args.cmd == "unlink":
        out = _req("DELETE", f"{root}/peers/{args.peer_did}")
    else:
        out = _req("POST", f"{root}/flush")

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
