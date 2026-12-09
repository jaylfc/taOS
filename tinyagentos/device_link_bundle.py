"""Link bundles: how two controllers become paired without typed secrets.

Flow (the person moves one bundle from device A to device B):

1. A signed-in owner on A asks for a bundle. A stores the hash of a random
   single-use bootstrap token (10 minute life) and returns a bundle signed by
   A's own key: ``{origin_did, pubkey_pem, base_url, bootstrap_token, expires_at}``.
2. A signed-in owner on B redeems it. B checks the signature and that the
   device id is derived from the key, generates its own inbound bearer token
   and sends it to A, signed by B's key, together with the bootstrap token.
3. A burns the bootstrap token, checks the same key binding for B, stores B
   with its own freshly generated inbound token and answers with it.
   Both ends then hold the other's key as bound at link time.

A re-link never replaces a stored key or token: the old link must be removed
first. Nothing here ever reflects a peer's response body back to a caller.
"""
from __future__ import annotations

import secrets
import time
from typing import Any

import httpx

DOMAIN_LINK_BUNDLE = "taos-device-link-bundle-v1"
DOMAIN_LINK_REDEEM = "taos-device-link-link-redeem-v1"
REDEEM_PATH = "/api/device-link/v1/link/redeem"
BOOTSTRAP_TTL_SECS = 600
TOKEN_MIN_LEN = 32

BOOTSTRAP_DDL = """
CREATE TABLE IF NOT EXISTS device_link_bootstraps (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    used_at INTEGER
);
"""


class LinkError(Exception):
    """A refused link step with a fixed, safe code (never a peer's text)."""

    def __init__(self, status_code: int, code: str) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code


async def create_bundle(store, user_id: str, base_url: str) -> dict[str, Any]:
    from tinyagentos.device_link import _hash_token
    from tinyagentos.device_link_policy import validate_peer_base_url

    try:
        base = validate_peer_base_url(base_url)
    except ValueError as exc:
        raise LinkError(422, "invalid_base_url") from exc
    store._ensure_keys()
    token = secrets.token_urlsafe(TOKEN_MIN_LEN)
    now = int(time.time())
    await store._db.execute("DELETE FROM device_link_bootstraps WHERE expires_at < ?", (now - 3600,))
    await store._db.execute(
        "INSERT INTO device_link_bootstraps (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (_hash_token(token), user_id, now, now + BOOTSTRAP_TTL_SECS),
    )
    await store._db.commit()
    return store.sign_envelope(
        domain=DOMAIN_LINK_BUNDLE,
        recipient_did="any",
        payload={
            "origin_did": store.device_id,
            "pubkey_pem": store.pubkey_pem,
            "base_url": base,
            "bootstrap_token": token,
            "expires_at": now + BOOTSTRAP_TTL_SECS,
        },
    )


def _check_key_binding(did: str, pubkey_pem: str):
    """Return the public key when *did* is derived from it, else raise."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    from tinyagentos.device_link import _derive_device_id

    try:
        pub = serialization.load_pem_public_key(pubkey_pem.encode("ascii"))
    except (ValueError, TypeError, UnicodeEncodeError) as exc:
        raise LinkError(422, "invalid_key") from exc
    if not isinstance(pub, Ed25519PublicKey):
        raise LinkError(422, "invalid_key")
    if _derive_device_id(pub) != did:
        raise LinkError(403, "device_id_key_mismatch")
    return pub


def verify_bundle(bundle: Any, *, self_did: str) -> dict[str, Any]:
    """Validate a bundle's signature, key binding, expiry and address."""
    from tinyagentos.device_link import ENVELOPE_ALG, ENVELOPE_VERSION, verify_envelope_signature
    from tinyagentos.device_link_policy import validate_peer_base_url

    if not isinstance(bundle, dict) or not isinstance(bundle.get("payload"), dict):
        raise LinkError(422, "invalid_bundle")
    p = bundle["payload"]
    if bundle.get("ver") != ENVELOPE_VERSION or bundle.get("alg") != ENVELOPE_ALG:
        raise LinkError(400, "unsupported_alg_or_version")
    if bundle.get("domain") != DOMAIN_LINK_BUNDLE:
        raise LinkError(403, "wrong_domain")
    origin_did, pem, token = p.get("origin_did"), p.get("pubkey_pem"), p.get("bootstrap_token")
    if not all(isinstance(x, str) for x in (origin_did, pem, token)) or len(token) < TOKEN_MIN_LEN:
        raise LinkError(422, "invalid_bundle")
    if bundle.get("sender_did") != origin_did:
        raise LinkError(403, "sender_mismatch")
    _check_key_binding(origin_did, pem)
    if not verify_envelope_signature(bundle, pem):
        raise LinkError(403, "invalid_bundle_signature")
    exp = p.get("expires_at")
    if isinstance(exp, bool) or not isinstance(exp, int) or exp <= time.time():
        raise LinkError(403, "bundle_expired")
    if origin_did == self_did:
        raise LinkError(409, "cannot_link_to_self")
    try:
        p = dict(p, base_url=validate_peer_base_url(str(p.get("base_url") or "")))
    except ValueError as exc:
        raise LinkError(422, "invalid_base_url") from exc
    return p


