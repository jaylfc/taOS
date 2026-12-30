"""Node sign-in tables for the cluster-SSO store (tsk-4j6xcg).

A paired cluster WORKER node (taosdesktop, the phone) vouches for the person
logged in on it. The controller keeps who that person is: a kernel uid on a
node is linked to a controller account here, never chosen by the node.

Node identity is ``worker:<name>:<fp>`` where ``fp`` is a prefix of the
sha256 of the node's pairing key, so every link, opt-in and session is bound
to the key: a re-paired name gets a new fp and inherits nothing.

Mixed into ``ClusterSsoStore`` (sso_store.py) so one database and one
connection hold the whole cluster-SSO state.
"""
from __future__ import annotations

import sqlite3
import time

NODE_SCHEMA = """
CREATE TABLE IF NOT EXISTS sso_node_links (
    node_did   TEXT NOT NULL,
    local_uid  INTEGER NOT NULL,
    user_id    TEXT NOT NULL,
    linked_ts  REAL NOT NULL,
    PRIMARY KEY (node_did, local_uid)
);

-- One link request per (node, uid): the dedup key for the owner Decision.
-- status: pending | denied. An approved request becomes a link row and is
-- deleted; a denied one stays denied until cleared (no new Decision).
CREATE TABLE IF NOT EXISTS sso_node_link_requests (
    node_did     TEXT NOT NULL,
    local_uid    INTEGER NOT NULL,
    local_user   TEXT NOT NULL DEFAULT '',
    user_id      TEXT NOT NULL,
    decision_id  TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending',
    created_ts   REAL NOT NULL,
    PRIMARY KEY (node_did, local_uid)
);

-- Single-use request nonces, pruned past the HMAC skew window.
CREATE TABLE IF NOT EXISTS sso_node_nonces (
    node_did  TEXT NOT NULL,
    nonce     TEXT NOT NULL,
    ts        REAL NOT NULL,
    PRIMARY KEY (node_did, nonce)
);
"""

#: Nonces older than this are pruned; the HMAC gate refuses timestamps further
#: off than 300 s, so an older nonce can never be replayed anyway.
NONCE_WINDOW_SECS = 300


