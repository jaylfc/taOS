"""Ask the controller whether it still accepts this machine's worker key."""
from __future__ import annotations

import json as _json
import os
import secrets
from pathlib import Path

from tinyagentos.worker.node_signin import REFUSAL_CODES, RELEASE_PATH
from tinyagentos.worker.pairing import key_path, sign_request_headers


async def probe_existing_key(
    client,
    controller_url: str,
    name: str,
    key: bytes,
) -> dict:
    """One signed request to decide if the hub still accepts *key*.

    Uses node-release for a uid that is not a real login account. This route
    does not create an approval question and does not change sessions when the
    uid is not linked. It does consume one nonce on the hub when the request
    is authenticated.
    """
    path = RELEASE_PATH
    body = _json.dumps({"local_uid": 0, "kind": "desktop", "nonce": secrets.token_hex(16)}).encode()
    headers = sign_request_headers(key, name, "POST", path, body)
    headers["content-type"] = "application/json"
    controller_url = controller_url.rstrip("/")
    try:
        resp = await client.post(f"{controller_url}{path}", content=body, headers=headers)
    except Exception as exc:
        return {"status": "unreachable", "error": f"hub not reachable: {exc}"}
    try:
        out = resp.json()
    except Exception:
        out = {}
    if not isinstance(out, dict):
        out = {}
    if resp.status_code == 401:
        code = out.get("code") or out.get("error")
        if code in REFUSAL_CODES:
            return {"status": "refused", "code": code}
        detail = out.get("error") or code or "remote_unavailable"
        return {"status": "clock_error", "error": str(detail)}
    if 200 <= resp.status_code < 300:
        return {"status": "accepted"}
    return {"status": "unreachable", "error": f"hub returned HTTP {resp.status_code}"}


def mark_key_accepted(state_dir: Path, print_fn=print) -> None:
    """Tell the running sign-in service that the hub accepts the key after all.

    It may hold this key as refused; the new time on the file makes it ask the
    hub again.
    """
    try:
        os.utime(key_path(Path(state_dir)))
    except OSError as exc:
        print_fn(f"The key file could not be marked as accepted ({exc}). "
                 "Restart taos-node-signin if apps still ask you to sign in.")
