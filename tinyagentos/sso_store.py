"""Persistent record of cluster-SSO session issues (tsk-fmz7xa).

One table tracks every session a paired cluster node vouched for on the home
controller, one table is the audit record. The session token lives in the auth
manager's session store (its JSON file); this table maps token -> (node, user)
so a revocation (unpair, owner sign-out) can end exactly the sessions issued
through a node, and so every issue is on the record.

The token column holds the session token itself. That is the same exposure the
auth manager's own session file already carries: both are 0600 files under the
controller's data dir, on the same host, under the same service user. Keeping
the token here (rather than a hash) is what lets a revocation running after a
controller restart still find and end the session it issued.
"""
from __future__ import annotations

import asyncio
import time

import aiosqlite

from tinyagentos.base_store import BaseStore
from tinyagentos.sso_node_store import NODE_SCHEMA, NodeSsoMixin
from tinyagentos.sso_saver_store import SAVER_SCHEMA, SaverSsoMixin

SCHEMA = """
CREATE TABLE IF NOT EXISTS sso_sessions (
    token        TEXT PRIMARY KEY,
    node_did     TEXT NOT NULL,
    user_id      TEXT NOT NULL,
    username     TEXT NOT NULL DEFAULT '',
    issued_ts    REAL NOT NULL,
    revoked_ts   REAL
);
CREATE INDEX IF NOT EXISTS idx_sso_sessions_node
    ON sso_sessions(node_did);
CREATE INDEX IF NOT EXISTS idx_sso_sessions_user
    ON sso_sessions(user_id);

CREATE TABLE IF NOT EXISTS sso_audit (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           REAL NOT NULL,
    node_did     TEXT NOT NULL,
    user_id      TEXT NOT NULL DEFAULT '',
    username     TEXT NOT NULL DEFAULT '',
    outcome      TEXT NOT NULL,
    refusal_code TEXT
);
CREATE INDEX IF NOT EXISTS idx_sso_audit_ts ON sso_audit(ts DESC);

-- Device approval (Jay 2026-12-09 ruling, PR #4787): a paired node may only
-- vouch for a person who has APPROVED that node on the home controller, per
-- person (Apple-ID style). One row per (user, node); its absence is the
-- refusal (403 not_approved) at /api/cluster/sso/issue.
CREATE TABLE IF NOT EXISTS sso_device_approvals (
    user_id    TEXT NOT NULL,
    node_did   TEXT NOT NULL,
    approved_ts REAL NOT NULL,
    PRIMARY KEY (user_id, node_did)
);
CREATE INDEX IF NOT EXISTS idx_sso_approvals_node ON sso_device_approvals(node_did);
"""

# Bound for the audit table: keep the newest N rows (same idea as
# device_link_audit's AUDIT_MAX_ROWS).
AUDIT_MAX_ROWS = 2000


def _now() -> float:
    return time.time()


