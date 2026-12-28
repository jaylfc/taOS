from __future__ import annotations

"""Store for external-agent consent / auth-request records.

Each record tracks one inbound access request from an external agent.
Pending requests wait for an admin to accept or deny; accepted requests
carry the minted canonical_id and signed JWT token so the agent can poll
and retrieve them.

The state machine is: pending -> accepted | refused, or expired when the
row is older than the agent-request TTL. Those three are terminal.
``set_decision`` only moves a pending row to accepted or refused.
``set_decision`` is atomic — it uses a conditional UPDATE that only
matches rows still in ``pending`` status, so two concurrent approve calls
cannot both win a read-check-then-write race.  ``create`` is atomic the same
way when given a ``pending_cap``: the cap is a condition ON the INSERT, so a
burst of concurrent submissions cannot all pass a stale count and all insert.
"""

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

import aiosqlite

from tinyagentos.base_store import BaseStore, PendingCapExceeded

SCHEMA = """
CREATE TABLE IF NOT EXISTS auth_requests (
    id                      TEXT PRIMARY KEY,
    identity_claim          TEXT NOT NULL DEFAULT '',
    framework               TEXT NOT NULL DEFAULT '',
    requested_scopes        TEXT NOT NULL DEFAULT '[]',
    requested_skills        TEXT NOT NULL DEFAULT '[]',
    reason                  TEXT NOT NULL DEFAULT '',
    duration_secs           INTEGER,
    project_id              TEXT,
    status                  TEXT NOT NULL DEFAULT 'pending',
    canonical_id            TEXT,
    token                   TEXT,
    granted_scopes          TEXT,
    created_ts              TEXT NOT NULL,
    decided_ts              TEXT,
    decided_by              TEXT,
    kind                    TEXT NOT NULL DEFAULT 'scope_request',
    requested_project_name  TEXT,
    requested_project_slug  TEXT,
    purpose                 TEXT DEFAULT '',
    proven_canonical_id     TEXT,
    proven_token_iat        INTEGER
);
CREATE INDEX IF NOT EXISTS idx_auth_requests_status ON auth_requests(status);
CREATE INDEX IF NOT EXISTS idx_auth_requests_identity ON auth_requests(identity_claim, framework, status);
"""

_VALID_DECISION_STATUSES = frozenset({"accepted", "refused"})

# The insert's column list, shared by both ``create`` shapes so the capped and
# uncapped writes can never drift apart on which columns they set.
_CREATE_COLUMNS = (
    "(id, identity_claim, framework, requested_scopes, requested_skills,"
    " reason, duration_secs, project_id, status, created_ts,"
    " kind, requested_project_name, requested_project_slug, purpose, proven_canonical_id, proven_token_iat)"
)

# Makes the pending cap atomic with the insert: SQLite evaluates the count and
# performs the insert in ONE statement, so no interleaved caller can slip a row
# in between them. Served by ``idx_auth_requests_identity``.
_CAP_GUARD = (
    "(SELECT COUNT(*) FROM auth_requests "
    " WHERE identity_claim = ? AND framework = ? AND status = 'pending') < ?"
)


def _row_to_dict(row: aiosqlite.Row) -> dict:
    d = {k: row[k] for k in row.keys()}
    for field in ("requested_scopes", "requested_skills", "granted_scopes"):
        raw = d.get(field)
        if raw is not None:
            try:
                d[field] = json.loads(raw)
            except (ValueError, TypeError):
                d[field] = []
        else:
            d[field] = None if field == "granted_scopes" else []
    return d


