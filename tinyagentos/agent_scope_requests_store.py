from __future__ import annotations

"""Store for scope-request records raised by ALREADY-REGISTERED agents.

Unlike ``auth_requests`` (which mints a NEW identity on approval), a
scope-request targets an EXISTING canonical_id: an agent that already holds an
active registry identity asks the owner/admin for ADDITIONAL scope grants on
that same identity.  Approval writes grants to the existing canonical_id; it
never registers a second identity.

The state machine mirrors ``auth_requests``: pending -> accepted | refused,
or expired when the row is older than the agent-request TTL. Those three
are terminal. ``set_decision`` is atomic, a conditional UPDATE that only
matches rows still in ``pending`` status, so two concurrent approvals cannot
both win a read-check-then-write race.  ``create`` is atomic the same way: the
per-agent pending cap is a condition ON the INSERT, so a burst of concurrent
requests from one agent cannot all pass a stale count and all insert.
"""

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

import aiosqlite

from tinyagentos.base_store import BaseStore, PendingCapExceeded

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_scope_requests (
    id                TEXT PRIMARY KEY,
    canonical_id      TEXT NOT NULL,
    requested_scopes  TEXT NOT NULL DEFAULT '[]',
    project_id        TEXT,
    reason            TEXT NOT NULL DEFAULT '',
    duration_secs     INTEGER,
    status            TEXT NOT NULL DEFAULT 'pending',
    granted_scopes    TEXT,
    created_ts        TEXT NOT NULL,
    decided_ts        TEXT,
    decided_by        TEXT,
    deny_reason       TEXT
);
CREATE INDEX IF NOT EXISTS idx_scope_requests_status ON agent_scope_requests(status);
CREATE INDEX IF NOT EXISTS idx_scope_requests_canonical ON agent_scope_requests(canonical_id, status);
-- Serves ``list_for``'s decided-history page: SQLite walks this index backwards
-- for one canonical_id and stops after LIMIT rows, so read work is bounded by
-- the page size rather than by how much history the agent has accumulated.
-- Without it the LIMIT bounds only the RESPONSE, and the sort still touches
-- every retained row.
CREATE INDEX IF NOT EXISTS idx_scope_requests_canonical_created
    ON agent_scope_requests(canonical_id, created_ts, id);