class ClusterSsoStore(NodeSsoMixin, SaverSsoMixin, BaseStore):
    SCHEMA = SCHEMA + NODE_SCHEMA + SAVER_SCHEMA

    async def _post_init(self) -> None:
        # Held while a sign-in is accepted and while a device is removed, so
        # neither can write into the middle of the other.
        self._device_lock = asyncio.Lock()
        # Held from reading a device's live sessions to recording its new one.
        # Two sign-ins at once would each find none, and the first session
        # would stay valid while its row says it ended.
        self.issue_lock = asyncio.Lock()
        # sso_sessions.kind (tsk-4j6xcg): one live session per (node, user,
        # kind), so a by-hand "cli" acquire never ends the desktop's session.
        await self._ensure_kind_column()
        await self._ensure_saver_columns()

    async def init(self) -> None:
        await super().init()
        if self._db is not None:
            self._db.row_factory = aiosqlite.Row

    # ------------------------------------------------------------------ #
    # Issue tracking                                                       #
    # ------------------------------------------------------------------ #
    async def record_issue(self, *, token: str, node_did: str, user_id: str, username: str, kind: str = "") -> None:
        """Record one issued session and end the node+user's previous live one.

        One live session per (node, user): a renewal revokes the token it
        replaces, matching the local SSO socket's one-live-session rule. The
        caller revokes the old session in the auth manager (see
        ``live_tokens_for``); here we only flip the bookkeeping so
        revocation-by-node still finds it.
        """
        assert self._db is not None
        now = _now()
        await self._db.execute(
            "UPDATE sso_sessions SET revoked_ts = ? "
            "WHERE node_did = ? AND user_id = ? AND kind = ? AND revoked_ts IS NULL",
            (now, node_did, user_id, kind),
        )
        await self._db.execute(
            "INSERT OR REPLACE INTO sso_sessions (token, node_did, user_id, username, issued_ts, revoked_ts, kind) "
            "VALUES (?, ?, ?, ?, ?, NULL, ?)",
            (token, node_did, user_id, str(username)[:128], now, kind),
        )
        await self._db.commit()

    async def live_tokens(
        self, *, node_did: str | None = None, user_id: str | None = None, kind: str | None = None,
    ) -> list[str]:
        """Live (not revoked) session tokens for the given node, user and/or kind.

        ``kind=None`` (node or person revocation) matches every kind."""
        assert self._db is not None
        clauses = ["revoked_ts IS NULL"]
        params: list = []
        if node_did is not None:
            clauses.append("node_did = ?")
            params.append(node_did)
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        where = " AND ".join(clauses)
        rows = await (
            await self._db.execute(
                f"SELECT token FROM sso_sessions WHERE {where}", params
            )
        ).fetchall()
        return [r["token"] for r in rows]

    async def mark_revoked(self, tokens: list[str]) -> None:
        assert self._db is not None
        if not tokens:
            return
        now = _now()
        await self._db.executemany(
            "UPDATE sso_sessions SET revoked_ts = ? WHERE token = ? AND revoked_ts IS NULL",
            [(now, t) for t in tokens],
        )
        await self._db.commit()

    # ------------------------------------------------------------------ #
    # Audit                                                                #
    # ------------------------------------------------------------------ #
    async def record_audit(
        self,
        *,
        node_did: str,
        user_id: str = "",
        username: str = "",
        outcome: str,
        refusal_code: str | None = None,
    ) -> None:
        assert self._db is not None
        await self._db.execute(
            "INSERT INTO sso_audit (ts, node_did, user_id, username, outcome, refusal_code) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                _now(),
                str(node_did or "unknown")[:128],
                str(user_id or "")[:128],
                str(username or "")[:128],
                str(outcome)[:32],
                str(refusal_code)[:64] if refusal_code else None,
            ),
        )
        await self._db.execute(
            "DELETE FROM sso_audit WHERE id <= (SELECT MAX(id) FROM sso_audit) - ?",
            (AUDIT_MAX_ROWS,),
        )
        await self._db.commit()

    async def list_audit(self, *, limit: int = 100) -> list[dict]:
        assert self._db is not None
        capped = max(1, min(int(limit), 500))
        rows = await (
            await self._db.execute(
                "SELECT ts, node_did, user_id, username, outcome, refusal_code "
                "FROM sso_audit ORDER BY id DESC LIMIT ?",
                (capped,),
            )
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # Device approval (Jay 2026-12-09 ruling, PR #4787)                  #
    # ------------------------------------------------------------------ #
    async def approve_device(self, *, user_id: str, node_did: str) -> dict:
        """Record that *user_id* approved *node_did* (idempotent).

        The approval is per person: it authorises this node to vouch for this
        user only, never another account. Created by an owner-session approval
        route on the home controller, or by the node's own first successful
        vouched sign-in (see routes/cluster_sso.py).
        """
        assert self._db is not None
        await self._db.execute(
            "INSERT OR IGNORE INTO sso_device_approvals (user_id, node_did, approved_ts) "
            "VALUES (?, ?, ?)",
            (str(user_id)[:128], str(node_did)[:128], _now()),
        )
        await self._db.commit()
        return {"user_id": user_id, "node_did": node_did, "approved": True}

    async def is_device_approved(self, *, user_id: str, node_did: str) -> bool:
        """True when *user_id* has approved *node_did* on this controller."""
        assert self._db is not None
        rows = await (
            await self._db.execute(
                "SELECT 1 FROM sso_device_approvals WHERE user_id = ? AND node_did = ?",
                (str(user_id)[:128], str(node_did)[:128]),
            )
        ).fetchall()
        return bool(rows)

    async def remove_device_approval(self, *, user_id: str, node_did: str) -> bool:
        """Drop *user_id*'s approval of *node_did*. Returns whether a row went."""
        assert self._db is not None
        cur = await self._db.execute(
            "DELETE FROM sso_device_approvals WHERE user_id = ? AND node_did = ?",
            (str(user_id)[:128], str(node_did)[:128]),
        )
        await self._db.commit()
        return bool(cur.rowcount)

    async def list_device_approvals(self, *, user_id: str) -> list[dict]:
        """Every node *user_id* has approved (the person's device list)."""
        assert self._db is not None
        rows = await (
            await self._db.execute(
                "SELECT node_did, approved_ts FROM sso_device_approvals "
                "WHERE user_id = ? ORDER BY approved_ts DESC",
                (str(user_id)[:128],),
            )
        ).fetchall()
        return [dict(r) for r in rows]