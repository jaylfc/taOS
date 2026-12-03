#!/usr/bin/env python3
"""taOS agent token renewer (runs inside the agent container, stdlib only).

A deployed agent holds a registry token that expires (30 days).  This process
keeps the token fresh without anyone restarting the agent:

  * the token lives in a file (default /root/.taos/agent_token, mode 0600);
    the TAOS_AGENT_TOKEN environment variable is only the first-start seed
  * once half of the token's life has passed it calls
    POST <controller>/api/agents/registry/refresh-token with the current
    token, and replaces the file atomically (temp file + rename), so a reader
    sees the old token or the new one, never half of one
  * a token that has already lapsed is still presented (the controller accepts
    it for a grace period); a refusal leaves the file untouched and is
    recorded in the status file, never turned into a deletion
  * the old token stays valid until its own expiry, so a process still holding
    it keeps working

Anything that uses the token must READ THE FILE when it needs the token (or at
least when it gets a 401), not once at start: an environment variable cannot be
changed in a running process.

Status (what an agent or an operator can read): <token file>.status, JSON with
expires_at, renewed_at, checked_at and last_error.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

TTL_SECONDS = 30 * 24 * 3600
DEFAULT_TOKEN_FILE = "/root/.taos/agent_token"
CHECK_SECONDS = 3600


def decode_claims(token: str) -> dict:
    """Payload of a JWT, WITHOUT verifying it (the controller verifies)."""
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise ValueError("not a token")
    seg = parts[1] + "=" * (-len(parts[1]) % 4)
    claims = json.loads(base64.urlsafe_b64decode(seg))
    if not isinstance(claims, dict):
        raise ValueError("not a token")
    return claims


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def issue_and_expiry(claims: dict) -> tuple[float, float]:
    """(iat, exp).  A token with no exp counts as expiring a lifetime after iat."""
    iat = _num(claims.get("iat"))
    if iat is None:
        raise ValueError("token has no issue time")
    exp = _num(claims.get("exp"))
    return iat, (iat + TTL_SECONDS if exp is None else exp)


def is_due(claims: dict, now: float) -> bool:
    """True once half of the token's life has passed (or it has lapsed)."""
    iat, exp = issue_and_expiry(claims)
    return now >= iat + (exp - iat) / 2


def write_atomic(path: str, text: str) -> None:
    """Replace *path* with *text*, mode 0600, so readers never see a partial file."""
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".agent_token.", dir=directory)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        dfd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass


def _post_refresh(url: str, token: str, timeout: float = 30.0) -> dict:
    req = urllib.request.Request(
        url.rstrip("/") + "/api/agents/registry/refresh-token",
        data=b"",
        method="POST",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (controller URL)
        return json.loads(resp.read().decode("utf-8"))


def _write_status(token_path: str, **fields) -> None:
    path = token_path + ".status"
    try:
        try:
            with open(path, encoding="utf-8") as fh:
                current = json.load(fh)
            if not isinstance(current, dict):
                current = {}
        except (OSError, ValueError):
            current = {}
        current.update(fields)
        write_atomic(path, json.dumps(current, sort_keys=True))
    except OSError:
        pass


def read_token(token_path: str, env=None) -> str:
    """The token to use: the file, else (first start) the env seed, written out."""
    env = os.environ if env is None else env
    try:
        with open(token_path, encoding="utf-8") as fh:
            tok = fh.read().strip()
        if tok:
            return tok
    except OSError:
        pass
    seed = (env.get("TAOS_AGENT_TOKEN") or "").strip()
    if seed:
        write_atomic(token_path, seed)
    return seed


def renew_once(token_path: str, controller_url: str, *, now=None, post=_post_refresh, env=None) -> str:
    """One check.  Returns "none", "ok" (not due), "renewed" or "error"."""
    now = time.time() if now is None else now
    token = read_token(token_path, env)
    if not token:
        _write_status(token_path, checked_at=int(now), last_error="no token")
        return "none"
    try:
        claims = decode_claims(token)
        iat, exp = issue_and_expiry(claims)
    except ValueError as exc:
        _write_status(token_path, checked_at=int(now), last_error=f"unreadable token: {exc}")
        return "error"
    _write_status(token_path, checked_at=int(now), expires_at=int(exp))
    if not is_due(claims, now):
        return "ok"
    try:
        answer = post(controller_url, token)
        fresh = answer["token"]
        fresh_exp = int(answer["expires_at"])
        decode_claims(fresh)
    except urllib.error.HTTPError as exc:
        _write_status(token_path, last_error=f"refresh refused: HTTP {exc.code}")
        return "error"
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as exc:
        _write_status(token_path, last_error=f"refresh failed: {type(exc).__name__}")
        return "error"
    write_atomic(token_path, fresh)
    _write_status(token_path, expires_at=fresh_exp, renewed_at=int(now), last_error="")
    return "renewed"


def main() -> int:
    token_path = os.environ.get("TAOS_AGENT_TOKEN_FILE", DEFAULT_TOKEN_FILE)
    url = os.environ.get("TAOS_BRIDGE_URL", "")
    every = int(os.environ.get("TAOS_AGENT_TOKEN_CHECK_SECONDS", str(CHECK_SECONDS)))
    if not url:
        print("TAOS_BRIDGE_URL is not set; nothing to renew against", file=sys.stderr)
        return 2
    while True:
        try:
            renew_once(token_path, url)
        except Exception as exc:  # never let one bad pass end the loop
            print(f"token renewal pass failed: {type(exc).__name__}", file=sys.stderr)
        time.sleep(every)


if __name__ == "__main__":
    sys.exit(main())
