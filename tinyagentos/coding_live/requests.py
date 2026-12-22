"""A collector's request to be allowed. Only the hash of the collector's own
secret is kept, and no credential exists until the collector comes for it."""
from __future__ import annotations

import hashlib
import hmac
import uuid

LIFETIME = 600  # seconds to be answered, and then to be collected
MAX_OPEN = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS coding_live_requests (
    request_id TEXT PRIMARY KEY,
    machine TEXT NOT NULL,
    secret_sha256 TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    expires_at REAL NOT NULL
);
"""


class CollectorRequests:
    """Mixed into CodingLiveStore."""

    async def add_request(self, owner_id: str, machine: str, secret_sha256: str,
                          now: float) -> str | None:
        """None when too many are open."""
        request_id = uuid.uuid4().hex

        async def work():
            await self._db.execute(
                "DELETE FROM coding_live_requests WHERE expires_at <= ?", (now - 86400,))
            open_ = await self._all(
                "SELECT COUNT(*) FROM coding_live_requests "
                "WHERE status = 'pending' AND expires_at > ?", (now,))
            if open_[0][0] >= MAX_OPEN:
                return None
            await self._db.execute(
                "INSERT INTO coding_live_requests "
                "(request_id, machine, secret_sha256, owner_id, expires_at) VALUES (?, ?, ?, ?, ?)",
                (request_id, machine, secret_sha256, owner_id, now + LIFETIME))
            return request_id

        return await self._write(work, what="collector request")

    async def answer_request(self, request_id: str, owner_id: str, allow: bool,
                             now: float) -> bool:
        async def work():
            cur = await self._db.execute(
                "UPDATE coding_live_requests SET status = ?, expires_at = ? "
                "WHERE request_id = ? AND owner_id = ? AND status = 'pending' AND expires_at > ?",
                ("accepted" if allow else "denied", now + LIFETIME, request_id, owner_id, now))
            return cur.rowcount > 0

        return await self._write(work, what="answer collector request")

    async def read_request(self, request_id: str, secret: str, now: float) -> dict | None:
        """The request, for whoever holds its secret."""
        rows = await self._read(
            "SELECT machine, secret_sha256, owner_id, status, expires_at "
            "FROM coding_live_requests WHERE request_id = ?", (request_id,))
        if not rows:
            return None
        machine, hashed, owner_id, status, expires_at = rows[0]
        if not hmac.compare_digest(hashlib.sha256(secret.encode()).hexdigest(), hashed):
            return None
        if expires_at <= now and status in ("pending", "accepted"):
            status = "expired"
        return {"machine": machine, "owner_id": owner_id, "status": status}

    async def claim_request(self, request_id: str) -> bool:
        """True for exactly one caller of an accepted request."""
        async def work():
            cur = await self._db.execute(
                "UPDATE coding_live_requests SET status = 'collected' "
                "WHERE request_id = ? AND status = 'accepted'", (request_id,))
            return cur.rowcount > 0

        return await self._write(work, what="claim collector request")
