"""CLI for managing device-link controller peer links and mirroring toggles.

Usage:
  python -m tinyagentos.device_link_cli identity
  python -m tinyagentos.device_link_cli peers
  python -m tinyagentos.device_link_cli link --peer-did ... --base-url ... --pubkey-file ... --inbound-token ... --outbound-token ... [--name ...]
  python -m tinyagentos.device_link_cli toggle <peer_did> [--send on|off] [--receive on|off]
  python -m tinyagentos.device_link_cli unlink <peer_did>
  python -m tinyagentos.device_link_cli flush
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path


def _base_url(args: argparse.Namespace) -> str:
    return (args.api or os.environ.get("TAOS_API") or "http://127.0.0.1:6969").rstrip("/")


def _token(args: argparse.Namespace) -> str:
    tok = args.token or os.environ.get("TAOS_LOCAL_TOKEN") or os.environ.get("TAOS_TOKEN") or ""
    if not tok:
        p = Path(os.environ.get("TAOS_DATA_DIR", "/opt/tinyagentos/data")) / ".auth_local_token"
        if p.is_file():
            tok = p.read_text(encoding="utf-8").strip()
    return tok


def _req(method: str, url: str, token: str, body: dict | None = None) -> dict:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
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
    parser.add_argument("--token", default="", help="Admin or local bearer token")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("identity", help="Print local device_id and Ed25519 pubkey")
    sub.add_parser("peers", help="List paired controllers")

    p_link = sub.add_parser("link", help="Add or update a paired controller (opt-in defaults OFF)")
    p_link.add_argument("--peer-did", required=True)
    p_link.add_argument("--name", default="")
    p_link.add_argument("--base-url", required=True)
    p_link.add_argument("--pubkey-file", required=True)
    p_link.add_argument("--inbound-token", required=True)
    p_link.add_argument("--outbound-token", required=True)
    p_link.add_argument("--local-user-id", default=None)

    p_tog = sub.add_parser("toggle", help="Enable or disable send/receive mirroring for a peer")
    p_tog.add_argument("peer_did")
    p_tog.add_argument("--send", choices=("on", "off"), default=None)
    p_tog.add_argument("--receive", choices=("on", "off"), default=None)

    p_un = sub.add_parser("unlink", help="Remove a peer link and its mirrored notifications")
    p_un.add_argument("peer_did")

    sub.add_parser("flush", help="Flush queued outbox notifications immediately")

    args = parser.parse_args(argv)
    base = _base_url(args)
    tok = _token(args)

    if args.cmd == "identity":
        out = _req("GET", f"{base}/api/settings/device-link/identity", tok)
    elif args.cmd == "peers":
        out = _req("GET", f"{base}/api/settings/device-link/peers", tok)
    elif args.cmd == "link":
        pubkey = Path(args.pubkey_file).read_text(encoding="utf-8")
        out = _req(
            "POST",
            f"{base}/api/settings/device-link/peers",
            tok,
            {
                "peer_did": args.peer_did,
                "name": args.name,
                "base_url": args.base_url,
                "pubkey_pem": pubkey,
                "inbound_token": args.inbound_token,
                "outbound_token": args.outbound_token,
                "local_user_id": args.local_user_id,
            },
        )
    elif args.cmd == "toggle":
        patch: dict[str, object] = {}
        if args.send is not None:
            patch["send_enabled"] = args.send == "on"
        if args.receive is not None:
            patch["receive_enabled"] = args.receive == "on"
        out = _req("PATCH", f"{base}/api/settings/device-link/peers/{args.peer_did}", tok, patch)
    elif args.cmd == "unlink":
        out = _req("DELETE", f"{base}/api/settings/device-link/peers/{args.peer_did}", tok)
    else:
        out = _req("POST", f"{base}/api/settings/device-link/flush", tok)

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
