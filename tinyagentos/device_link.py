"""Device-link core: controller-to-controller peer links, signed envelopes, and outbox.

Connects a person's own controllers (e.g. Orange Pi, desktop, phone) directly
without routing payloads through taos.my. Every wire request carries:
  - Authorization: Bearer <paired peer token>
  - Signed JSON envelope with ver, alg, domain, sender_did, ts, nonce, payload, sig

Security invariants:
  - Per-endpoint domain separators stop cross-endpoint signature replay.
  - Failed signatures are refused, rate-limited, and logged, NEVER auto-revoking
    a paired device (prevents unauthenticated DoS revocation).
  - Both send and receive opt-in toggles default OFF on link creation.
  - Nonces are persisted per peer (10-minute TTL) to block replays across restarts.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from pathlib import Path
from typing import Any

import aiosqlite
import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from tinyagentos.device_link_bundle import BOOTSTRAP_DDL
from tinyagentos.device_link_policy import FailureWindow, validate_peer_base_url
from tinyagentos.rate_limit import MovingWindowLimiter

logger = logging.getLogger(__name__)

ENVELOPE_VERSION = 1
ENVELOPE_ALG = "ed25519"

DOMAIN_NOTIFICATIONS = "taos-device-link-notifications-v1"
DOMAIN_NOTIFICATIONS_STATE = "taos-device-link-notifications-state-v1"
DOMAIN_DECISION_ANSWER = "taos-device-link-decision-answer-v1"

DEFAULT_EXCLUDED_SOURCES = ["taos:system", "taos:tasks"]
OUTBOX_MAX_PER_PEER = 200
OUTBOX_TTL_SECS = 24 * 3600
OUTBOX_BATCH_SIZE = 20
OUTBOX_DEBOUNCE_SECS = 2.0
NONCE_TTL_SECS = 600
CLOCK_SKEW_SECS = 60


class DeviceLinkAuthError(Exception):
    """Structured refusal raised during inbound device-link verification."""

    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail


class PeerLinkError(Exception):
    """A refused link change with a fixed, safe code."""

    def __init__(self, status_code: int, code: str) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code


def verify_envelope_signature(envelope: dict[str, Any], pubkey_pem: str) -> bool:
    """True only when ``envelope['sig']`` verifies under an Ed25519 *pubkey_pem*."""
    sig = envelope.get("sig")
    if not isinstance(sig, str) or not sig:
        return False
    try:
        pub = serialization.load_pem_public_key(pubkey_pem.encode("ascii"))
        if not isinstance(pub, Ed25519PublicKey):
            return False
        pub.verify(_b64u_decode(sig), _canonical_bytes(envelope))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _canonical_bytes(envelope: dict[str, Any]) -> bytes:
    body = {k: v for k, v in envelope.items() if k != "sig"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * ((4 - len(text) % 4) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _derive_device_id(pubkey: Ed25519PublicKey) -> str:
    raw = pubkey.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return "dl-" + hashlib.sha256(raw).hexdigest()[:16]


def load_or_create_keypair(key_path: Path) -> tuple[Ed25519PrivateKey, str, str]:
    """Load or atomically create a persistent 0600 Ed25519 signing keypair."""
    key_path.parent.mkdir(parents=True, exist_ok=True)
    priv: Ed25519PrivateKey | None = None
    if not key_path.exists():
        candidate = Ed25519PrivateKey.generate()
        pem = candidate.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        try:
            fd = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                os.write(fd, pem)
                os.fsync(fd)
            finally:
                os.close(fd)
            priv = candidate
        except FileExistsError:
            priv = None

    if priv is None:
        pem = key_path.read_bytes()
        loaded = serialization.load_pem_private_key(pem, password=None)
        if not isinstance(loaded, Ed25519PrivateKey):
            raise ValueError("device_link_key.pem is not an Ed25519 key")
        priv = loaded

    pub = priv.public_key()
    pub_pem = pub.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    return priv, pub_pem, _derive_device_id(pub)


class DeviceLinkStore:
    """SQLite-backed peer links, durable outbox, nonce store, and sender."""

    def __init__(self, data_dir: Path, *, debounce_secs: float = OUTBOX_DEBOUNCE_SECS) -> None:
        self.data_dir = Path(data_dir)
        self.db_path = self.data_dir / "device_link.db"
        self.key_path = self.data_dir / "device_link_key.pem"
        self._debounce_secs = debounce_secs
        self._db: aiosqlite.Connection | None = None
        self._priv: Ed25519PrivateKey | None = None
        self.pubkey_pem: str = ""
        self.device_id: str = ""
        self._http_client: httpx.AsyncClient | None = None
        self._flush_lock = asyncio.Lock()
        self._debounce_task: asyncio.Task | None = None
        self._bad_sig_limiter = MovingWindowLimiter(30, 60.0)
        self.wire_failures = FailureWindow(30, 60.0)
        self._answer_limiter = MovingWindowLimiter(10, 60.0)

    def _ensure_keys(self) -> None:
        if self._priv is None:
            self._priv, self.pubkey_pem, self.device_id = load_or_create_keypair(self.key_path)

    def set_http_client(self, client: httpx.AsyncClient | None) -> None:
        self._http_client = client

    async def init(self) -> None:
        self._ensure_keys()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        # The link database holds bearer tokens: create it private to this user.
        os.close(os.open(str(self.db_path), os.O_RDWR | os.O_CREAT, 0o600))
        os.chmod(self.db_path, 0o600)
        self._db = await aiosqlite.connect(str(self.db_path))
        self._db.row_factory = aiosqlite.Row
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS device_link_peers (
                peer_did TEXT PRIMARY KEY,
                name TEXT NOT NULL DEFAULT '',
                base_url TEXT NOT NULL,
                local_user_id TEXT NOT NULL,
                inbound_token_hash TEXT NOT NULL,
                outbound_token TEXT NOT NULL,
                pubkey_pem TEXT NOT NULL,
                send_enabled INTEGER NOT NULL DEFAULT 0,
                receive_enabled INTEGER NOT NULL DEFAULT 0,
                excluded_sources TEXT NOT NULL DEFAULT '["taos:system","taos:tasks"]',
                status TEXT NOT NULL DEFAULT 'active',
                created_at INTEGER NOT NULL,
                revoked_at INTEGER,
                last_lock_session_id INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_dl_peers_token
                ON device_link_peers(inbound_token_hash);

            CREATE TABLE IF NOT EXISTS device_link_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                peer_did TEXT NOT NULL,
                kind TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                next_retry_at INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_dl_outbox_peer
                ON device_link_outbox(peer_did, id);

            CREATE TABLE IF NOT EXISTS device_link_nonces (
                peer_did TEXT NOT NULL,
                nonce TEXT NOT NULL,
                seen_at INTEGER NOT NULL,
                PRIMARY KEY (peer_did, nonce)
            );
            CREATE INDEX IF NOT EXISTS idx_dl_nonces_seen
                ON device_link_nonces(seen_at);

            CREATE TABLE IF NOT EXISTS device_link_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                answering_did TEXT NOT NULL,
                origin_id TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT '',
                outcome TEXT NOT NULL,
                refusal_code TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_dl_audit_ts
                ON device_link_audit(ts DESC);
            """
            + BOOTSTRAP_DDL
        )
        # Guarded migration for databases created before Card B added last_lock_session_id.
        peer_cols = {
            r[1]
            for r in await (await self._db.execute("PRAGMA table_info(device_link_peers)")).fetchall()
        }
        if "last_lock_session_id" not in peer_cols:
            await self._db.execute(
                "ALTER TABLE device_link_peers ADD COLUMN last_lock_session_id INTEGER NOT NULL DEFAULT 0"
            )
        await self._db.commit()
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(self.db_path) + suffix)
            if sidecar.exists():
                os.chmod(sidecar, 0o600)

    async def close(self) -> None:
        if self._debounce_task is not None and not self._debounce_task.done():
            self._debounce_task.cancel()
            try:
                await self._debounce_task
            except asyncio.CancelledError:
                pass
            self._debounce_task = None
        if self._db is not None:
            await self._db.close()
            self._db = None

    def identity(self) -> dict[str, Any]:
        self._ensure_keys()
        return {
            "ver": ENVELOPE_VERSION,
            "alg": ENVELOPE_ALG,
            "device_id": self.device_id,
            "pubkey_pem": self.pubkey_pem,
        }

    def sign_envelope(
        self,
        *,
        domain: str,
        payload: dict[str, Any],
        recipient_did: str,
        ts: int | None = None,
        nonce: str | None = None,
    ) -> dict[str, Any]:
        """Sign an envelope for exactly one recipient (named inside the signed bytes)."""
        self._ensure_keys()
        assert self._priv is not None
        env: dict[str, Any] = {
            "ver": ENVELOPE_VERSION,
            "alg": ENVELOPE_ALG,
            "domain": domain,
            "sender_did": self.device_id,
            "recipient_did": recipient_did,
            "ts": int(time.time()) if ts is None else int(ts),
            "nonce": nonce or secrets.token_hex(16),
            "payload": payload,
        }
        sig_bytes = self._priv.sign(_canonical_bytes(env))
        env["sig"] = _b64u_encode(sig_bytes)
        return env

    @staticmethod
    def _public_peer(row: aiosqlite.Row) -> dict[str, Any]:
        try:
            excluded = json.loads(row["excluded_sources"] or "[]")
        except (ValueError, TypeError):
            excluded = list(DEFAULT_EXCLUDED_SOURCES)
        return {
            "peer_did": row["peer_did"],
            "name": row["name"],
            "base_url": row["base_url"],
            "local_user_id": row["local_user_id"],
            "pubkey_pem": row["pubkey_pem"],
            "send_enabled": bool(row["send_enabled"]),
            "receive_enabled": bool(row["receive_enabled"]),
            "excluded_sources": excluded,
            "status": row["status"],
            "created_at": row["created_at"],
            "revoked_at": row["revoked_at"],
            "last_lock_session_id": int(row["last_lock_session_id"] or 0),
        }

    async def list_peers(self, *, local_user_id: str | None = None, active_only: bool = False) -> list[dict[str, Any]]:
        assert self._db is not None
        clauses: list[str] = []
        params: list[Any] = []
        if local_user_id is not None:
            clauses.append("local_user_id = ?")
            params.append(local_user_id)
        if active_only:
            clauses.append("status = 'active'")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        async with self._db.execute(
            f"SELECT * FROM device_link_peers {where} ORDER BY created_at ASC",
            params,
        ) as cur:
            rows = await cur.fetchall()
        return [self._public_peer(r) for r in rows]

    async def get_peer(self, peer_did: str) -> dict[str, Any] | None:
        assert self._db is not None
        async with self._db.execute(
            "SELECT * FROM device_link_peers WHERE peer_did = ?",
            (peer_did,),
        ) as cur:
            row = await cur.fetchone()
        return self._public_peer(row) if row else None

    async def _get_peer_raw(self, peer_did: str) -> aiosqlite.Row | None:
        assert self._db is not None
        async with self._db.execute(
            "SELECT * FROM device_link_peers WHERE peer_did = ?",
            (peer_did,),
        ) as cur:
            return await cur.fetchone()

    async def add_peer(
        self,
        *,
        peer_did: str,
        name: str,
        base_url: str,
        local_user_id: str,
        inbound_token: str,
        outbound_token: str,
        pubkey_pem: str,
        excluded_sources: list[str] | None = None,
    ) -> dict[str, Any]:
        """Store a new link. Never replaces an existing one (unlink first)."""
        assert self._db is not None
        self._ensure_keys()
        pid = peer_did.strip()
        try:
            pub = serialization.load_pem_public_key(pubkey_pem.encode("ascii"))
        except (ValueError, TypeError, UnicodeEncodeError):
            raise PeerLinkError(422, "invalid_key")
        if not isinstance(pub, Ed25519PublicKey):
            raise PeerLinkError(422, "invalid_key")
        if _derive_device_id(pub) != pid:
            raise PeerLinkError(403, "device_id_key_mismatch")
        if pid == self.device_id:
            raise PeerLinkError(409, "cannot_link_to_self")
        try:
            cleaned_url = validate_peer_base_url(base_url)
        except ValueError:
            raise PeerLinkError(422, "invalid_base_url")
        if len(inbound_token) < 32 or len(outbound_token) < 32:
            raise PeerLinkError(422, "weak_token")
        if await self._get_peer_raw(pid) is not None:
            raise PeerLinkError(409, "already_linked")
        excl = DEFAULT_EXCLUDED_SOURCES if excluded_sources is None else list(excluded_sources)
        await self._db.execute(
            """
            INSERT INTO device_link_peers (
                peer_did, name, base_url, local_user_id, inbound_token_hash,
                outbound_token, pubkey_pem, send_enabled, receive_enabled,
                excluded_sources, status, created_at, revoked_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, 'active', ?, NULL)
            """,
            (
                pid,
                name.strip()[:128],
                cleaned_url,
                local_user_id,
                _hash_token(inbound_token),
                outbound_token,
                pubkey_pem.strip() + "\n",
                json.dumps(excl),
                int(time.time()),
            ),
        )
        await self._db.commit()
        peer = await self.get_peer(pid)
        assert peer is not None
        return peer

    async def update_peer(
        self,
        peer_did: str,
        *,
        name: str | None = None,
        send_enabled: bool | None = None,
        receive_enabled: bool | None = None,
        excluded_sources: list[str] | None = None,
    ) -> dict[str, Any] | None:
        assert self._db is not None
        existing = await self._get_peer_raw(peer_did)
        if existing is None:
            return None
        updates: list[str] = []
        params: list[Any] = []
        if name is not None:
            updates.append("name = ?")
            params.append(name.strip())
        if send_enabled is not None:
            updates.append("send_enabled = ?")
            params.append(1 if send_enabled else 0)
        if receive_enabled is not None:
            updates.append("receive_enabled = ?")
            params.append(1 if receive_enabled else 0)
        if excluded_sources is not None:
            updates.append("excluded_sources = ?")
            params.append(json.dumps(list(excluded_sources)))
        if updates:
            params.append(peer_did)
            await self._db.execute(
                f"UPDATE device_link_peers SET {', '.join(updates)} WHERE peer_did = ?",
                params,
            )
            await self._db.commit()
        return await self.get_peer(peer_did)

    async def revoke_peer(self, peer_did: str) -> bool:
        """Explicitly revoke a peer and drop its pending outbox rows."""
        assert self._db is not None
        now = int(time.time())
        cur = await self._db.execute(
            "UPDATE device_link_peers SET status = 'revoked', send_enabled = 0, receive_enabled = 0, revoked_at = ? WHERE peer_did = ?",
            (now, peer_did),
        )
        await self._db.execute("DELETE FROM device_link_outbox WHERE peer_did = ?", (peer_did,))
        await self._db.commit()
        return cur.rowcount > 0

    async def remove_peer(self, peer_did: str) -> bool:
        """Delete a peer link and drop its pending outbox rows."""
        assert self._db is not None
        await self._db.execute("DELETE FROM device_link_outbox WHERE peer_did = ?", (peer_did,))
        await self._db.execute("DELETE FROM device_link_nonces WHERE peer_did = ?", (peer_did,))
        cur = await self._db.execute("DELETE FROM device_link_peers WHERE peer_did = ?", (peer_did,))
        await self._db.commit()
        return cur.rowcount > 0

    async def verify_inbound(
        self,
        *,
        auth_header: str,
        envelope: dict[str, Any],
        expected_domain: str,
        require_receive_opt_in: bool = True,
    ) -> dict[str, Any]:
        """Authenticate bearer token + Ed25519 signature + domain + ts + nonce.

        Returns the authenticated peer dict. Never revokes a peer on a failed
        signature (Review Change #1).
        """
        assert self._db is not None
        if not auth_header.lower().startswith("bearer "):
            raise DeviceLinkAuthError(401, "missing_bearer", "bearer token required")
        presented = auth_header[7:].strip()
        if not presented:
            raise DeviceLinkAuthError(401, "empty_bearer", "empty bearer token")

        presented_hash = _hash_token(presented)
        async with self._db.execute(
            "SELECT * FROM device_link_peers WHERE inbound_token_hash = ?",
            (presented_hash,),
        ) as cur:
            row = await cur.fetchone()
        if row is None or not hmac.compare_digest(row["inbound_token_hash"], presented_hash):
            raise DeviceLinkAuthError(401, "invalid_peer_token", "invalid peer token")

        peer = self._public_peer(row)
        peer_did = peer["peer_did"]

        if peer["status"] != "active":
            raise DeviceLinkAuthError(403, "peer_revoked", "peer device is revoked")

        if require_receive_opt_in and not peer["receive_enabled"]:
            raise DeviceLinkAuthError(403, "not_opted_in", "notification mirroring is disabled for this peer")

        if not isinstance(envelope, dict):
            raise DeviceLinkAuthError(400, "malformed_envelope", "envelope must be a JSON object")

        if envelope.get("ver") != ENVELOPE_VERSION or envelope.get("alg") != ENVELOPE_ALG:
            raise DeviceLinkAuthError(400, "unsupported_alg_or_version", "unsupported envelope version or algorithm")

        if envelope.get("domain") != expected_domain:
            raise DeviceLinkAuthError(403, "wrong_domain", "envelope domain mismatch")

        if envelope.get("sender_did") != peer_did:
            raise DeviceLinkAuthError(403, "sender_mismatch", "sender_did does not match paired peer")

        self._ensure_keys()
        if envelope.get("recipient_did") != self.device_id:
            raise DeviceLinkAuthError(403, "wrong_recipient", "envelope is addressed to another controller")

        ts = envelope.get("ts")
        if isinstance(ts, bool) or not isinstance(ts, (int, float)) or abs(time.time() - float(ts)) > CLOCK_SKEW_SECS:
            raise DeviceLinkAuthError(403, "stale_timestamp", "envelope timestamp outside allowed window")

        nonce = envelope.get("nonce")
        if not isinstance(nonce, str) or not (8 <= len(nonce) <= 128):
            raise DeviceLinkAuthError(400, "invalid_nonce", "missing or invalid nonce")

        sig_text = envelope.get("sig")
        if not isinstance(sig_text, str) or not sig_text:
            raise DeviceLinkAuthError(401, "missing_signature", "missing signature")

        # Verify Ed25519 signature BEFORE burning nonce so unauthenticated noise
        # cannot consume nonces or revoke the peer.
        if not verify_envelope_signature(envelope, peer["pubkey_pem"]):
            if not self._bad_sig_limiter.check(peer_did):
                raise DeviceLinkAuthError(429, "signature_rate_limited", "too many invalid signatures")
            logger.warning("device_link: invalid signature from peer %s (not revoking)", peer_did)
            raise DeviceLinkAuthError(401, "invalid_signature", "invalid envelope signature")

        # Record nonce durably (10-minute TTL).
        now = int(time.time())
        await self._db.execute(
            "DELETE FROM device_link_nonces WHERE seen_at < ?",
            (now - NONCE_TTL_SECS,),
        )
        try:
            await self._db.execute(
                "INSERT INTO device_link_nonces (peer_did, nonce, seen_at) VALUES (?, ?, ?)",
                (peer_did, nonce, now),
            )
            await self._db.commit()
        except aiosqlite.IntegrityError:
            raise DeviceLinkAuthError(409, "replayed_nonce", "envelope nonce already used")

        return peer

    async def _enqueue(self, peer_did: str, kind: str, payload: dict[str, Any]) -> None:
        assert self._db is not None
        now = int(time.time())
        # Prune expired outbox items (>24h)
        await self._db.execute(
            "DELETE FROM device_link_outbox WHERE peer_did = ? AND created_at < ?",
            (peer_did, now - OUTBOX_TTL_SECS),
        )
        await self._db.execute(
            "INSERT INTO device_link_outbox (peer_did, kind, payload_json, created_at) VALUES (?, ?, ?, ?)",
            (peer_did, kind, json.dumps(payload, separators=(",", ":")), now),
        )
        # Enforce cap of 200 items per peer (drop oldest).
        await self._db.execute(
            """
            DELETE FROM device_link_outbox
            WHERE peer_did = ? AND id NOT IN (
                SELECT id FROM device_link_outbox WHERE peer_did = ? ORDER BY id DESC LIMIT ?
            )
            """,
            (peer_did, peer_did, OUTBOX_MAX_PER_PEER),
        )
        await self._db.commit()

    def _schedule_flush(self, *, delay_secs: float | None = None) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._debounce_task is not None and not self._debounce_task.done():
            return

        wait = self._debounce_secs if delay_secs is None else delay_secs

        async def _delayed() -> None:
            backoff = wait
            try:
                while True:
                    await asyncio.sleep(backoff)
                    res = await self.flush_now()
                    if res.get("failed", 0) <= 0:
                        break
                    backoff = min(max(backoff * 2.0, 5.0), 60.0)
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.warning("device_link: background outbox flush failed", exc_info=True)

        self._debounce_task = loop.create_task(_delayed())

    async def record_audit(
        self,
        *,
        answering_did: str,
        origin_id: str,
        kind: str = "",
        outcome: str,
        refusal_code: str | None = None,
    ) -> None:
        """Append one audit row for a decision answer attempt.

        Append-only by design; NEVER stores the answer text.
        """
        if self._db is None:
            return
        await self._db.execute(
            """
            INSERT INTO device_link_audit (ts, answering_did, origin_id, kind, outcome, refusal_code)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                int(time.time()),
                str(answering_did or "unknown")[:128],
                str(origin_id or "")[:128],
                str(kind or "")[:64],
                str(outcome)[:32],
                str(refusal_code)[:64] if refusal_code else None,
            ),
        )
        await self._db.commit()

    async def list_audit(self, *, limit: int = 100) -> list[dict[str, Any]]:
        assert self._db is not None
        capped = max(1, min(int(limit), 500))
        async with self._db.execute(
            "SELECT id, ts, answering_did, origin_id, kind, outcome, refusal_code "
            "FROM device_link_audit ORDER BY id DESC LIMIT ?",
            (capped,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            {
                "id": int(r["id"]),
                "ts": int(r["ts"]),
                "answering_did": r["answering_did"],
                "origin_id": r["origin_id"],
                "kind": r["kind"],
                "outcome": r["outcome"],
                "refusal_code": r["refusal_code"],
            }
            for r in rows
        ]

    def check_answer_rate_limit(self, peer_did: str) -> bool:
        """Enforce 10 decision answer attempts per minute per answering device."""
        return self._answer_limiter.check(peer_did)

    async def check_lock_gate(
        self,
        peer_did: str,
        *,
        unlocked: Any,
        lock_session_id: Any,
        unlocked_at_ts: Any,
    ) -> int:
        """Verify answering device is unlocked with fresh timestamp and non-decreasing lock_session_id."""
        if unlocked is not True:
            raise DeviceLinkAuthError(403, "device_locked", "answering device is locked")
        if isinstance(lock_session_id, bool) or not isinstance(lock_session_id, int) or lock_session_id < 1:
            raise DeviceLinkAuthError(403, "device_locked", "invalid lock_session_id")
        if isinstance(unlocked_at_ts, bool) or not isinstance(unlocked_at_ts, (int, float)):
            raise DeviceLinkAuthError(403, "stale_lock_state", "missing or invalid unlocked_at_ts")
        if abs(time.time() - float(unlocked_at_ts)) > CLOCK_SKEW_SECS:
            raise DeviceLinkAuthError(403, "stale_lock_state", "lock state timestamp is stale")
        peer = await self.get_peer(peer_did)
        if peer is None:
            raise DeviceLinkAuthError(401, "invalid_peer_token", "unknown peer")
        last_sid = int(peer.get("last_lock_session_id") or 0)
        if lock_session_id < last_sid:
            raise DeviceLinkAuthError(
                403,
                "stale_lock_session",
                "lock_session_id regressed behind last accepted session",
            )
        return lock_session_id

    async def advance_lock_session_id(self, peer_did: str, lock_session_id: int) -> None:
        """Persist monotonic lock_session_id for *peer_did* after an accepted answer."""
        assert self._db is not None
        await self._db.execute(
            "UPDATE device_link_peers SET last_lock_session_id = MAX(last_lock_session_id, ?) WHERE peer_did = ?",
            (int(lock_session_id), peer_did),
        )
        await self._db.commit()

    async def enqueue_decision_mirror(self, decision: dict[str, Any]) -> int:
        """Queue a pending decision as a decision.mirror notification for opted-in peers."""
        if self._db is None or not isinstance(decision, dict):
            return 0
        self._ensure_keys()
        dec_id = str(decision.get("id") or "")
        if not dec_id:
            return 0
        user_id = decision.get("user_id") or None
        meta = decision.get("metadata") if isinstance(decision.get("metadata"), dict) else {}
        decision_kind = str(meta.get("kind") or "")
        priority = str(decision.get("priority") or "normal")
        question = str(decision.get("question") or "")
        from_agent = str(decision.get("from_agent") or "")
        options = decision.get("options") if isinstance(decision.get("options"), list) else []
        peers = await self.list_peers(active_only=True)
        queued = 0
        item = {
            "origin_id": f"decision:{dec_id}",
            "title": "Decision needed",
            "message": f"{from_agent or 'Agent'} needs a decision: {question[:120]}",
            "level": "warning" if priority == "blocking" else "info",
            "source": "decisions",
            "data": {
                "kind": "decision.mirror",
                "decision_id": dec_id,
                "origin_did": self.device_id,
                "origin_id": dec_id,
                "decision_type": str(decision.get("type") or ""),
                "question": question,
                "options": options,
                "priority": priority,
                "decision_kind": decision_kind,
                "deadline": decision.get("deadline"),
                "from_agent": from_agent,
            },
            "timestamp": int(decision.get("created_at") or time.time()),
        }
        for p in peers:
            if not p["send_enabled"]:
                continue
            if user_id is not None and p["local_user_id"] != user_id:
                continue
            if "decisions" in (p.get("excluded_sources") or []):
                continue
            await self._enqueue(p["peer_did"], "notification", item)
            queued += 1
        if queued:
            self._schedule_flush()
        return queued

    async def forward_decision_answer(
        self,
        *,
        origin_did: str,
        origin_id: str,
        answer: Any,
        unlocked: bool,
        lock_session_id: int,
        unlocked_at_ts: int,
        other_value: str | None = None,
        note: str | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Sign and forward a decision answer from this controller to *origin_did*."""
        assert self._db is not None
        self._ensure_keys()
        prow = await self._get_peer_raw(origin_did)
        if prow is None or prow["status"] != "active":
            raise DeviceLinkAuthError(404, "unknown_origin_peer", "origin controller is not linked or is revoked")
        payload: dict[str, Any] = {
            "origin_did": origin_did,
            "origin_id": str(origin_id),
            "answering_did": self.device_id,
            "answer": answer,
            "unlocked": bool(unlocked),
            "lock_session_id": int(lock_session_id),
            "unlocked_at_ts": int(unlocked_at_ts),
        }
        if other_value is not None:
            payload["other_value"] = other_value
        if note is not None:
            payload["note"] = note
        env = self.sign_envelope(domain=DOMAIN_DECISION_ANSWER, payload=payload)
        own_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(timeout=10.0)
        try:
            resp = await client.post(
                f"{prow['base_url']}/api/device-link/v1/decisions/answer",
                headers={"Authorization": f"Bearer {prow['outbound_token']}"},
                json=env,
            )
            try:
                body = resp.json()
            except Exception:
                body = {"error": "invalid_origin_response"}
            return resp.status_code, body
        except httpx.HTTPError as exc:
            return 502, {"error": "origin_unreachable", "detail": str(exc)}
        finally:
            if own_client:
                await client.aclose()

    async def enqueue_notification(self, row: dict[str, Any]) -> int:
        """Queue a locally created notification for every opted-in active peer."""
        if self._db is None:
            return 0
        source = str(row.get("source") or "system")
        if source.startswith("mirror:"):
            return 0
        # Decision rows are mirrored authoritatively via enqueue_decision_mirror
        # so both API-raised and server-raised gate decisions produce one
        # decision.mirror card per peer rather than a duplicate bell.
        data = row.get("data")
        if source == "decisions" and isinstance(data, dict) and data.get("decision_id"):
            return 0
        user_id = row.get("user_id")
        peers = await self.list_peers(active_only=True)
        queued = 0
        item = {
            "origin_id": str(row["id"]),
            "title": row.get("title", ""),
            "message": row.get("message", ""),
            "level": row.get("level", "info"),
            "source": source,
            "data": row.get("data"),
            "timestamp": int(row.get("timestamp") or time.time()),
        }
        for p in peers:
            if not p["send_enabled"]:
                continue
            if user_id is not None and p["local_user_id"] != user_id:
                continue
            if source in (p.get("excluded_sources") or []):
                continue
            await self._enqueue(p["peer_did"], "notification", item)
            queued += 1
        if queued:
            self._schedule_flush()
        return queued

    async def enqueue_state_sync(
        self,
        *,
        origin_did: str,
        origin_id: str,
        state: str,
        user_id: str | None = None,
        exclude_peer_did: str | None = None,
    ) -> int:
        """Queue a read/dismissed state update to the origin or fan out to other peers."""
        if self._db is None:
            return 0
        self._ensure_keys()
        payload = {"origin_did": origin_did, "origin_id": str(origin_id), "state": state}
        queued = 0
        if origin_did != self.device_id:
            # Receiver reporting dismiss/read back to origin.
            peer = await self.get_peer(origin_did)
            if peer and peer["status"] == "active" and peer["send_enabled"]:
                await self._enqueue(origin_did, "state", payload)
                queued = 1
        else:
            # Origin fanning out state to all OTHER active peers with send_enabled.
            for p in await self.list_peers(active_only=True):
                if p["peer_did"] == exclude_peer_did:
                    continue
                if not p["send_enabled"]:
                    continue
                if user_id is not None and p["local_user_id"] != user_id:
                    continue
                await self._enqueue(p["peer_did"], "state", payload)
                queued += 1
        if queued:
            self._schedule_flush()
        return queued

    async def flush_now(self, *, local_user_id: str | None = None) -> dict[str, int]:
        """Deliver queued outbox items to reachable peers immediately."""
        if self._db is None:
            return {"sent": 0, "failed": 0}
        async with self._flush_lock:
            sent = 0
            failed = 0
            now = int(time.time())
            await self._db.execute(
                "DELETE FROM device_link_outbox WHERE created_at < ?",
                (now - OUTBOX_TTL_SECS,),
            )
            await self._db.commit()

            async with self._db.execute(
                "SELECT * FROM device_link_peers WHERE status = 'active' AND send_enabled = 1"
            ) as cur:
                peer_rows = [
                    r for r in await cur.fetchall()
                    if local_user_id is None or r["local_user_id"] == local_user_id
                ]

            own_client = self._http_client is None
            client = self._http_client or httpx.AsyncClient(timeout=10.0)
            try:
                for prow in peer_rows:
                    peer_did = prow["peer_did"]
                    base_url = prow["base_url"]
                    outbound_token = prow["outbound_token"]

                    # 1. Flush notification batches (up to 20 per POST).
                    notif_failed = False
                    while True:
                        async with self._db.execute(
                            "SELECT id, payload_json FROM device_link_outbox WHERE peer_did = ? AND kind = 'notification' ORDER BY id ASC LIMIT ?",
                            (peer_did, OUTBOX_BATCH_SIZE),
                        ) as c2:
                            batch = await c2.fetchall()
                        if not batch:
                            break
                        ids = [r["id"] for r in batch]
                        items = [json.loads(r["payload_json"]) for r in batch]
                        env = self.sign_envelope(
                            domain=DOMAIN_NOTIFICATIONS,
                            payload={"origin_did": self.device_id, "items": items},
                            recipient_did=peer_did,
                        )
                        try:
                            resp = await client.post(
                                f"{base_url}/api/device-link/v1/notifications",
                                headers={"Authorization": f"Bearer {outbound_token}"},
                                json=env,
                            )
                            if 200 <= resp.status_code < 300:
                                ph = ",".join("?" * len(ids))
                                await self._db.execute(f"DELETE FROM device_link_outbox WHERE id IN ({ph})", ids)
                                await self._db.commit()
                                sent += len(ids)
                            else:
                                failed += len(ids)
                                notif_failed = True
                                break
                        except httpx.HTTPError:
                            failed += len(ids)
                            notif_failed = True
                            break

                    if notif_failed:
                        # Defer state updates until pending notifications have been delivered.
                        continue

                    # 2. Drain all queued state sync items in order.
                    state_failed = False
                    while not state_failed:
                        async with self._db.execute(
                            "SELECT id, payload_json FROM device_link_outbox WHERE peer_did = ? AND kind = 'state' ORDER BY id ASC LIMIT ?",
                            (peer_did, OUTBOX_BATCH_SIZE),
                        ) as c3:
                            state_rows = await c3.fetchall()
                        if not state_rows:
                            break
                        for srow in state_rows:
                            payload = json.loads(srow["payload_json"])
                            env = self.sign_envelope(
                                domain=DOMAIN_NOTIFICATIONS_STATE,
                                payload=payload,
                                recipient_did=peer_did,
                            )
                            try:
                                resp = await client.post(
                                    f"{base_url}/api/device-link/v1/notifications/state",
                                    headers={"Authorization": f"Bearer {outbound_token}"},
                                    json=env,
                                )
                                if 200 <= resp.status_code < 300:
                                    await self._db.execute("DELETE FROM device_link_outbox WHERE id = ?", (srow["id"],))
                                    await self._db.commit()
                                    sent += 1
                                else:
                                    failed += 1
                                    state_failed = True
                                    break
                            except httpx.HTTPError:
                                failed += 1
                                state_failed = True
                                break
            finally:
                if own_client:
                    await client.aclose()
            return {"sent": sent, "failed": failed}
