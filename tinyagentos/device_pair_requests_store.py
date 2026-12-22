from __future__ import annotations

"""Store for device pairing (consent) requests.

Each record tracks one inbound pairing request from an external device/app.
Pending requests wait for the instance user to approve or deny (surfaced
through a device_pairing Decision). Accepted requests carry the minted
``device_id`` so the caller can poll and retrieve the issued device token.

The state machine is: pending -> accepted | denied | expired (terminal).
``set_decision`` is atomic -- it uses a conditional UPDATE that only matches
rows still in ``pending`` status, so two concurrent approve/deny calls cannot
both win a read-check-then-write race.

The ``verify_code`` is a human-comparison nonce (F3): it is persisted only so
the Decision text can display it for the approving user, and is NEVER returned
by ``get``/poll -- the route layer strips it. It is never server-checked and no
endpoint accepts it as input.

Concurrency scope: the pending-cap check-then-insert is serialized by an
in-process lock (``_create_lock``), which is sound because taOS serves from a
single process (``uvicorn.run`` with an app object -- no worker forking). If
multi-process serving is ever introduced, the cap check must move into a
single transactional INSERT ... WHERE (SELECT COUNT ...) statement.
"""

import asyncio
import hmac
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

import aiosqlite

from tinyagentos.base_store import BaseStore
from tinyagentos.device_pairing_qr import SCAN_MAX_FAILURES, exact_address

# Mirror the external-agent request cap (see routes/agent_auth_requests.py).
_PENDING_CAP = 5
# ~10 min expiry for a pending pairing request (F4).
_TTL_SECS = 600


SCHEMA = """
CREATE TABLE IF NOT EXISTS device_pair_requests (
    id              TEXT PRIMARY KEY,
    platform        TEXT NOT NULL,
    display_name    TEXT NOT NULL DEFAULT '',
    verify_code     TEXT NOT NULL,
    requester_ip    TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'pending',
    device_id       TEXT,
    token_claimed   INTEGER NOT NULL DEFAULT 0,
    created_ts      TEXT NOT NULL,
    expires_at_ts   TEXT NOT NULL,
    decided_ts      TEXT,
    decided_by      TEXT,
    poll_secret_sha256 TEXT NOT NULL DEFAULT '',
    dialog_user     TEXT NOT NULL DEFAULT '',
    pair_method     TEXT NOT NULL DEFAULT 'qr',
    mute_secs       INTEGER NOT NULL DEFAULT 600,
    scan_failures   INTEGER NOT NULL DEFAULT 0,
    scanned_ts      TEXT,
    cert_fingerprint TEXT NOT NULL DEFAULT '',
    decision_id     TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_pair_requests_status ON device_pair_requests(status);
CREATE INDEX IF NOT EXISTS idx_pair_requests_expires ON device_pair_requests(status, expires_at_ts);
"""

_VALID_DECISION_STATUSES = frozenset({"accepted", "denied", "expired"})

# Added after the table first shipped, in this order.
# After a Deny, the same address opens no dialog for this long; after the
# dialog was only closed, for much less.
_MUTE_SECS = 600
_CLOSE_MUTE_SECS = 60

