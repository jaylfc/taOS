"""Append-only action log for Decisions approvals.

Every approval (answer == ``approve``) is recorded here: who, when, device,
decision_id, risk_tier, and the exact grants/tokens/members/links created.
Raw token secrets are never stored. Each entry maps to its inverse operation
so Undo/Revoke can roll the grant back.

High-risk approvals (agent auth, scope grants, shell or execution gates) are
committed on a 10-second delay that matches the toast Undo window: Undo within
the window cancels the commit before any agent can exercise the grant.
Low-risk approvals commit immediately and Undo runs the inverse.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from tinyagentos.base_store import BaseStore
from tinyagentos.projects.ids import new_id

logger = logging.getLogger(__name__)

# High-risk approval kinds: the grant goes live only after a commit delay that
# Undo can cancel. Everything else commits immediately.
HIGH_RISK_KINDS = (
    "execution_gate",
    "shell_command",
    "delegation_gate",
    "collab_delegation_gate",
    "app_grant",
)

# Seconds a high-risk commit is held open for Undo. Matches the toast undo
# window so Undo within 10s cancels before any agent can exercise the grant.
HIGH_RISK_COMMIT_DELAY = 10.0

ACTION_LOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS decision_action_log (
    id                TEXT PRIMARY KEY,
    decision_id       TEXT NOT NULL,
    actor             TEXT NOT NULL DEFAULT '',
    recorded_at       REAL NOT NULL,
    device            TEXT NOT NULL DEFAULT '',
    risk_tier         TEXT NOT NULL DEFAULT 'low',
    grants            TEXT NOT NULL DEFAULT '{}',
    inverse_op        TEXT NOT NULL DEFAULT '',
    inverse_params    TEXT NOT NULL DEFAULT '{}',
    committed         INTEGER NOT NULL DEFAULT 0,
    committed_at      REAL,
    reverted          INTEGER NOT NULL DEFAULT 0,
    reverted_at       REAL,
    already_exercised INTEGER NOT NULL DEFAULT 0,
    undo_window_until REAL,
    reversible        INTEGER NOT NULL DEFAULT 1,
    irreversible_reason TEXT,
    reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_action_log_decision ON decision_action_log(decision_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_action_log_pending ON decision_action_log(committed, reverted, undo_window_until);
"""


def _row_to_entry(row, description) -> dict:
    d = dict(zip([c[0] for c in description], row))
    for f in ("grants", "inverse_params"):
        if d.get(f) is not None:
            try:
                d[f] = json.loads(d[f])
            except (TypeError, json.JSONDecodeError):
                d[f] = {}
    for f in ("committed", "reverted", "already_exercised", "reversible"):
        if d.get(f) is not None:
            d[f] = bool(d[f])
    return d


class ActionLog(BaseStore):
    """Append-only log of approvals and their inverses."""

    SCHEMA = ACTION_LOG_SCHEMA

    def __init__(self, db_path: Path) -> None:
        super().__init__(db_path)
        self._initialized = False

    async def ensure_initialized(self) -> None:
        """Open the database lazily so routes do not depend on the lifespan."""
        if self._db is None:
            await self.init()
        self._initialized = True

    async def _post_init(self) -> None:
        pass

    async def record_approval(
        self,
        *,
        decision_id: str,
        actor: str,
        device: str,
        risk_tier: str,
        grants: dict,
        inverse_op: str,
        inverse_params: dict,
        delay_seconds: float,
        reversible: bool = True,
        irreversible_reason: str | None = None,
    ) -> dict:
        """Append one approval entry and return it."""
        await self.ensure_initialized()
        now = time.time()
        entry_id = new_id("act")
        undo_window_until = None
        if risk_tier == "high" and delay_seconds and delay_seconds > 0:
            undo_window_until = now + delay_seconds
        await self._db.execute(
            """INSERT INTO decision_action_log
               (id, decision_id, actor, recorded_at, device, risk_tier, grants,
                inverse_op, inverse_params, committed, reverted,
                already_exercised, undo_window_until, reversible,
                irreversible_reason)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                entry_id,
                decision_id,
                actor,
                now,
                device,
                risk_tier,
                json.dumps(grants or {}),
                inverse_op,
                json.dumps(inverse_params or {}),
                0,
                0,
                0,
                undo_window_until,
                1 if reversible else 0,
                irreversible_reason or "",
            ),
        )
        await self._db.commit()
        return await self.get_entry(entry_id)

    async def get_entry(self, entry_id: str) -> dict | None:
        await self.ensure_initialized()
        async with self._db.execute(
            "SELECT * FROM decision_action_log WHERE id = ?", (entry_id,)
        ) as cur:
            row = await cur.fetchone()
            if row is None:
                return None
            desc = cur.description
        return _row_to_entry(row, desc)

    async def get_decision_log(self, decision_id: str) -> list[dict]:
        await self.ensure_initialized()
        async with self._db.execute(
            "SELECT * FROM decision_action_log WHERE decision_id = ? "
            "ORDER BY recorded_at DESC",
            (decision_id,),
        ) as cur:
            rows = await cur.fetchall()
            desc = cur.description
        return [_row_to_entry(r, desc) for r in rows]

    async def get_latest_entry(self, decision_id: str) -> dict | None:
        await self.ensure_initialized()
        async with self._db.execute(
            "SELECT * FROM decision_action_log WHERE decision_id = ? "
            "ORDER BY recorded_at DESC LIMIT 1",
            (decision_id,),
        ) as cur:
            row = await cur.fetchone()
            if row is None:
                return None
            desc = cur.description
        return _row_to_entry(row, desc)

    async def get_due_commits(self, now: float | None = None) -> list[dict]:
        """Entries whose high-risk commit window has elapsed and that have not
        been committed or reverted."""
        if now is None:
            now = time.time()
        await self.ensure_initialized()
        async with self._db.execute(
            "SELECT * FROM decision_action_log "
            "WHERE committed = 0 AND reverted = 0 AND undo_window_until IS NOT NULL "
            "AND undo_window_until <= ? ORDER BY recorded_at ASC",
            (now,),
        ) as cur:
            rows = await cur.fetchall()
            desc = cur.description
        return [_row_to_entry(r, desc) for r in rows]

    async def mark_committed(self, entry_id: str) -> None:
        await self.ensure_initialized()
        now = time.time()
        await self._db.execute(
            "UPDATE decision_action_log SET committed = 1, committed_at = ? "
            "WHERE id = ? AND reverted = 0",
            (now, entry_id),
        )
        await self._db.commit()

    async def mark_reverted(
        self, entry_id: str, already_exercised: bool, reason: str | None = None
    ) -> None:
        await self.ensure_initialized()
        now = time.time()
        await self._db.execute(
            "UPDATE decision_action_log "
            "SET reverted = 1, reverted_at = ?, already_exercised = ?, "
            "reason = COALESCE(?, '') "
            "WHERE id = ? AND committed = 0",
            (now, 1 if already_exercised else 0, reason or "", entry_id),
        )
        await self._db.commit()

    async def mark_exercised(self, entry_id: str) -> None:
        """Record that the granted token/permission was exercised before
        revocation, so the owner is told immediately on Undo/Revoke."""
        await self.ensure_initialized()
        await self._db.execute(
            "UPDATE decision_action_log SET already_exercised = 1 WHERE id = ?",
            (entry_id,),
        )
        await self._db.commit()
