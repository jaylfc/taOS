"""``python -m tinyagentos.session_collector.ask --controller URL --credential-file PATH --machine NAME``

Asks the controller to take this machine's coding sessions, waits for the
owner's answer on their taOS, and keeps the credential (mode 600). Exit 0 when
allowed, 1 otherwise. The secret that collects it never leaves this process
except to the controller, in a header.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import secrets
from pathlib import Path

import httpx

from tinyagentos.session_collector.address import controller_address
from tinyagentos.session_collector.credential import read_credential, write_credential
from tinyagentos.session_collector.pinning import parse_fingerprint, pinned_context

_PATH = "/api/coding-sessions/collector/requests"
_DEVICE_PORT = 6974


def _was_pinned(path: Path) -> bool:
    try:
        return read_credential(path)[1] is not None
    except (SystemExit, OSError):  # none there yet, or not one of ours
        return False


async def ask(http: httpx.AsyncClient, controller: str, machine: str, credential_file: Path,
              sleep=asyncio.sleep, *, pinned: bool = True) -> int:
    """Without ``pinned`` the controller was known by a publicly signed
    certificate, a proxy's perhaps: only the credential is kept."""
    secret = secrets.token_urlsafe(32)
    try:
        made = await http.post(f"{controller}{_PATH}", json={
            "machine": machine,
            "poll_secret_sha256": hashlib.sha256(secret.encode()).hexdigest()})
    except httpx.HTTPError as exc:
        print(f"cannot reach the controller, nothing was sent: {exc}")
        return 1
    if made.status_code != 201:
        print(f"the controller refused the request: {made.status_code} {made.text[:200]}")
        return 1
    url = f"{controller}{_PATH}/{made.json()['request_id']}"
    print("asked. Answer the question on your taOS.", flush=True)
    for _ in range(made.json()["expires_in"] // 3 + 1):
        await sleep(3)
        try:
            r = await http.get(url, headers={"X-Taos-Poll-Secret": secret})
        except httpx.HTTPError:
            continue  # a controller that restarts
        if r.status_code != 200 or r.json()["status"] == "pending":
            continue
        body = r.json()
        if "credential" not in body:
            print("the credential was already collected or could not be made; run this again"
                  if body["status"] == "accepted" else f"not allowed ({body['status']})")
            return 1
        keep = (body["server_cert_fingerprint"], body["tls_port"]) if pinned else ()
        if not pinned and _was_pinned(credential_file):
            print("no certificate is pinned any more")
        write_credential(credential_file, body["credential"], *keep)
        print("allowed")
        return 0
    print("no answer in time")
    return 1


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="taos-session-collector-ask", description=__doc__)
    parser.add_argument("--controller", required=True)
    parser.add_argument("--credential-file", required=True, type=Path)
    parser.add_argument("--machine", required=True, help="the name the owner is shown")
    parser.add_argument("--fingerprint",
                        help="the controller certificate's SHA-256; without it only a "
                             "publicly signed certificate is accepted")
    args = parser.parse_args(argv)
    pin = parse_fingerprint(args.fingerprint) if args.fingerprint else None
    address = controller_address(args.controller, None, False, pinned=pin is not None,
                                 tls_port=_DEVICE_PORT if pin else None)

    async def run() -> int:
        async with httpx.AsyncClient(timeout=15.0, trust_env=False, follow_redirects=False,
                                     verify=pinned_context(pin) if pin else True) as http:
            return await ask(http, address(), args.machine, args.credential_file,
                             pinned=pin is not None)

    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()