"""

_VALID_DECISION_STATUSES = frozenset({"accepted", "refused"})

# The insert's column list, shared by both ``create`` shapes so the capped and
# uncapped writes can never drift apart on which columns they set.
_CREATE_COLUMNS = (
    "(id, canonical_id, requested_scopes, project_id, reason, duration_secs, status, created_ts)"
)

# Makes the pending cap atomic with the insert: SQLite evaluates the count and
# performs the insert in ONE statement, so no interleaved caller can slip a row
# in between them. Served by ``idx_scope_requests_canonical``.
_CAP_GUARD = (
    "(SELECT COUNT(*) FROM agent_scope_requests "
    " WHERE canonical_id = ? AND status = 'pending') < ?"
)

# Hard ceiling on a single ``list_for`` page. Decided rows accumulate forever,
# so the read routes must never return a response whose size tracks an agent's
# whole history. Well above the ten-pending-per-agent route cap, so a bounded
# page can always carry every pending request plus recent decided context.
DEFAULT_LIST_LIMIT = 200


def _row_to_dict(row: aiosqlite.Row) -> dict:
    d = {k: row[k] for k in row.keys()}
    for field in ("requested_scopes", "granted_scopes"):
        raw = d.get(field)
        if raw is not None:
            try:
                d[field] = json.loads(raw)
            except (ValueError, TypeError):
                d[field] = []
        else:
            d[field] = None if field == "granted_scopes" else []
    return d


class AgentScopeRequestsStore(BaseStore):
    """Persistent store for existing-agent scope-request records."""

    SCHEMA = SCHEMA

    async def init(self) -> None:
        await super().init()
        if self._db is not None:
            self._db.row_factory = aiosqlite.Row

    async def _post_init(self) -> None:
        if self._db is None:
            return
        cols = {
            row[1]
            for row in await (
                await self._db.execute("PRAGMA table_info(agent_scope_requests)")
            ).fetchall()
        }
        if "duration_secs" not in cols:
            await self._db.execute(
                "ALTER TABLE agent_scope_requests ADD COLUMN duration_secs INTEGER"
            )
            await self._db.commit()
        if "deny_reason" not in cols:
            await self._db.execute(
                "ALTER TABLE agent_scope_requests ADD COLUMN deny_reason TEXT"
            )
            await self._db.commit()

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    async def create(
        self,
        *,
        canonical_id: str,
        requested_scopes: list[str],
        project_id: Optional[str] = None,
        reason: str = "",
        duration_secs: Optional[int] = None,
        pending_cap: Optional[int] = None,
    ) -> dict:
        """Create a new pending scope request. Returns the full record.

        ``pending_cap`` caps how many PENDING rows this canonical_id may hold.
        The comparison happens inside the INSERT (see ``_CAP_GUARD``), so it is
        atomic with the write: the caller must NOT count first and decide, as
        every request in a concurrent burst would read the same pre-insert
        count, pass, and insert — which is how the abuse cap became bypassable
        by exactly the flood it exists to stop. Raises ``PendingCapExceeded``
        when the cap is already full; ``None`` leaves the store uncapped.
        """
        if self._db is None:
            raise RuntimeError("AgentScopeRequestsStore not initialised — call init() first")

        request_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        values = (
            request_id,
            canonical_id,
            json.dumps(requested_scopes),
            project_id,
            reason,
            duration_secs,
            now,
        )

        if pending_cap is None:
            cur = await self._db.execute(
                f"INSERT INTO agent_scope_requests {_CREATE_COLUMNS} "
                "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)",
                values,
            )
        else:
            cur = await self._db.execute(
                f"INSERT INTO agent_scope_requests {_CREATE_COLUMNS} "
                "SELECT ?, ?, ?, ?, ?, ?, 'pending', ? WHERE " + _CAP_GUARD,
                (*values, canonical_id, pending_cap),
            )
        await self._db.commit()

        if cur.rowcount == 0:
            # The guard excluded the row: nothing was written. Read the count
            # back only to describe the refusal — the decision itself was made
            # atomically above.
            raise PendingCapExceeded(
                key=canonical_id,
                cap=pending_cap,
                pending=await self.count_pending_for(canonical_id),
            )

        record = await self.get(request_id)
        if record is None:
            raise RuntimeError(f"scope_request {request_id!r} missing immediately after insert")
        return record

    async def set_decision(
        self,
        request_id: str,
        status: str,
        *,
        granted_scopes: Optional[list[str]] = None,
        decided_by: str,
        deny_reason: Optional[str] = None,
    ) -> Optional[dict]:
        """Atomically transition a pending request to accepted or refused.

        ``deny_reason`` is the approver's free-text reason for a refusal; it is
        stored as given (None when no reason was supplied).

        Returns the updated record on success, or ``None`` if the row was
        already decided (rowcount == 0 from the conditional UPDATE).
        Raises ``ValueError`` for an invalid target status.
        """
        if self._db is None:
            raise RuntimeError("AgentScopeRequestsStore not initialised")
        if status not in _VALID_DECISION_STATUSES:
            raise ValueError(f"status must be 'accepted' or 'refused', got {status!r}")

        now = datetime.now(timezone.utc).isoformat()
        granted_json = json.dumps(granted_scopes) if granted_scopes is not None else None

        # Read the current row before UPDATE; no await occurs after commit(),
        # so a post-commit read failure/cancellation cannot look like an
        # uncommitted decision to callers that would roll back grants.
        _cursor = await self._db.execute(
            "SELECT * FROM agent_scope_requests WHERE id = ?", (request_id,)
        )
        _row = await _cursor.fetchone()
        existing = _row_to_dict(_row) if _row is not None else None
        cur = await self._db.execute(
            """
            UPDATE agent_scope_requests
               SET status         = ?,
                   granted_scopes = ?,
                   decided_ts     = ?,
                   decided_by     = ?,
                   deny_reason    = ?
             WHERE id = ? AND status = 'pending'
            """,
            (status, granted_json, now, decided_by, deny_reason, request_id),
        )
        await self._db.commit()

        if cur.rowcount == 0:
            # Already decided — caller should treat as conflict.
            return None

        updated = dict(existing) if existing is not None else {"id": request_id}
        updated.update(
            {
                "status": status,
                "granted_scopes": list(granted_scopes) if granted_scopes is not None else None,
                "decided_ts": now,
                "decided_by": decided_by,
                "deny_reason": deny_reason,
            }
        )
        return updated

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get(self, request_id: str) -> Optional[dict]:
        """Return the record for *request_id*, or ``None``."""
        if self._db is None:
            raise RuntimeError("AgentScopeRequestsStore not initialised")
        row = await (
            await self._db.execute(
                "SELECT * FROM agent_scope_requests WHERE id = ?", (request_id,)
            )
        ).fetchone()
        return _row_to_dict(row) if row else None

    async def list_pending(self, canonical_id: Optional[str] = None) -> list[dict]:
        """Return pending scope requests, oldest first.

        Optional ``canonical_id`` narrows to a single agent.
        """
        if self._db is None:
            raise RuntimeError("AgentScopeRequestsStore not initialised")
        if canonical_id is not None:
            cursor = await self._db.execute(
                "SELECT * FROM agent_scope_requests "
                "WHERE status = 'pending' AND canonical_id = ? ORDER BY created_ts",
                (canonical_id,),
            )
        else:
            cursor = await self._db.execute(
                "SELECT * FROM agent_scope_requests WHERE status = 'pending' ORDER BY created_ts"
            )
        rows = await cursor.fetchall()
        return [_row_to_dict(r) for r in rows]

    async def list_for(
        self,
        canonical_id: str,
        status: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[dict]:
        """Return a BOUNDED page of *canonical_id*'s scope requests, oldest first.

        ``status`` narrows to one lifecycle state ('pending', 'accepted' or
        'refused'); ``None`` returns all of them. Unlike ``list_pending`` this
        includes DECIDED requests, which is what makes a failed approval
        distinguishable from a successful one: the caller can see that a
        request it believes was approved is in fact still 'pending'.

        Decided rows are never deleted (expiry changes a pending row's status,
        it does not remove the row, and ``set_decision`` only updates), so an
        agent that has cycled through a
        long decision history would otherwise return a response whose size
        grows without limit. At most ``limit`` rows come back
        (``DEFAULT_LIST_LIMIT`` when unset).

        WHICH rows get dropped matters more than the cap itself, and the two
        lifecycle groups want OPPOSITE truncation:

        * PENDING rows are taken oldest-first, and ahead of everything else.
          The oldest pending request is the one whose notification is long
          gone — the row these reads exist to recover — so it must be the LAST
          thing a full page drops, not the first. This holds even if the
          route's ten-per-agent pending cap is ever exceeded.
        * DECIDED rows fill whatever remains of the page, newest-first, so a
          caller checking on a recent approval sees it.

        The page is re-sorted oldest-first before it is returned.

        Each group is a separate indexed query with its own LIMIT rather than
        one sort over the whole history, so the database stops reading once the
        page is full: the work is bounded by the page size, not by how many
        decided rows the agent has accumulated (see
        ``idx_scope_requests_canonical_created``).

        The status value is bound as a parameter, never interpolated — the
        caller is expected to have validated it against the closed vocabulary
        first, but a bad value here yields an empty list, not SQL.
        """
        if self._db is None:
            raise RuntimeError("AgentScopeRequestsStore not initialised")
        page = DEFAULT_LIST_LIMIT if limit is None else max(1, int(limit))

        rows: list = []
        if status is None or status == "pending":
            cursor = await self._db.execute(
                "SELECT * FROM agent_scope_requests "
                "WHERE canonical_id = ? AND status = 'pending' "
                "ORDER BY created_ts, id LIMIT ?",
                (canonical_id, page),
            )
            rows.extend(await cursor.fetchall())

        remaining = page - len(rows)
        if status != "pending" and remaining > 0:
            if status is None:
                cursor = await self._db.execute(
                    "SELECT * FROM agent_scope_requests "
                    "WHERE canonical_id = ? AND status <> 'pending' "
                    "ORDER BY created_ts DESC, id DESC LIMIT ?",
                    (canonical_id, remaining),
                )
            else:
                cursor = await self._db.execute(
                    "SELECT * FROM agent_scope_requests "
                    "WHERE canonical_id = ? AND status = ? "
                    "ORDER BY created_ts DESC, id DESC LIMIT ?",
                    (canonical_id, status, remaining),
                )
            rows.extend(await cursor.fetchall())

        return sorted(
            (_row_to_dict(r) for r in rows),
            key=lambda rec: (rec["created_ts"], rec["id"]),
        )

    async def count_pending_for(self, canonical_id: str) -> int:
        """Return the number of pending requests for a given canonical_id."""
        if self._db is None:
            raise RuntimeError("AgentScopeRequestsStore not initialised")
        row = await (
            await self._db.execute(
                "SELECT COUNT(*) FROM agent_scope_requests "
                "WHERE canonical_id = ? AND status = 'pending'",
                (canonical_id,),
            )
        ).fetchone()
        return row[0] if row else 0

    async def expire_stale(self) -> list[str]:
        """Mark pending rows older than the TTL as expired. Returns flipped ids.

        A created_ts that cannot be parsed stays pending.
        """
        if self._db is None:
            raise RuntimeError("AgentScopeRequestsStore not initialised")
        from tinyagentos.agent_request_expiry import expire_pending

        return await expire_pending(self._db, "agent_scope_requests")
