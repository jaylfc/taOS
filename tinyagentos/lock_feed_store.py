"""Lock-screen feed token store (tsk-iwcu2s).

Dedicated revocable read-only tokens for GET /api/cluster/lock-feed. Only a
SHA-256 hash of each token is stored; the plaintext is returned once at mint
time and never again. Revocation is a timestamp stamp, and resolution refuses
stamped rows, so revocation takes effect immediately.
"""
from __future__ import annotations

import hashlib
import secrets
import time
import uuid

from tinyagentos.base_store import BaseStore

#: Prefix that marks a lock-feed token. The lock-feed route (a credential-owned
#: exempt path) recognises this prefix and is the ONLY route that resolves a
#: lock_feed token; every other route never sees one and answers 401.
LOCK_FEED_TOKEN_PREFIX = "lft_"

TOKEN_TTL_SECS = 60 * 60 * 24 * 90  # 90 days; the owner can revoke at any time


def hash_lock_feed_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class LockFeedTokenStore(BaseStore):
    """Owner-scoped lock-feed tokens. Hash only, never plaintext."""

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS lock_feed_tokens (
        token_id TEXT PRIMARY KEY,
        token_hash TEXT NOT NULL UNIQUE,
        owner_user_id TEXT NOT NULL,
        label TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        last_used_at REAL,
        revoked_at REAL
    );
    CREATE INDEX IF NOT EXISTS idx_lock_feed_owner
        ON lock_feed_tokens(owner_user_id);
    """

    async def mint(self, *, owner_user_id: str, label: str = "") -> dict:
        """Create a token. Returns the public record plus the ONE-TIME plaintext."""
        assert self._db is not None
        token = LOCK_FEED_TOKEN_PREFIX + secrets.token_urlsafe(32)
        token_id = uuid.uuid4().hex
        now = time.time()
        await self._db.execute(
            "INSERT INTO lock_feed_tokens (token_id, token_hash, owner_user_id,"
            " label, created_at) VALUES (?, ?, ?, ?, ?)",
            (token_id, hash_lock_feed_token(token), owner_user_id, label, now),
        )
        await self._db.commit()
        record = await self.get(token_id)
        assert record is not None
        return {**record, "token": token}

    async def get(self, token_id: str) -> dict | None:
        assert self._db is not None
        cur = await self._db.execute(
            "SELECT token_id, owner_user_id, label, created_at, last_used_at,"
            " revoked_at FROM lock_feed_tokens WHERE token_id = ?",
            (token_id,),
        )
        row = await cur.fetchone()
        return _row(row) if row else None

    async def resolve(self, token: str) -> dict | None:
        """Resolve a plaintext token to its record, or None when unknown,
        revoked or expired. Stamps last_used_at on success. Never returns the
        hash or the plaintext."""
        assert self._db is not None
        cur = await self._db.execute(
            "SELECT token_id, owner_user_id, label, created_at, last_used_at,"
            " revoked_at FROM lock_feed_tokens WHERE token_hash = ?",
            (hash_lock_feed_token(token),),
        )
        row = await cur.fetchone()
        if row is None:
            return None
        record = _row(row)
        if record["revoked_at"] is not None:
            return None
        if record["created_at"] + TOKEN_TTL_SECS < time.time():
            return None
        now = time.time()
        await self._db.execute(
            "UPDATE lock_feed_tokens SET last_used_at = ? WHERE token_id = ?",
            (now, record["token_id"]),
        )
        await self._db.commit()
        record["last_used_at"] = now
        return record

    async def list_for_owner(self, owner_user_id: str) -> list[dict]:
        """The owner's live tokens (revoked rows dropped). Never the hash."""
        assert self._db is not None
        cur = await self._db.execute(
            "SELECT token_id, owner_user_id, label, created_at, last_used_at,"
            " revoked_at FROM lock_feed_tokens WHERE owner_user_id = ? "
            "AND revoked_at IS NULL ORDER BY created_at DESC",
            (owner_user_id,),
        )
        return [_row(r) for r in await cur.fetchall()]

    async def revoke(self, token_id: str, owner_user_id: str) -> bool:
        """Stamp revoked_at. Returns True when a live row was revoked. The row
        belongs to *owner_user_id*; another owner's id is not theirs to revoke."""
        assert self._db is not None
        cur = await self._db.execute(
            "UPDATE lock_feed_tokens SET revoked_at = ? WHERE token_id = ? "
            "AND owner_user_id = ? AND revoked_at IS NULL",
            (time.time(), token_id, owner_user_id),
        )
        await self._db.commit()
        return cur.rowcount > 0


def _row(row) -> dict:
    return {
        "token_id": row[0],
        "owner_user_id": row[1],
        "label": row[2],
        "created_at": row[3],
        "last_used_at": row[4],
        "revoked_at": row[5],
    }