"""Human assertions for the A2A bus: bus id lookup, minting and the handle form.

A human assertion is a short-lived registry JWT proving "this human, at a
keyboard, spoke to this bus". It is minted ONLY for a human session (never an
agent, device or local token), carries ``sub = "human:<user_id>"``, an integer
``exp`` at most ``MAX_TTL_SECONDS`` after ``iat``, and ``aud`` = the configured
bus id. The bus ``from`` for a human post is the same ``human:<user_id>``
string, so ``from == sub`` holds by construction.
"""
from __future__ import annotations

import os
import time
from typing import Optional

HUMAN_PREFIX = "human:"
# Hard ceiling the bus enforces (exp - iat <= 900); we mint 600 and clients
# refresh at 2/3 of the life.
MAX_TTL_SECONDS = 900
ASSERTION_TTL_SECONDS = 600


def human_handle(user_id: str) -> str:
    """The bus handle (and assertion ``sub``) for a human user id."""
    return f"{HUMAN_PREFIX}{user_id}"


def configured_bus_id(config) -> Optional[str]:
    """Logical bus id from env ``TAOS_A2A_BUS_ID`` or config ``a2a.bus_id``.

    A fixed name, never derived from the host. ``None`` when unset or blank.
    """
    env = os.environ.get("TAOS_A2A_BUS_ID", "").strip()
    if env:
        return env
    a2a = getattr(config, "a2a", None)
    if isinstance(a2a, dict):
        value = a2a.get("bus_id")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def mint_human_assertion(user_id: str, private_key_pem: bytes, bus_id: str) -> str:
    """Mint a human assertion for *user_id* addressed to *bus_id*."""
    from tinyagentos.agent_registry_store import mint_registry_token

    if not bus_id:
        raise ValueError("bus id required")
    iat = int(time.time())
    return mint_registry_token(
        human_handle(user_id),
        private_key_pem,
        principal_type="human",
        iat=iat,
        exp=iat + ASSERTION_TTL_SECONDS,
        aud=bus_id,
    )


def user_id_from_claims(payload: dict, bus_id: Optional[str]) -> Optional[str]:
    """Return the user id a verified human-token payload speaks for, or None.

    Fails closed: needs the ``human:`` sub form, an integer ``exp`` within the
    cap of an integer ``iat``, and ``aud`` equal to the configured bus id.
    Legacy assertions (bare user id, no exp, no aud) are refused.
    """
    sub, iat, exp, aud = (payload.get(k) for k in ("sub", "iat", "exp", "aud"))
    if not bus_id or aud != bus_id:
        return None
    if not isinstance(sub, str) or not sub.startswith(HUMAN_PREFIX):
        return None
    if any(isinstance(v, bool) or not isinstance(v, int) for v in (iat, exp)):
        return None
    if exp - iat > MAX_TTL_SECONDS:
        return None
    return sub[len(HUMAN_PREFIX):] or None