# Columns the route is allowed to surface (verify_code is deliberately excluded
# from every read path other than the creation response -- see F3 / criterion 5).
_SAFE_COLS = (
    "id, platform, display_name, requester_ip, status, device_id, "
    "token_claimed, created_ts, expires_at_ts, decided_ts, decided_by, "
    "dialog_user, scan_failures, scanned_ts, cert_fingerprint, decision_id, "
    "pair_method, mute_secs"
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _is_expired(expires_at_ts: Optional[str], now: Optional[datetime] = None) -> bool:
    """True when the pending request's expiry has passed (F6: enforce at approve
    time, not only at poll). Returns False for records with no expiry."""
    if not expires_at_ts:
        return False
    try:
        exp = datetime.fromisoformat(expires_at_ts)
    except ValueError:
        return False
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    now = now or _now()
    return exp <= now


def _live_status(record: dict) -> str:
    """Resolve the status a reader sees: a pending request past its TTL is
    reported as 'expired' without mutating it (the decide-time path persists it)."""
    status = record.get("status")
    if status == "pending" and _is_expired(record.get("expires_at_ts")):
        return "expired"
    return status


def _repeatable(row) -> bool:
    """A right code may be said again: open or approved, and not past expiry."""
    return row["status"] in ("pending", "accepted") and not _is_expired(row["expires_at_ts"])


class DevicePairRequestsStore(BaseStore):
    """Persistent store for device pairing (consent) requests."""

    SCHEMA = SCHEMA

    def __init__(self, db_path):
        super().__init__(db_path)
        self._create_lock = asyncio.Lock()
        # The scan secret or PIN of each open request, in memory only: request
        # id to (code, when the request expires).
        self._codes: dict[str, tuple[str, str]] = {}

    def code_of(self, pair_request_id: str) -> str:
        """The code of a request that has not ended, or ``""``."""
        return self._codes.get(pair_request_id, ("", ""))[0]

    async def init(self) -> None:
        await super().init()
        if self._db is not None:
            self._db.row_factory = aiosqlite.Row

    async def _post_init(self) -> None:
        cur = await self._db.execute("PRAGMA table_info(device_pair_requests)")
        have = {row[1] for row in await cur.fetchall()}
        if "poll_secret_sha256" not in have:
            await self._db.execute(
                "ALTER TABLE device_pair_requests ADD COLUMN poll_secret_sha256 TEXT NOT NULL DEFAULT ''")
        if "dialog_user" not in have:
            await self._db.execute(
                "ALTER TABLE device_pair_requests ADD COLUMN dialog_user TEXT NOT NULL DEFAULT ''")
        if "pair_method" not in have:
            await self._db.execute(
                "ALTER TABLE device_pair_requests ADD COLUMN pair_method TEXT NOT NULL DEFAULT 'qr'")
        if "mute_secs" not in have:
            await self._db.execute(
                "ALTER TABLE device_pair_requests ADD COLUMN mute_secs INTEGER NOT NULL DEFAULT 600")
        if "scan_failures" not in have:
            await self._db.execute(
                "ALTER TABLE device_pair_requests ADD COLUMN scan_failures INTEGER NOT NULL DEFAULT 0")
        if "scanned_ts" not in have:
            await self._db.execute(
                "ALTER TABLE device_pair_requests ADD COLUMN scanned_ts TEXT")
        if "cert_fingerprint" not in have:
            await self._db.execute(
                "ALTER TABLE device_pair_requests ADD COLUMN cert_fingerprint TEXT NOT NULL DEFAULT ''")
        if "decision_id" not in have:
            await self._db.execute(
                "ALTER TABLE device_pair_requests ADD COLUMN decision_id TEXT NOT NULL DEFAULT ''")
        await self._db.commit()

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    async def create(
        self,
        *,
        platform: str,
        display_name: str = "",
        verify_code: str = "",
        requester_ip: str = "",
        poll_secret_sha256: str = "",
        dialog_user: str = "",
        scan_secret: str = "",
        cert_fingerprint: str = "",
        pair_method: str = "qr",
    ) -> dict:
        """Create a new pending pair request. Returns the stored record via
        ``get``, i.e. WITHOUT ``verify_code`` -- callers that need the code
        already hold it (they supplied it)."""
        if self._db is None:
            raise RuntimeError("DevicePairRequestsStore not initialised -- call init() first")

        pair_request_id = uuid.uuid4().hex
        now = _now()
        expires_at = _iso(now + timedelta(seconds=_TTL_SECS))

        await self._db.execute(
            """
            INSERT INTO device_pair_requests
                (id, platform, display_name, verify_code, requester_ip,
                 status, token_claimed, created_ts, expires_at_ts, poll_secret_sha256,
                 dialog_user, cert_fingerprint, pair_method)
            VALUES (?, ?, ?, ?, ?, 'pending', 0, ?, ?, ?, ?, ?, ?)
            """,
            (pair_request_id, platform, display_name, verify_code, requester_ip,
             _iso(now), expires_at, poll_secret_sha256,
             dialog_user, cert_fingerprint, pair_method),
        )
        await self._db.commit()
        self._codes = {k: v for k, v in self._codes.items() if v[1] > _iso(now)}
        if scan_secret:
            self._codes[pair_request_id] = (scan_secret, expires_at)
        return await self.get(pair_request_id)

    async def set_decision(
        self,
        pair_request_id: str,
        status: str,
        *,
        device_id: Optional[str] = None,
        decided_by: str,
    ) -> Optional[dict]:
        """Atomically transition a pending request to accepted / denied / expired.

        Returns the updated record on success, or ``None`` if the row was
        already decided (rowcount == 0 from the conditional UPDATE), or for an
        ``accepted`` of an embedded request that has not been scanned.
        Raises ``ValueError`` for an invalid target status.
        """
        if self._db is None:
            raise RuntimeError("DevicePairRequestsStore not initialised")
        if status not in _VALID_DECISION_STATUSES:
            raise ValueError(
                f"status must be one of {sorted(_VALID_DECISION_STATUSES)}, got {status!r}"
            )

        now_iso = _iso(_now())
        cur = await self._db.execute(
            """
            UPDATE device_pair_requests
               SET status       = ?,
                   device_id    = ?,
                   decided_ts   = ?,
                   decided_by   = ?
             WHERE id = ? AND status = 'pending'
               AND (? != 'accepted' OR platform != 'embedded' OR scanned_ts IS NOT NULL)
            """,
            (status, device_id if status == "accepted" else None,
             now_iso, decided_by, pair_request_id, status),
        )
        await self._db.commit()
        if cur.rowcount == 0:
            return None
        if status != "accepted":  # an approved device may still ask again
            self._codes.pop(pair_request_id, None)
        return await self.get(pair_request_id)

    async def set_decision_id(self, pair_request_id: str, decision_id: str) -> None:
        await self._db.execute(
            "UPDATE device_pair_requests SET decision_id = ? WHERE id = ?",
            (decision_id, pair_request_id))
        await self._db.commit()

    async def record_scan(self, pair_request_id: str, code: str) -> str:
        """Try a scan secret or PIN: ``"scanned"``, ``"repeat"``, ``"wrong"``
        or ``"locked"``. The code is accepted once; sending it again before the
        request expires, while it is open or approved, is a ``"repeat"`` that
        changes nothing, for a device that lost the answer. Wrong ones are
        counted up to the limit."""
        row = await self._scan_state(pair_request_id)
        if row is None:
            return "wrong"
        stored = self.code_of(pair_request_id)
        matches = bool(stored) and hmac.compare_digest(stored.encode(), code.encode())
        if matches and row["scanned_ts"]:
            return "repeat" if _repeatable(row) else "wrong"
        if row["scan_failures"] >= SCAN_MAX_FAILURES:
            return "locked"
        if not matches:
            await self._db.execute(
                "UPDATE device_pair_requests SET scan_failures = scan_failures + 1 "
                "WHERE id = ?", (pair_request_id,))
            await self._db.commit()
            return "wrong"
        now = _iso(_now())
        cur = await self._db.execute(
            "UPDATE device_pair_requests SET scanned_ts = ? "
            "WHERE id = ? AND status = 'pending' AND expires_at_ts > ? "
            "AND scanned_ts IS NULL AND scan_failures < ?",
            (now, pair_request_id, now, SCAN_MAX_FAILURES))
        await self._db.commit()
        if cur.rowcount == 1:
            return "scanned"
        row = await self._scan_state(pair_request_id)  # another call got there first
        if row is None:  # the request went with its device meanwhile
            return "wrong"
        return "repeat" if row["scanned_ts"] and _repeatable(row) else "wrong"

    async def _scan_state(self, pair_request_id: str):
        cur = await self._db.execute(
            "SELECT status, expires_at_ts, scanned_ts, scan_failures "
            "FROM device_pair_requests WHERE id = ?", (pair_request_id,))
        return await cur.fetchone()

    async def claim_scoped_token(self, pair_request_id: str) -> bool:
        """Atomically claim the one-time token release for an accepted request.

        Returns True if this caller is the one that claimed it (so the route may
        release the scoped_token), False if it was already claimed.
        """
        if self._db is None:
            raise RuntimeError("DevicePairRequestsStore not initialised")
        cur = await self._db.execute(
            "UPDATE device_pair_requests SET token_claimed = 1 "
            "WHERE id = ? AND status = 'accepted' AND token_claimed = 0",
            (pair_request_id,),
        )
        await self._db.commit()
        return cur.rowcount == 1

    async def forget_device(self, device_id: str) -> None:
        """Delete the requests that paired *device_id*: its address, name and
        poll secret hash are kept nowhere else."""
        cur = await self._db.execute(
            "SELECT id FROM device_pair_requests WHERE device_id = ?", (device_id,))
        for row in await cur.fetchall():
            self._codes.pop(row[0], None)
        await self._db.execute(
            "DELETE FROM device_pair_requests WHERE device_id = ?", (device_id,))
        await self._db.commit()

    async def forget_devices_except(self, paired: set[str]) -> None:
        cur = await self._db.execute(
            "SELECT DISTINCT device_id FROM device_pair_requests WHERE device_id IS NOT NULL")
        for row in await cur.fetchall():
            if row[0] not in paired:
                await self.forget_device(row[0])

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get(self, pair_request_id: str) -> Optional[dict]:
        """Return the record for *pair_request_id*, or ``None``.

        The ``verify_code`` column is ALWAYS stripped from the returned dict so
        the poll route (and any other caller) can never leak it -- it is only
        ever read at creation time, before being discarded.
        """
        if self._db is None:
            raise RuntimeError("DevicePairRequestsStore not initialised")
        cur = await self._db.execute(
            f"SELECT {_SAFE_COLS} FROM device_pair_requests WHERE id = ?",
            (pair_request_id,),
        )
        row = await cur.fetchone()
        if row is None:
            return None
        d = {k: row[k] for k in row.keys()}
        # Defensive: never surface the code through this read path.
        d.pop("verify_code", None)
        return d

    async def is_muted(self, record: dict) -> bool:
        """True while a refusal from this exact address keeps the dialog shut.
        After a Deny: for a request made within ten minutes of it, or before it.
        After a plain close: for one minute."""
        now = _now()
        floor = _iso(datetime.fromisoformat(record["created_ts"]) - timedelta(seconds=_MUTE_SECS))
        cur = await self._db.execute(
            "SELECT requester_ip, decided_ts, mute_secs FROM device_pair_requests "
            "WHERE status = 'denied' AND decided_ts >= ?", (floor,))
        address = exact_address(record["requester_ip"])
        return any(
            exact_address(ip) == address
            and (secs >= _MUTE_SECS or _iso(now - timedelta(seconds=secs)) < decided)
            for ip, decided, secs in await cur.fetchall())

    async def how_refused(self, pair_request_id: str, closed: bool) -> None:
        """Say before the refusal is recorded whether it comes from a closed
        dialog or from Deny, so that the device never reads the wrong one."""
        await self._db.execute(
            "UPDATE device_pair_requests SET mute_secs = ? WHERE id = ? AND status = 'pending'",
            (_CLOSE_MUTE_SECS if closed else _MUTE_SECS, pair_request_id))
        await self._db.commit()

    def refusal_reason(self, record: dict) -> str:
        """``"closed"`` or ``"denied"``, for a refused request."""
        return "closed" if record["mute_secs"] < _MUTE_SECS else "denied"

    async def open_from(self, address: str) -> list[dict]:
        """The open small-device requests made from this exact address."""
        cur = await self._db.execute(
            f"SELECT {_SAFE_COLS} FROM device_pair_requests "
            "WHERE status = 'pending' AND expires_at_ts > ? AND platform = 'embedded'",
            (_iso(_now()),))
        wanted = exact_address(address)
        return [
            {k: row[k] for k in row.keys()}
            for row in await cur.fetchall()
            if exact_address(row["requester_ip"]) == wanted
        ]

    async def dialog_candidate(self, user_id: str) -> Optional[dict]:
        """The oldest request to show *user_id* now, or ``None``. For the
        owner's dialog only: unlike ``get`` it carries ``verify_code`` and
        ``scan_secret`` (the code, or PIN, not yet used)."""
        cur = await self._db.execute(
            f"SELECT {_SAFE_COLS}, verify_code FROM device_pair_requests "
            "WHERE status = 'pending' AND expires_at_ts > ? AND dialog_user = ? "
            "AND decision_id != '' "
            # A locked request only shows when nothing else is waiting.
            f"ORDER BY scan_failures >= {SCAN_MAX_FAILURES}, created_ts",
            (_iso(_now()), user_id))
        for row in await cur.fetchall():
            record = {k: row[k] for k in row.keys()}
            record["scan_secret"] = self.code_of(record["id"])
            if not await self.is_muted(record):
                return record
        return None

    async def waiting_ids(self, user_id: str) -> list[str]:
        """*user_id*'s requests that can still be answered."""
        cur = await self._db.execute(
            "SELECT id FROM device_pair_requests WHERE status = 'pending' "
            "AND expires_at_ts > ? AND dialog_user = ? "
            "AND (scanned_ts IS NOT NULL OR scan_failures < ?)",
            (_iso(_now()), user_id, SCAN_MAX_FAILURES))
        return [row["id"] for row in await cur.fetchall()]

    async def ran_out(self) -> list[str]:
        """Decision ids of the requests that ran out unanswered in the last day."""
        now = _now()
        cur = await self._db.execute(
            "SELECT decision_id FROM device_pair_requests WHERE status IN ('pending', 'expired') "
            "AND expires_at_ts <= ? AND expires_at_ts > ? AND decision_id != ''",
            (_iso(now), _iso(now - timedelta(days=1))))
        return [row["decision_id"] for row in await cur.fetchall()]

    async def dialog_users(self) -> list[str]:
        cur = await self._db.execute(
            "SELECT DISTINCT dialog_user FROM device_pair_requests WHERE dialog_user != ''")
        return [row["dialog_user"] for row in await cur.fetchall()]

    async def poll_secret_hash(self, pair_request_id: str) -> str:
        """The hash the creating device sent, or ``""``. Kept out of ``get``."""
        cur = await self._db.execute(
            "SELECT poll_secret_sha256 FROM device_pair_requests WHERE id = ?",
            (pair_request_id,))
        row = await cur.fetchone()
        return row[0] if row else ""

    async def count_pending(self) -> int:
        """Return the TOTAL number of live pending requests (across all
        requesters). Mirrors AuthRequestsStore.count_pending_for but counts
        every pending request -- per-IP limiting alone is defeated by CGNAT /
        distributed floods (F4)."""
        if self._db is None:
            raise RuntimeError("DevicePairRequestsStore not initialised")
        now_iso = _iso(_now())
        cur = await self._db.execute(
            "SELECT COUNT(*) FROM device_pair_requests "
            "WHERE status = 'pending' AND expires_at_ts > ?",
            (now_iso,),
        )
        row = await cur.fetchone()
        return row[0] if row else 0

    async def list_pending(self) -> list[dict]:
        """Return all live pending requests, oldest first."""
        if self._db is None:
            raise RuntimeError("DevicePairRequestsStore not initialised")
        now_iso = _iso(_now())
        cur = await self._db.execute(
            f"SELECT {_SAFE_COLS} FROM device_pair_requests "
            "WHERE status = 'pending' AND expires_at_ts > ? "
            "ORDER BY created_ts",
            (now_iso,),
        )
        rows = await cur.fetchall()
        out = []
        for row in rows:
            d = {k: row[k] for k in row.keys()}
            d.pop("verify_code", None)
            out.append(d)
        return out