def _like_prefix(prefix: str) -> str:
    return prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class NodeSsoMixin:
    """Link, link-request, nonce and per-node revocation helpers."""

    _db: object
    _device_lock: object

    async def _ensure_kind_column(self) -> None:
        """Add sso_sessions.kind on a database written before this change."""
        assert self._db is not None, "store not initialised"
        cols = {r[1] for r in await (await self._db.execute("PRAGMA table_info(sso_sessions)")).fetchall()}
        if "kind" not in cols:
            await self._db.execute("ALTER TABLE sso_sessions ADD COLUMN kind TEXT NOT NULL DEFAULT ''")
            await self._db.commit()

    # ---- links ------------------------------------------------------------
    async def get_node_link(self, *, node_did: str, local_uid: int) -> str | None:
        assert self._db is not None, "store not initialised"
        row = await (await self._db.execute(
            "SELECT user_id FROM sso_node_links WHERE node_did = ? AND local_uid = ?",
            (node_did, int(local_uid)),
        )).fetchone()
        return row[0] if row else None

    async def set_node_link(self, *, node_did: str, local_uid: int, user_id: str) -> None:
        assert self._db is not None, "store not initialised"
        await self._db.execute(
            "INSERT OR REPLACE INTO sso_node_links (node_did, local_uid, user_id, linked_ts) VALUES (?, ?, ?, ?)",
            (node_did, int(local_uid), str(user_id)[:128], time.time()),
        )
        await self._db.commit()

    async def has_node_link_for_user(self, *, node_did: str, user_id: str) -> bool:
        """True when some account on *node_did* is linked to *user_id*."""
        assert self._db is not None, "store not initialised"
        row = await (await self._db.execute(
            "SELECT 1 FROM sso_node_links WHERE node_did = ? AND user_id = ? LIMIT 1",
            (node_did, str(user_id)[:128]),
        )).fetchone()
        return row is not None

    async def list_node_links_for_user(self, *, user_id: str) -> list[dict]:
        """Every node link belonging to *user_id*."""
        assert self._db is not None, "store not initialised"
        rows = await (await self._db.execute(
            "SELECT node_did, local_uid, user_id, linked_ts "
            "FROM sso_node_links WHERE user_id = ?",
            (str(user_id)[:128],),
        )).fetchall()
        return [dict(r) for r in rows]

    async def remove_node_links_for_user(self, *, node_did: str, user_id: str) -> None:
        """Drop *user_id*'s links (and pending requests) on *node_did*."""
        assert self._db is not None, "store not initialised"
        await self._db.execute(
            "DELETE FROM sso_node_links WHERE node_did = ? AND user_id = ?",
            (node_did, str(user_id)[:128]),
        )
        await self._db.execute(
            "DELETE FROM sso_node_link_requests WHERE node_did = ? AND user_id = ?",
            (node_did, user_id),
        )
        await self._db.commit()

    async def accept_link_request(self, *, node_did: str, local_uid: int, user_id: str,
                                  decision_id: str) -> bool:
        """Turn an approved request into the approval and the link. False when
        the request is gone: the device was removed since it was read."""
        async with self._device_lock:
            req = await self.get_link_request(node_did=node_did, local_uid=local_uid)
            if req is None or req["decision_id"] != decision_id or req["user_id"] != user_id:
                return False
            await self.approve_device(user_id=user_id, node_did=node_did)
            await self.set_node_link(node_did=node_did, local_uid=local_uid, user_id=user_id)
            await self.drop_link_request(node_did=node_did, local_uid=local_uid)
            return True

    async def forget_device(self, *, node_did: str, user_id: str) -> None:
        """Drop *user_id*'s approval, links and requests of *node_did* in one go."""
        async with self._device_lock:
            await self.remove_device_approval(user_id=user_id, node_did=node_did)
            await self.remove_node_links_for_user(node_did=node_did, user_id=user_id)

    async def live_sessions_for_user(self, *, user_id: str) -> list[dict]:
        """Every session row of *user_id* that nobody has ended: node and token.
        One that ran out by itself is still in here."""
        assert self._db is not None, "store not initialised"
        rows = await (await self._db.execute(
            "SELECT node_did, token FROM sso_sessions WHERE user_id = ? AND revoked_ts IS NULL", (user_id,),
        )).fetchall()
        return [dict(r) for r in rows]

    async def others_use_node(self, *, node_did: str, user_id: str) -> bool:
        """True when someone other than *user_id* is linked to or has approved *node_did*."""
        assert self._db is not None, "store not initialised"
        row = await (await self._db.execute(
            "SELECT 1 FROM sso_node_links WHERE node_did = ? AND user_id != ? LIMIT 1",
            (node_did, str(user_id)[:128]),
        )).fetchone()
        if row is not None:
            return True
        row = await (await self._db.execute(
            "SELECT 1 FROM sso_device_approvals WHERE node_did = ? AND user_id != ? LIMIT 1",
            (str(node_did)[:128], str(user_id)[:128]),
        )).fetchone()
        return row is not None

    async def latest_issue_ts(self, *, node_did: str, user_id: str) -> float | None:
        """Newest issued session timestamp through *node_did* for *user_id*."""
        assert self._db is not None, "store not initialised"
        row = await (await self._db.execute(
            "SELECT MAX(issued_ts) FROM sso_sessions WHERE node_did = ? AND user_id = ?",
            (node_did, user_id),
        )).fetchone()
        return row[0] if row is not None and row[0] is not None else None

    async def node_for_session(self, *, token: str) -> str | None:
        """The node a live session was issued through, or None."""
        assert self._db is not None, "store not initialised"
        row = await (await self._db.execute(
            "SELECT node_did FROM sso_sessions WHERE token = ? AND revoked_ts IS NULL", (token,),
        )).fetchone()
        return row[0] if row else None

    # ---- link requests (the owner Decision) -------------------------------
    async def get_link_request(self, *, node_did: str, local_uid: int) -> dict | None:
        assert self._db is not None, "store not initialised"
        row = await (await self._db.execute(
            "SELECT node_did, local_uid, local_user, user_id, decision_id, status, created_ts "
            "FROM sso_node_link_requests WHERE node_did = ? AND local_uid = ?",
            (node_did, int(local_uid)),
        )).fetchone()
        return dict(row) if row else None

    async def add_link_request(self, *, node_did: str, local_uid: int, local_user: str,
                               user_id: str, decision_id: str) -> None:
        assert self._db is not None, "store not initialised"
        await self._db.execute(
            "INSERT OR REPLACE INTO sso_node_link_requests "
            "(node_did, local_uid, local_user, user_id, decision_id, status, created_ts) "
            "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
            (node_did, int(local_uid), str(local_user)[:64], user_id, decision_id, time.time()),
        )
        await self._db.commit()

    async def set_link_request_status(self, *, node_did: str, local_uid: int, status: str) -> None:
        assert self._db is not None, "store not initialised"
        await self._db.execute(
            "UPDATE sso_node_link_requests SET status = ? WHERE node_did = ? AND local_uid = ?",
            (status, node_did, int(local_uid)),
        )
        await self._db.commit()

    async def drop_link_request(self, *, node_did: str, local_uid: int) -> None:
        assert self._db is not None, "store not initialised"
        await self._db.execute(
            "DELETE FROM sso_node_link_requests WHERE node_did = ? AND local_uid = ?",
            (node_did, int(local_uid)),
        )
        await self._db.commit()

    # ---- replay guard -----------------------------------------------------
    async def use_nonce(self, *, node_did: str, nonce: str) -> bool:
        """Record a single-use nonce. False when it was already used."""
        assert self._db is not None, "store not initialised"
        now = time.time()
        await self._db.execute("DELETE FROM sso_node_nonces WHERE ts < ?", (now - NONCE_WINDOW_SECS,))
        try:
            await self._db.execute(
                "INSERT INTO sso_node_nonces (node_did, nonce, ts) VALUES (?, ?, ?)",
                (node_did, str(nonce)[:128], now),
            )
        except sqlite3.IntegrityError:
            await self._db.commit()
            return False
        await self._db.commit()
        return True

    # ---- per-node revocation ---------------------------------------------
    async def node_of_live_token(self, *, token: str, user_id: str) -> str | None:
        """The node a live (not revoked) session of *user_id* was issued through."""
        assert self._db is not None, "store not initialised"
        row = await (await self._db.execute(
            "SELECT node_did FROM sso_sessions WHERE token = ? AND user_id = ? AND revoked_ts IS NULL",
            (token, user_id),
        )).fetchone()
        return row[0] if row else None

    async def live_tokens_by_node_prefix(self, prefix: str) -> list[str]:
        """Live session tokens issued through any node_did starting with *prefix*."""
        assert self._db is not None, "store not initialised"
        rows = await (await self._db.execute(
            "SELECT token FROM sso_sessions WHERE revoked_ts IS NULL AND node_did LIKE ? ESCAPE '\\'",
            (_like_prefix(prefix),),
        )).fetchall()
        return [r[0] for r in rows]

    async def forget_node_prefix(self, prefix: str) -> None:
        """Drop every link, link request and opt-in of the nodes under *prefix*."""
        assert self._db is not None, "store not initialised"
        like = _like_prefix(prefix)
        async with self._device_lock:
            for table in ("sso_node_links", "sso_node_link_requests", "sso_device_approvals", "sso_node_savers"):
                await self._db.execute(f"DELETE FROM {table} WHERE node_did LIKE ? ESCAPE '\\'", (like,))
            await self._db.commit()
