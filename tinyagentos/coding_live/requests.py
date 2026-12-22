"""A collector's request to be allowed. Only the hash of the collector's own
secret is kept, and no credential exists until the collector comes for it."""
from __future__ import annotations

import hashlib
import hmac
import uuid
from datetime import UTC, datetime

LIFETIME = 600  # seconds to be answered, and then to be collected
MAX_OPEN = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS coding_live_requests (
    request_id TEXT PRIMARY KEY,
    machine TEXT NOT NULL,
    secret_sha256 TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    requester_ip TEXT NOT NULL DEFAULT '',
    decision_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    expires_at REAL NOT NULL
);
"""


class CollectorRequests:
    """Mixed into CodingLiveStore."""

    async def add_request(self, owner_id: str, machine: str, secret_sha256: str,
                          now: float, requester_ip: str = "") -> str | None:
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
                "INSERT INTO coding_live_requests (request_id, machine, secret_sha256, "
                "owner_id, requester_ip, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                (request_id, machine, secret_sha256, owner_id, requester_ip, now + LIFETIME))
            return request_id

        return await self._write(work, what="collector request")

    async def set_request_decision(self, request_id: str, decision_id: str) -> bool:
        """False when the request is no longer waiting for an answer."""
        async def work():
            cur = await self._db.execute(
                "UPDATE coding_live_requests SET decision_id = ? "
                "WHERE request_id = ? AND status = 'pending'", (decision_id, request_id))
            return cur.rowcount > 0

        return await self._write(work, what="collector request card")

    async def replace_requests(self, owner_id: str, machine: str,
                               requester_ip: str | None = None) -> list[str]:
        """End the open requests for *machine* (from one address, when given);
        returns their Decision ids."""
        where = "status = 'pending' AND owner_id = ? AND machine = ?"
        params: tuple = (owner_id, machine)
        if requester_ip is not None:
            where, params = where + " AND requester_ip = ?", (*params, requester_ip)

        async def work():
            rows = await self._all(
                f"SELECT decision_id FROM coding_live_requests WHERE {where}", params)
            await self._db.execute(
                f"UPDATE coding_live_requests SET status = 'replaced' WHERE {where}", params)
            return [r[0] for r in rows if r[0]]

        return await self._write(work, what="replace collector requests")

    async def due_requests(self, now: float) -> list[tuple[str, str, str]]:
        """What ran out: ``(request_id, owner_id, decision_id)`` of each."""
        rows = await self._read(
            "SELECT request_id, owner_id, decision_id FROM coding_live_requests "
            "WHERE status IN ('pending', 'accepted') AND expires_at <= ?", (now,))
        return [(r[0], r[1], r[2]) for r in rows]

    async def expire_request(self, request_id: str, now: float) -> None:
        async def work():
            await self._db.execute(
                "UPDATE coding_live_requests SET status = 'expired' WHERE request_id = ? "
                "AND status IN ('pending', 'accepted') AND expires_at <= ?", (request_id, now))

        await self._write(work, what="expire collector request")

    async def request_state(self, request_id: str, now: float) -> str:
        rows = await self._read(
            "SELECT status, expires_at FROM coding_live_requests WHERE request_id = ?",
            (request_id,))
        if not rows:
            return "expired"
        status, expires_at = rows[0]
        return "expired" if expires_at <= now and status in ("pending", "accepted") else status

    async def answer_request(self, request_id: str, owner_id: str, allow: bool,
                             now: float) -> str:
        """The machine's name, or "" when there was nothing left to answer."""
        async def work():
            cur = await self._db.execute(
                "UPDATE coding_live_requests SET status = ?, expires_at = ? "
                "WHERE request_id = ? AND owner_id = ? AND status = 'pending' AND expires_at > ?",
                ("accepted" if allow else "denied", now + LIFETIME, request_id, owner_id, now))
            if not cur.rowcount:
                return ""
            return (await self._all(
                "SELECT machine FROM coding_live_requests WHERE request_id = ?",
                (request_id,)))[0][0]

        return await self._write(work, what="answer collector request")

    async def allowed_requests(self, owner_id: str, now: float) -> list[dict]:
        """Allowed and not yet collected, shaped like a collector's line."""
        rows = await self._read(
            "SELECT request_id, machine, expires_at FROM coding_live_requests "
            "WHERE owner_id = ? AND status = 'accepted' AND expires_at > ? ORDER BY machine",
            (owner_id, now))
        return [{"collector_id": rid, "machine": machine, "status": "allowed",
                 "created_at": datetime.fromtimestamp(expires - LIFETIME, UTC).isoformat(),
                 "last_seen_at": None} for rid, machine, expires in rows]

    async def cancel_requests(self, owner_id: str, target: str) -> bool:
        """Take back what is allowed but not collected: the request *target*, or
        every one for the machine of the collector *target*. True when *target*
        was a request."""
        async def work():
            cur = await self._db.execute(
                "UPDATE coding_live_requests SET status = 'denied' "
                "WHERE owner_id = ? AND request_id = ? AND status = 'accepted'",
                (owner_id, target))
            if cur.rowcount:
                return True
            await self._db.execute(
                "UPDATE coding_live_requests SET status = 'denied' "
                "WHERE owner_id = ? AND status = 'accepted' AND machine IN "
                "(SELECT machine FROM coding_live_collectors "
                "WHERE collector_id = ? AND user_id = ?)", (owner_id, target, owner_id))
            return False

        return await self._write(work, what="cancel collector requests")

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

    async def unclaim_request(self, request_id: str) -> None:
        """No credential came of the claim: it can be collected again."""
        async def work():
            await self._db.execute(
                "UPDATE coding_live_requests SET status = 'accepted' "
                "WHERE request_id = ? AND status = 'collected'", (request_id,))

        await self._write(work, what="unclaim collector request")
