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
                          now: float, requester_ip: str = "") -> tuple[str | None, list[str]]:
        """``(request_id, replaced_decision_ids)``. It takes the place of the open
        requests for *machine* from the same address, in one write, so two asks
        leave one. ``(None, [])``: too many are open, and nothing was touched."""
        request_id = uuid.uuid4().hex
        same = "status = 'pending' AND owner_id = ? AND machine = ? AND requester_ip = ?"
        which = (owner_id, machine, requester_ip)

        async def work():
            await self._db.execute(
                "DELETE FROM coding_live_requests WHERE expires_at <= ?", (now - 86400,))
            open_ = await self._all(
                "SELECT COUNT(*) FROM coding_live_requests "
                f"WHERE status = 'pending' AND expires_at > ? AND NOT ({same})", (now, *which))
            if open_[0][0] >= MAX_OPEN:
                return None, []
            replaced = await self._all(
                f"SELECT decision_id FROM coding_live_requests WHERE {same}", which)
            await self._db.execute(
                f"UPDATE coding_live_requests SET status = 'replaced' WHERE {same}", which)
            await self._db.execute(
                "INSERT INTO coding_live_requests (request_id, machine, secret_sha256, "
                "owner_id, requester_ip, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                (request_id, machine, secret_sha256, owner_id, requester_ip, now + LIFETIME))
            return request_id, [r[0] for r in replaced if r[0]]

        return await self._write(work, what="collector request")

    async def set_request_decision(self, request_id: str, decision_id: str) -> bool:
        """False when the request is no longer waiting for an answer. The card
        is noted all the same, so that it can still be ended."""
        async def work():
            await self._db.execute(
                "UPDATE coding_live_requests SET decision_id = ? WHERE request_id = ?",
                (decision_id, request_id))
            return bool(await self._all(
                "SELECT 1 FROM coding_live_requests "
                "WHERE request_id = ? AND status = 'pending'", (request_id,)))

        return await self._write(work, what="collector request card")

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
                             now: float) -> tuple[str, list[str]]:
        """``(machine, replaced_decision_ids)``, the machine "" when there was
        nothing left to answer. An Allow replaces every other open or allowed
        request for that machine in the same write: one Allow per name."""
        async def work():
            cur = await self._db.execute(
                "UPDATE coding_live_requests SET status = ?, expires_at = ? "
                "WHERE request_id = ? AND owner_id = ? AND status = 'pending' AND expires_at > ?",
                ("accepted" if allow else "denied", now + LIFETIME, request_id, owner_id, now))
            if not cur.rowcount:
                return "", []
            machine = (await self._all(
                "SELECT machine FROM coding_live_requests WHERE request_id = ?",
                (request_id,)))[0][0]
            if not allow:
                return machine, []
            others = ("owner_id = ? AND machine = ? AND request_id != ? "
                      "AND status IN ('pending', 'accepted')")
            which = (owner_id, machine, request_id)
            rows = await self._all(
                f"SELECT decision_id FROM coding_live_requests WHERE {others}", which)
            await self._db.execute(
                f"UPDATE coding_live_requests SET status = 'replaced' WHERE {others}", which)
            return machine, [r[0] for r in rows if r[0]]

        return await self._write(work, what="answer collector request")

    async def allowed_requests(self, owner_id: str, now: float) -> list[dict]:
        """Allowed and not yet collected, shaped like a collector's line. The
        caller holds the store's lock."""
        rows = await self._all(
            "SELECT request_id, machine, expires_at FROM coding_live_requests "
            "WHERE owner_id = ? AND status = 'accepted' AND expires_at > ? ORDER BY machine",
            (owner_id, now))
        return [{"collector_id": rid, "machine": machine, "status": "allowed",
                 "created_at": datetime.fromtimestamp(expires - LIFETIME, UTC).isoformat(),
                 "last_seen_at": None} for rid, machine, expires in rows]

    async def cancel_requests(self, owner_id: str, target: str,
                              answered: list[str] | None = None) -> bool:
        """Remove *target* in one write: an allowed, uncollected request, or a
        collector together with what is allowed for its machine. False when
        there was nothing to take back."""
        async def work():
            name = await self._all(
                "SELECT machine FROM coding_live_requests "
                "WHERE owner_id = ? AND request_id = ? AND status = 'accepted' "
                "UNION ALL SELECT machine FROM coding_live_collectors "
                "WHERE user_id = ? AND collector_id = ?",
                (owner_id, target, owner_id, target))
            if not name:
                return False
            machine = name[0][0]
            # Answered and still to be told (or unreadable): taken back with the
            # rest, as replaced, so that the sweep ends a card still open.
            late = 0
            for request_id in answered or []:
                cur = await self._db.execute(
                    "UPDATE coding_live_requests SET status = 'replaced' WHERE request_id = ? "
                    "AND owner_id = ? AND machine = ? AND status = 'pending'",
                    (request_id, owner_id, machine))
                late += cur.rowcount
            cur = await self._db.execute(
                "UPDATE coding_live_requests SET status = 'denied' "
                "WHERE owner_id = ? AND request_id = ? AND status = 'accepted'",
                (owner_id, target))
            if cur.rowcount:
                return True
            await self._db.execute(
                "UPDATE coding_live_requests SET status = 'denied' "
                "WHERE owner_id = ? AND status = 'accepted' AND machine = ?",
                (owner_id, machine))
            if not await self._revoke_in_write(owner_id, target):
                return late > 0
            # Removed by its owner, not replaced: another machine that gets the name later is not it.
            await self._db.execute(
                "DELETE FROM coding_live_agent_links WHERE user_id = ? AND machine = ?",
                (owner_id, machine))
            return True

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

    async def unanswered_requests(self) -> list[tuple[str, str, str, float]]:
        """Still pending: ``(request_id, owner_id, decision_id, expires_at)``."""
        rows = await self._read(
            "SELECT request_id, owner_id, decision_id, expires_at "
            "FROM coding_live_requests WHERE status = 'pending'")
        return [tuple(r) for r in rows]

    async def replaced_requests(self) -> list[tuple[str, str]]:
        """Replaced and their card not yet known to have ended:
        ``(request_id, decision_id)``."""
        rows = await self._read(
            "SELECT request_id, decision_id FROM coding_live_requests "
            "WHERE status = 'replaced' AND decision_id != ''")
        return [(r[0], r[1]) for r in rows]

    async def replaced_without_card(self) -> list[tuple[str, float]]:
        """Replaced with no card noted: ``(request_id, expires_at)``."""
        rows = await self._read(
            "SELECT request_id, expires_at FROM coding_live_requests "
            "WHERE status = 'replaced' AND decision_id = ''")
        return [(r[0], r[1]) for r in rows]

    async def card_ended(self, decision_id: str) -> None:
        async def work():
            await self._db.execute(
                "UPDATE coding_live_requests SET decision_id = '' "
                "WHERE decision_id = ? AND status = 'replaced'", (decision_id,))

        await self._write(work, what="collector request card ended")