async def redeem_outbound(store, user_id: str, bundle: Any, my_base_url: str, name: str = "") -> dict[str, Any]:
    """Run on the redeeming device: verify, call the origin once, store the link."""
    from tinyagentos.device_link import PeerLinkError
    from tinyagentos.device_link_policy import validate_peer_base_url

    store._ensure_keys()
    p = verify_bundle(bundle, self_did=store.device_id)
    try:
        mine = validate_peer_base_url(my_base_url)
    except ValueError as exc:
        raise LinkError(422, "invalid_base_url") from exc
    if await store.get_peer(p["origin_did"]) is not None:
        raise LinkError(409, "already_linked")
    my_inbound = secrets.token_urlsafe(TOKEN_MIN_LEN)
    env = store.sign_envelope(
        domain=DOMAIN_LINK_REDEEM,
        recipient_did=p["origin_did"],
        payload={
            "bootstrap_token": p["bootstrap_token"],
            "pubkey_pem": store.pubkey_pem,
            "base_url": mine,
            "name": (name or "").strip()[:128],
            "inbound_token": my_inbound,
        },
    )
    own_client = store._http_client is None
    client = store._http_client or httpx.AsyncClient(timeout=10.0)
    try:
        resp = await client.post(p["base_url"] + REDEEM_PATH, json=env)
        body = resp.json() if resp.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        raise LinkError(502, "origin_unreachable")
    finally:
        if own_client:
            await client.aclose()
    if resp.status_code != 200:
        raise LinkError(409 if resp.status_code in (403, 409) else 502, "origin_refused")
    their_token = body.get("inbound_token") if isinstance(body, dict) else None
    if not isinstance(their_token, str) or len(their_token) < TOKEN_MIN_LEN:
        raise LinkError(502, "origin_refused")
    try:
        return await store.add_peer(
            peer_did=p["origin_did"], name=(name or "").strip(), base_url=p["base_url"],
            local_user_id=user_id, inbound_token=my_inbound, outbound_token=their_token,
            pubkey_pem=p["pubkey_pem"],
        )
    except PeerLinkError as exc:
        raise LinkError(exc.status_code, exc.code) from exc


async def redeem_inbound(store, envelope: Any) -> dict[str, Any]:
    """Run on the offering device: burn the bootstrap token, store the redeemer."""
    from tinyagentos.device_link import (
        CLOCK_SKEW_SECS,
        ENVELOPE_ALG,
        ENVELOPE_VERSION,
        PeerLinkError,
        _hash_token,
        verify_envelope_signature,
    )
    from tinyagentos.device_link_policy import validate_peer_base_url

    store._ensure_keys()
    if not isinstance(envelope, dict) or not isinstance(envelope.get("payload"), dict):
        raise LinkError(400, "invalid_payload")
    p = envelope["payload"]
    if envelope.get("ver") != ENVELOPE_VERSION or envelope.get("alg") != ENVELOPE_ALG:
        raise LinkError(400, "unsupported_alg_or_version")
    if envelope.get("domain") != DOMAIN_LINK_REDEEM:
        raise LinkError(403, "wrong_domain")
    if envelope.get("recipient_did") != store.device_id:
        raise LinkError(403, "wrong_recipient")
    sender, pem, token, theirs = (
        envelope.get("sender_did"), p.get("pubkey_pem"), p.get("bootstrap_token"), p.get("inbound_token"),
    )
    if not all(isinstance(x, str) for x in (sender, pem, token, theirs)) or len(theirs) < TOKEN_MIN_LEN:
        raise LinkError(400, "invalid_payload")
    ts = envelope.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)) or abs(time.time() - float(ts)) > CLOCK_SKEW_SECS:
        raise LinkError(403, "stale_timestamp")
    nonce = envelope.get("nonce")
    if not isinstance(nonce, str) or not (8 <= len(nonce) <= 128):
        raise LinkError(400, "invalid_nonce")
    if sender == store.device_id:
        raise LinkError(409, "cannot_link_to_self")
    _check_key_binding(sender, pem)
    if not verify_envelope_signature(envelope, pem):
        raise LinkError(401, "invalid_signature")
    try:
        base = validate_peer_base_url(str(p.get("base_url") or ""))
    except ValueError as exc:
        raise LinkError(422, "invalid_base_url") from exc
    if await store.get_peer(sender) is not None:
        raise LinkError(409, "already_linked")
    now = int(time.time())
    cur = await store._db.execute(
        "UPDATE device_link_bootstraps SET used_at = ? WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
        (now, _hash_token(token), now),
    )
    await store._db.commit()
    if cur.rowcount != 1:
        raise LinkError(403, "invalid_bootstrap_token")
    async with store._db.execute(
        "SELECT user_id FROM device_link_bootstraps WHERE token_hash = ?", (_hash_token(token),)
    ) as c2:
        row = await c2.fetchone()
    my_inbound = secrets.token_urlsafe(TOKEN_MIN_LEN)
    try:
        await store.add_peer(
            peer_did=sender, name=str(p.get("name") or ""), base_url=base,
            local_user_id=row["user_id"], inbound_token=my_inbound, outbound_token=theirs,
            pubkey_pem=pem,
        )
    except PeerLinkError as exc:
        raise LinkError(exc.status_code, exc.code) from exc
    return {"ok": True, "origin_did": store.device_id, "inbound_token": my_inbound}