class AuthRequestsStore(BaseStore):
    """Persistent store for external-agent auth requests."""

    SCHEMA = SCHEMA

    async def init(self) -> None:
        await super().init()
        if self._db is not None:
            self._db.row_factory = aiosqlite.Row

    async def _post_init(self) -> None:
        cols = {
            row[1]
            for row in await (
                await self._db.execute("PRAGMA table_info(auth_requests)")
            ).fetchall()
        }
        alters = [
            ("kind", "ALTER TABLE auth_requests ADD COLUMN kind TEXT NOT NULL DEFAULT 'scope_request'"),
            ("requested_project_name", "ALTER TABLE auth_requests ADD COLUMN requested_project_name TEXT"),
            ("requested_project_slug", "ALTER TABLE auth_requests ADD COLUMN requested_project_slug TEXT"),
            ("purpose", "ALTER TABLE auth_requests ADD COLUMN purpose TEXT DEFAULT ''"),
            ("proven_canonical_id", "ALTER TABLE auth_requests ADD COLUMN proven_canonical_id TEXT"),
            ("proven_token_iat", "ALTER TABLE auth_requests ADD COLUMN proven_token_iat INTEGER"),
        ]
        dirty = False
        for col, sql in alters:
            if col not in cols:
                await self._db.execute(sql)
                dirty = True
        if dirty:
            await self._db.commit()

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    async def create(
        self,
        *,
        identity_claim: str,
        framework: str,
        requested_scopes: list[str],
        requested_skills: Optional[list[str]] = None,
        reason: str = "",
        duration_secs: Optional[int] = None,
        project_id: Optional[str] = None,
        pending_cap: Optional[int] = None,
        kind: str = "scope_request",
        requested_project_name: Optional[str] = None,
        requested_project_slug: Optional[str] = None,
        purpose: str = "",
        cap_identity: Optional[str] = None,
        cap_framework: Optional[str] = None,
        proven_canonical_id: Optional[str] = None,
        proven_token_iat: Optional[int] = None,
    ) -> dict:
        """Create a new pending auth request. Returns the full record.

        ``pending_cap`` caps how many PENDING rows this (identity_claim,
        framework) pair may hold. The comparison happens inside the INSERT (see
        ``_CAP_GUARD``), so it is atomic with the write: the caller must NOT
        count first and decide, as every request in a concurrent burst would
        read the same pre-insert count, pass, and insert -- and this route takes
        no credentials, so that burst is free. Raises ``PendingCapExceeded``
        when the cap is already full.

        ``None`` leaves the store uncapped, for callers that mint exactly one
        row per freshly-deduped identity (invite redemption) rather than
        accepting whatever identity_claim a stranger sends.
        """
        if self._db is None:
            raise RuntimeError("AuthRequestsStore not initialised — call init() first")

        request_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        values = (
            request_id,
            identity_claim,
            framework,
            json.dumps(requested_scopes),
            json.dumps(requested_skills or []),
            reason,
            duration_secs,
            project_id,
            now,
            kind,
            requested_project_name,
            requested_project_slug,
            purpose,
            proven_canonical_id,
            proven_token_iat,
        )

        if pending_cap is None:
            cur = await self._db.execute(
                f"INSERT INTO auth_requests {_CREATE_COLUMNS} "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?)",
                values,
            )
        else:
            cap_identity_val = cap_identity or identity_claim
            cap_framework_val = cap_framework or framework
            cur = await self._db.execute(
                f"INSERT INTO auth_requests {_CREATE_COLUMNS} "
                "SELECT ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ? WHERE " + _CAP_GUARD,
                (*values, cap_identity_val, cap_framework_val, pending_cap),
            )
        await self._db.commit()

        if cur.rowcount == 0:
            # The guard excluded the row: nothing was written. Read the count
            # back only to describe the refusal — the decision itself was made
            # atomically above.
            raise PendingCapExceeded(
                key=f"{identity_claim}/{framework}",
                cap=pending_cap,
                pending=await self.count_pending_for(identity_claim, framework),
            )

        record = await self.get(request_id)
        if record is None:
            raise RuntimeError(f"auth_request {request_id!r} missing immediately after insert")
        return record

    async def set_decision(
        self,
        request_id: str,
        status: str,
        *,
        canonical_id: Optional[str] = None,
        token: Optional[str] = None,
        granted_scopes: Optional[list[str]] = None,
        decided_by: str,
    ) -> Optional[dict]:
        """Atomically transition a pending request to accepted or refused.

        Returns the updated record on success, or ``None`` if the row was
        already decided (rowcount == 0 from the conditional UPDATE).
        Raises ``ValueError`` for an invalid target status.
        """
        if self._db is None:
            raise RuntimeError("AuthRequestsStore not initialised")
        if status not in _VALID_DECISION_STATUSES:
            raise ValueError(f"status must be 'accepted' or 'refused', got {status!r}")

        now = datetime.now(timezone.utc).isoformat()
        granted_json = json.dumps(granted_scopes) if granted_scopes is not None else None

        # Snapshot the row BEFORE the UPDATE so nothing awaits after commit().
        # A post-commit read failure/cancellation must not propagate as a
        # failed decision: callers would roll back assignment writes even
        # though the request is already durably refused.
        _cursor = await self._db.execute(
            "SELECT * FROM auth_requests WHERE id = ?", (request_id,)
        )
        _row = await _cursor.fetchone()
        existing = _row_to_dict(_row) if _row is not None else None
        cur = await self._db.execute(
            """
            UPDATE auth_requests
               SET status       = ?,
                   canonical_id = ?,
                   token        = ?,
                   granted_scopes = ?,
                   decided_ts   = ?,
                   decided_by   = ?
             WHERE id = ? AND status = 'pending'
            """,
            (status, canonical_id, token, granted_json, now, decided_by, request_id),
        )
        await self._db.commit()

        if cur.rowcount == 0:
            # Already decided — caller should treat as conflict.
            return None

        updated = dict(existing) if existing is not None else {"id": request_id}
        updated.update(
            {
                "status": status,
                "canonical_id": canonical_id,
                "token": token,
                "granted_scopes": list(granted_scopes) if granted_scopes is not None else None,
                "decided_ts": now,
                "decided_by": decided_by,
            }
        )
        return updated

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get(self, request_id: str) -> Optional[dict]:
        """Return the record for *request_id*, or ``None``."""
        if self._db is None:
            raise RuntimeError("AuthRequestsStore not initialised")
        row = await (
            await self._db.execute(
                "SELECT * FROM auth_requests WHERE id = ?", (request_id,)
            )
        ).fetchone()
        return _row_to_dict(row) if row else None

    async def claim_token(self, request_id: str) -> Optional[str]:
        """Hand an accepted request's token over exactly once.

        Atomically clears the stored token and returns it to the FIRST caller;
        every later call (and a concurrent loser) gets ``None``. The conditional
        UPDATE only matches while the token is still present, so two
        simultaneous polls cannot both receive it.
        """
        if self._db is None:
            raise RuntimeError("AuthRequestsStore not initialised")
        row = await (
            await self._db.execute(
                "SELECT token FROM auth_requests"
                " WHERE id = ? AND status = 'accepted' AND token IS NOT NULL",
                (request_id,),
            )
        ).fetchone()
        if row is None:
            return None
        cur = await self._db.execute(
            "UPDATE auth_requests SET token = NULL"
            " WHERE id = ? AND status = 'accepted' AND token = ?",
            (request_id, row["token"]),
        )
        await self._db.commit()
        return row["token"] if cur.rowcount == 1 else None

    async def find_accepted_for_canonical(
        self,
        canonical_id: str,
        *,
        exclude_id: Optional[str] = None,
        decided_after: Optional[str] = None,
    ) -> Optional[dict]:
        """Return an ACCEPTED record carrying *canonical_id*, if one exists.

        The approve undo uses this to tell "the winner approved this same
        identity" apart from "this identity merely exists": when a different
        request for the identity was accepted, that approval is live on it
        and a losing approval must not revert its activation. ``exclude_id``
        skips the caller's own record.

        ``decided_after`` bounds the lookup to decisions made after that
        instant (an ISO timestamp in the ``decided_ts`` format): the undo
        passes the moment its own approval began, so an approval accepted
        before that — the one that merely left the identity active, say —
        is not mistaken for the race winner. The pick is deterministic:
        the earliest qualifying decision, record id as tie-break.
        """
        if self._db is None:
            raise RuntimeError("AuthRequestsStore not initialised")
        query = (
            "SELECT * FROM auth_requests "
            "WHERE status = 'accepted' AND canonical_id = ? AND id != ?"
        )
        params: tuple = (canonical_id, exclude_id or "")
        if decided_after is not None:
            query += " AND decided_ts > ?"
            params += (decided_after,)
        query += " ORDER BY decided_ts ASC, id ASC LIMIT 1"
        cursor = await self._db.execute(query, params)
        row = await cursor.fetchone()
        return _row_to_dict(row) if row is not None else None

    async def list_pending(self) -> list[dict]:
        """Return all pending auth requests, oldest first."""
        if self._db is None:
            raise RuntimeError("AuthRequestsStore not initialised")
        cursor = await self._db.execute(
            "SELECT * FROM auth_requests WHERE status = 'pending' ORDER BY created_ts"
        )
        rows = await cursor.fetchall()
        return [_row_to_dict(r) for r in rows]

    async def count_pending_for(self, identity_claim: str, framework: str) -> int:
        """Return the number of pending requests for a given identity+framework pair."""
        if self._db is None:
            raise RuntimeError("AuthRequestsStore not initialised")
        row = await (
            await self._db.execute(
                "SELECT COUNT(*) FROM auth_requests "
                "WHERE identity_claim = ? AND framework = ? AND status = 'pending'",
                (identity_claim, framework),
            )
        ).fetchone()
        return row[0] if row else 0

    async def expire_stale(self) -> list[str]:
        """Mark pending rows older than the TTL as expired. Returns flipped ids.

        A created_ts that cannot be parsed stays pending.
        """
        if self._db is None:
            raise RuntimeError("AuthRequestsStore not initialised")
        from tinyagentos.agent_request_expiry import expire_pending

        return await expire_pending(self._db, "auth_requests")
