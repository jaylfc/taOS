"""The screensaver's rows in the cluster-SSO store (tsk-ygd2aw).

One row per computer account and person: whether its screensaver may show that
person's agents, and how much of them while open and while locked. The person
is part of the key, so a computer account that is linked to somebody else
later starts from the defaults and inherits nothing.

A new row shows everything, also while the computer is locked; the person can
show less in Settings.

Mixed into ``ClusterSsoStore`` (sso_store.py).
"""
from __future__ import annotations

import time

LEVELS = ("all", "names", "none")

SAVER_SCHEMA = """
CREATE TABLE IF NOT EXISTS sso_node_savers (
    node_did     TEXT NOT NULL,
    local_uid    INTEGER NOT NULL,
    user_id      TEXT NOT NULL,
    shown        INTEGER NOT NULL DEFAULT 1,
    last_seen    REAL NOT NULL DEFAULT 0,
    open_level   TEXT NOT NULL DEFAULT 'all',
    locked_level TEXT NOT NULL DEFAULT 'all',
    -- 1 = the person set locked_level since this column exists. While it is
    -- missing, _ensure_saver_columns looks at the older rows, once.
    locked_chosen INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (node_did, local_uid, user_id)
);
"""

_KEY = "node_did = ? AND local_uid = ? AND user_id = ?"


def level_for(row: dict | None, *, locked: bool) -> str:
    """The level the server applies. No row or an unknown value is ``none``."""
    level = (row or {}).get("locked_level" if locked else "open_level")
    return level if level in LEVELS else "none"


class SaverSsoMixin:
    _db: object

    async def _ensure_saver_columns(self) -> None:
        """The level columns, on a table written before they existed, and the
        locked level of rows from when a new row started with ``none``."""
        assert self._db is not None, "store not initialised"
        cols = {r[1] for r in await (await self._db.execute("PRAGMA table_info(sso_node_savers)")).fetchall()}
        if "open_level" not in cols:
            await self._db.execute("ALTER TABLE sso_node_savers ADD COLUMN open_level TEXT NOT NULL DEFAULT 'all'")
        if "locked_level" not in cols:
            await self._db.execute("ALTER TABLE sso_node_savers ADD COLUMN locked_level TEXT NOT NULL DEFAULT 'all'")
        if "locked_chosen" not in cols:
            # Once, in one transaction with the column: a row whose person never
            # changed a switch (no audit line) gets the default of today. The
            # audit has no account number, so a change for one account of a
            # computer keeps all rows of that person there; and once old lines
            # were trimmed (the first id is gone) nobody can tell whose they
            # were, so all rows stay private.
            await self._db.execute(
                "UPDATE sso_node_savers SET locked_level = 'all' WHERE locked_level = 'none' AND NOT EXISTS ("
                "SELECT 1 FROM sso_audit a WHERE a.outcome = 'saver_settings' "
                "AND a.node_did = sso_node_savers.node_did AND a.user_id = sso_node_savers.user_id) "
                "AND COALESCE((SELECT MIN(id) FROM sso_audit), 1) = 1")
            await self._db.execute("ALTER TABLE sso_node_savers ADD COLUMN locked_chosen INTEGER NOT NULL DEFAULT 0")
        await self._db.commit()

    async def saver_seen(self, *, node_did: str, local_uid: int, user_id: str) -> None:
        """Make the row when it is new, with the defaults, and note the time."""
        assert self._db is not None, "store not initialised"
        # The level is written out: an older table keeps its old column default.
        await self._db.execute(
            "INSERT INTO sso_node_savers (node_did, local_uid, user_id, last_seen, locked_level) "
            "VALUES (?, ?, ?, ?, 'all') "
            "ON CONFLICT(node_did, local_uid, user_id) DO UPDATE SET last_seen = excluded.last_seen",
            (node_did, int(local_uid), str(user_id)[:128], time.time()),
        )
        await self._db.commit()

    async def get_saver(self, *, node_did: str, local_uid: int, user_id: str) -> dict | None:
        assert self._db is not None, "store not initialised"
        row = await (await self._db.execute(
            f"SELECT * FROM sso_node_savers WHERE {_KEY}", (node_did, int(local_uid), str(user_id)[:128]),
        )).fetchone()
        return dict(row) if row else None

    async def list_savers(self, *, user_id: str) -> list[dict]:
        assert self._db is not None, "store not initialised"
        rows = await (await self._db.execute(
            "SELECT * FROM sso_node_savers WHERE user_id = ? ORDER BY node_did, local_uid",
            (str(user_id)[:128],),
        )).fetchall()
        return [dict(r) for r in rows]

    async def set_saver(self, *, node_did: str, local_uid: int, user_id: str, shown: bool | None = None,
                        open_level: str | None = None, locked_level: str | None = None) -> bool:
        """Change the person's own row. False when there is none."""
        assert self._db is not None, "store not initialised"
        if any(v is not None and v not in LEVELS for v in (open_level, locked_level)):
            raise ValueError("unknown level")
        cur = await self._db.execute(
            "UPDATE sso_node_savers SET shown = COALESCE(?, shown), open_level = COALESCE(?, open_level), "
            f"locked_level = COALESCE(?, locked_level), locked_chosen = MAX(locked_chosen, ?) WHERE {_KEY}",
            (None if shown is None else int(shown), open_level, locked_level, int(locked_level is not None),
             node_did, int(local_uid), str(user_id)[:128]),
        )
        await self._db.commit()
        return bool(cur.rowcount)

    async def forget_saver_user(self, *, user_id: str) -> None:
        """Account removal: the person's computer links, opt-ins and screensaver rows."""
        assert self._db is not None, "store not initialised"
        if not user_id:
            return
        for table in ("sso_node_links", "sso_device_approvals", "sso_node_savers"):
            await self._db.execute(f"DELETE FROM {table} WHERE user_id = ?", (str(user_id)[:128],))
        await self._db.commit()
