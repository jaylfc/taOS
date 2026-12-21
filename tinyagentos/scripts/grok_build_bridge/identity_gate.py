"""Resolve the agent's bus identity and run the #4705 approval gate.

The bridge must not connect to taOS before the owner approves the agent's
bus scopes. This module resolves the identity the deployer injected
(``TAOS_AGENT_TOKEN``; canonical id = its ``sub`` claim, or
``TAOS_AGENT_CANONICAL_ID`` when set), persists it 0600 through the
identity token store, and blocks on the bus gate until the owner approves.
While pending, denied or credential-less the gate writes its status file
and this returns False: the caller stays offline.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
from pathlib import Path

try:  # container: PYTHONPATH=/opt/taos puts kilo_identity beside kilo_bridge
    from kilo_identity.bus_gate import BusGate, GateStop
    from kilo_identity.token_store import load_token
except ImportError:  # repo checkout: fall back to the source tree layout
    from tinyagentos.scripts.kilo_identity.bus_gate import BusGate, GateStop
    from tinyagentos.scripts.kilo_identity.token_store import load_token

#: Where the gate's status file and the 0600 bus.token live (the credentials
#: doc pins the status file to /root/.config/taos/kilo-identity.json).
STATE_DIR = Path("/root/.config/taos")

TOKEN_ENV = "TAOS_AGENT_TOKEN"
CANONICAL_ENV = "TAOS_AGENT_CANONICAL_ID"


def canonical_id_from_token(token: str) -> str:
    """The ``sub`` claim of a compact JWT, or '' when it is not a JWT."""
    parts = token.split(".")
    if len(parts) != 3:
        return ""
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (ValueError, TypeError, binascii.Error):
        return ""
    sub = claims.get("sub") if isinstance(claims, dict) else None
    return sub if isinstance(sub, str) else ""


def resolve_identity(env: dict[str, str] | None = None) -> tuple[str, str]:
    """(token, canonical_id) from *env*; both '' when none was injected."""
    env = os.environ if env is None else env
    token = (env.get(TOKEN_ENV) or "").strip()
    cid = (env.get(CANONICAL_ENV) or "").strip() or canonical_id_from_token(token)
    return token, cid


def offline_status_line(state_dir: Path | None = None) -> str:
    """One journal-ready line describing the gate's status file, or ''."""
    path = (STATE_DIR if state_dir is None else Path(state_dir)) / "kilo-identity.json"
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return f"bus gate not approved; staying offline (status file {path})"
    return (f"bus gate {body.get('state', '?')}; staying offline: "
            f"{body.get('message', '')} (status file {path})")


async def wait_for_bus_approval(
    *,
    bridge_url: str,
    state_dir: Path | None = None,
    env: dict[str, str] | None = None,
    http=None,
    sleep=None,
) -> bool:
    """Block until the owner approves the agent's bus scopes.

    Returns False while the gate is pending, denied or credential-less (the
    caller must stay offline; the gate's status file says why). A GateStop
    from an injected sleep also returns False instead of propagating.
    """
    state_dir = STATE_DIR if state_dir is None else Path(state_dir)
    # The stored 0600 bus.token wins (a restart must not re-file); the
    # deploy-time env token is persisted there on the first run. The
    # canonical id is derived from the token the gate ACTUALLY authenticates
    # with, so a rotated file token can never file under a mismatched id.
    token = load_token(state_dir, env)
    source = os.environ if env is None else env
    cid = (source.get(CANONICAL_ENV) or "").strip() or canonical_id_from_token(token)
    overrides = {}
    if http is not None:
        overrides["http"] = http
    if sleep is not None:
        overrides["sleep"] = sleep
    gate = BusGate(**{"base_url": bridge_url, "canonical_id": cid,
                      "state_dir": state_dir, "token": token, **overrides})
    try:
        return await asyncio.to_thread(gate.wait_for_approval)
    except GateStop:
        return False