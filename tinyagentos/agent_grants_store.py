from __future__ import annotations

"""Store for per-agent scope grants minted by the consent loop.

A grant records that an admin approved a specific scope for an external agent.
Phase 1 only writes tier='once' (single-decision, no expiry); the full
permission-tier system (time-boxed, project-scoped, always-allow, always-block)
is Phase 2, built on top of this table.

The Permissions app and the A2A bus read this table to check what an agent
may do.  ``list_active_grants`` is the feed @taOSmd polls later.
"""

import asyncio
import re
from datetime import datetime, timezone
from typing import Optional

import aiosqlite

from tinyagentos.base_store import BaseStore

def shelf_grant_active(g: dict) -> bool:
    """True if a shelf grant record has no expiry or expires in the future."""
    exp = g.get("expires_at")
    if not exp:
        return True
    try:
        return datetime.fromisoformat(exp) > datetime.now(timezone.utc)
    except ValueError:
        return False


SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_grants (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_id TEXT    NOT NULL,
    scope        TEXT    NOT NULL,
    tier         TEXT    NOT NULL DEFAULT 'once',
    project_id   TEXT,
    granted_at   TEXT    NOT NULL,
    expires_at   TEXT,
    UNIQUE (canonical_id, scope, project_id)
);
-- Which one-time grant set an identity was given; revoking leaves it here.
CREATE TABLE IF NOT EXISTS agent_grant_deliveries (
    canonical_id TEXT NOT NULL,
    grant_set    TEXT NOT NULL,
    PRIMARY KEY (canonical_id, grant_set)
);
"""


# Shelf grants (taOSmd memory access).  A record names ONE shelf in its own
# ``shelf`` field.  They live in their own table so no ordinary-grant reader
# (project gates, a2a_send, a2a_receive) can ever count one: the memory service
# makes the same split on its side.  ``memory:shelf`` is read and write on that
# shelf; ``memory:read`` is read only and is honoured for person tokens only.
SHELF_SCOPES = ("memory:shelf", "memory:read")
SHELF_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,62}$")

SHELF_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_shelf_grants (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_id TEXT NOT NULL,
    scope        TEXT NOT NULL,
    shelf        TEXT NOT NULL,
    granted_at   TEXT NOT NULL,
    expires_at   TEXT,
    UNIQUE (canonical_id, scope, shelf)
);
"""


def _row_to_dict(row: aiosqlite.Row) -> dict:
    return {k: row[k] for k in row.keys()}


class AgentGrantsStore(BaseStore):
    """Persistent store for per-agent scope grants."""

    SCHEMA = SCHEMA + SHELF_SCHEMA

    # Serializes the DELETE-then-INSERT-then-SELECT in add_grant. The 3-column
    # UNIQUE with a nullable project_id forces a non-atomic delete+insert
    # (INSERT OR REPLACE cannot dedup a NULL project_id), so two concurrent
    # same-key writes could interleave (one DELETE removes the other's row
    # before its SELECT-back, or the second INSERT hits the unique). The lock
    # makes each write atomic against the others on this single connection.
    _write_lock: asyncio.Lock

    async def init(self) -> None:
        await super().init()
        if self._db is not None:
            self._db.row_factory = aiosqlite.Row
        self._write_lock = asyncio.Lock()

    async def _post_init(self) -> None:
        """Upgrade an EXISTING database whose agent_grants table still has the
        old 2-column unique ``(canonical_id, scope)`` to the per-project
        3-column unique ``(canonical_id, scope, project_id)``.

        A table-level UNIQUE constraint cannot be ALTERed, so we do the standard
        SQLite rebuild dance (create new table, copy rows, drop old, rename).
        The copy is safe: the OLD unique guaranteed at most one row per
        (canonical_id, scope), so no duplicate-key conflict can arise under the
        new 3-column unique. Guarded so it only runs when the legacy constraint
        is present, making it idempotent on already-migrated DBs. This is a
        boot-path migration and must never crash an existing DB's init().
        """
        if self._db is None:  # pragma: no cover - defensive
            return

        # Detect the legacy 2-column unique by inspecting the table's SQL.
        # row_factory may not be set yet (init() sets it after super().init()),
        # so read the column positionally.
        cur = await self._db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='agent_grants'"
        )
        row = await cur.fetchone()
        sql = row[0] if row else ""
        # Legacy DDL ends the table constraint with UNIQUE (canonical_id, scope)
        # and lacks the project_id column in the unique list. The fresh SCHEMA
        # contains "UNIQUE (canonical_id, scope, project_id)".
        if "UNIQUE (canonical_id, scope, project_id)" in sql:
            return  # already migrated

        async with self._db.cursor() as cur2:
            await cur2.execute("SELECT name FROM pragma_table_info('agent_grants')")
            cols = {r[0] for r in await cur2.fetchall()}
        if "project_id" not in cols:  # pragma: no cover - defensive
            return  # current schema already applied by SCHEMA; nothing to do

        await self._db.execute("BEGIN")
        try:
            await self._db.execute(
                """
                CREATE TABLE agent_grants_new (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    canonical_id TEXT    NOT NULL,
                    scope        TEXT    NOT NULL,
                    tier         TEXT    NOT NULL DEFAULT 'once',
                    project_id   TEXT,
                    granted_at   TEXT    NOT NULL,
                    expires_at   TEXT,
                    UNIQUE (canonical_id, scope, project_id)
                );
                """
            )
            await self._db.execute(
                """
                INSERT INTO agent_grants_new
                    (id, canonical_id, scope, tier, project_id, granted_at, expires_at)
                SELECT id, canonical_id, scope, tier, project_id, granted_at, expires_at
                FROM agent_grants;
                """
            )
            await self._db.execute("DROP TABLE agent_grants")
            await self._db.execute(
                "ALTER TABLE agent_grants_new RENAME TO agent_grants"
            )
            await self._db.commit()
        except Exception:
            await self._db.rollback()
            raise

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    async def add_grant(
        self,
        canonical_id: str,
        scope: str,
        *,
        tier: str = "once",
        project_id: Optional[str] = None,
        expires_at: Optional[str] = None,
        renew: bool = False,
    ) -> dict:
        """Insert or replace a grant for (canonical_id, scope, project_id).

        The 3-column UNIQUE key treats NULL project_id as distinct, so a bare
        ``INSERT OR REPLACE`` would NOT replace an existing NULL-project_id row
        (it would append a second one). We make re-approval idempotent by
        explicitly deleting the matching key (NULL-safe via IS) before inserting.

        ``expires_at`` is preserved under the ``renew`` rule: a bound, once set,
        is never silently dropped or lengthened. When ``renew=False`` (the
        default) the stored row keeps the *earlier* of the existing and new
        ``expires_at``. ``renew=True`` allows the caller to explicitly extend or
        replace the bound.
        """
        if self._db is None:
            raise RuntimeError("AgentGrantsStore not initialised — call init() first")

        now = datetime.now(timezone.utc).isoformat()
        # Serialize the delete+insert+select so two concurrent same-key writes
        # cannot interleave (which would either drop each other's row before the
        # SELECT-back returns None, or collide on the UNIQUE at INSERT).
        async with self._write_lock:
            # Read the existing row before deleting so the renew rule can
            # preserve the earlier bound.
            existing_row = await (
                await self._db.execute(
                    "SELECT expires_at FROM agent_grants "
                    "WHERE canonical_id = ? AND scope = ? AND project_id IS ?",
                    (canonical_id, scope, project_id),
                )
            ).fetchone()
            existing_expires = (
                existing_row["expires_at"] if existing_row else None
            )

            if renew:
                effective_expires = expires_at
            else:
                # Keep the earlier bound: if either side is unbounded (None),
                # keep the other side's bound. If both are bounded, keep the
                # earlier instant.
                if existing_expires is None:
                    effective_expires = expires_at
                elif expires_at is None:
                    effective_expires = existing_expires
                else:
                    existing_dt = datetime.fromisoformat(existing_expires)
                    new_dt = datetime.fromisoformat(expires_at)
                    if existing_dt <= datetime.now(timezone.utc):
                        # Existing row is already expired: a fresh bounded
                        # re-approval replaces the dead bound. An unbounded
                        # call (expires_at is None) is handled above.
                        effective_expires = expires_at
                    elif existing_dt <= new_dt:
                        effective_expires = existing_expires
                    else:
                        effective_expires = expires_at

            # Remove any existing row for the exact key first (NULL-safe match).
            await self._db.execute(
                "DELETE FROM agent_grants "
                "WHERE canonical_id = ? AND scope = ? AND project_id IS ?",
                (canonical_id, scope, project_id),
            )
            await self._db.execute(
                """
                INSERT INTO agent_grants
                    (canonical_id, scope, tier, project_id, granted_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (canonical_id, scope, tier, project_id, now, effective_expires),
            )
            await self._db.commit()
            row = await (
                await self._db.execute(
                    # Select by the full 3-column key. project_id is nullable, so
                    # match NULL with IS (a plain ``=`` would never match NULL).
                    "SELECT * FROM agent_grants "
                    "WHERE canonical_id = ? AND scope = ? AND project_id IS ?",
                    (canonical_id, scope, project_id),
                )
            ).fetchone()
        return _row_to_dict(row)  # type: ignore[return-value]

    async def deliver_set_once(
        self, canonical_id: str, grant_set: str, scopes: tuple[str, ...]
    ) -> None:
        """Give *scopes* and record *grant_set* as delivered, in one transaction.
        Does nothing when it is recorded already, so a revoked scope stays gone."""
        now = datetime.now(timezone.utc).isoformat()
        async with self._write_lock:
            try:
                cur = await self._db.execute(
                    "INSERT OR IGNORE INTO agent_grant_deliveries VALUES (?, ?)", (canonical_id, grant_set))
                for scope in scopes if cur.rowcount else ():
                    await self._db.execute(
                        "INSERT INTO agent_grants (canonical_id, scope, granted_at) "
                        "SELECT ?1, ?2, ?3 WHERE NOT EXISTS (SELECT 1 FROM agent_grants "
                        "WHERE canonical_id = ?1 AND scope = ?2 AND project_id IS NULL)", (canonical_id, scope, now))
                await self._db.commit()
            except BaseException:
                await self._db.rollback()
                raise

    # ------------------------------------------------------------------
    # Revoke
    # ------------------------------------------------------------------

    async def revoke_grant(
        self,
        canonical_id: str,
        scope: str,
        *,
        project_id: Optional[str] = None,
    ) -> bool:
        """Delete the grant for the exact (canonical_id, scope, project_id) key.

        NULL-safe on ``project_id`` (``IS``), so a global grant (project_id NULL)
        and a project-bound grant of the same scope are distinct targets:
        revoking one never removes the other.

        Returns True when a row was removed and False when no such grant existed,
        so callers report the real outcome instead of assuming success. Revoking
        is scoped to this one key: the same scope on another project and the
        identity's other scopes are left untouched.
        """
        if self._db is None:
            raise RuntimeError(
                "AgentGrantsStore not initialised — call init() first"
            )
        # Same lock as add_grant: a revoke racing an add of the same key must not
        # interleave with the add's delete+insert+select-back.
        async with self._write_lock:
            cursor = await self._db.execute(
                "DELETE FROM agent_grants "
                "WHERE canonical_id = ? AND scope = ? AND project_id IS ?",
                (canonical_id, scope, project_id),
            )
            await self._db.commit()
            removed = cursor.rowcount
        return removed > 0

    async def revoke_all_for_project(
        self, canonical_id: str, project_id: str
    ) -> list[str]:
        """Delete every grant *canonical_id* holds that is bound to *project_id*.

        The common case ("this job is finished, drop the agent from this
        project"). Grants on OTHER projects and the identity's global grants
        (project_id NULL) are left alone — a revoke is never an identity-wide
        wipe; ``agent_registry_store.revoke`` remains the only way to kill the
        whole identity.

        Returns the sorted scopes actually removed, so the caller can report
        exactly what it undid. ``project_id`` must be a real project id: a blank
        value is rejected rather than broadening the DELETE to the identity's
        global grants (fail closed).
        """
        if not project_id:
            raise ValueError("project_id is required to revoke project grants")
        if self._db is None:
            raise RuntimeError(
                "AgentGrantsStore not initialised — call init() first"
            )
        async with self._write_lock:
            cursor = await self._db.execute(
                "SELECT DISTINCT scope FROM agent_grants "
                "WHERE canonical_id = ? AND project_id = ?",
                (canonical_id, project_id),
            )
            scopes = sorted({row[0] for row in await cursor.fetchall()})
            if not scopes:
                return []
            await self._db.execute(
                "DELETE FROM agent_grants "
                "WHERE canonical_id = ? AND project_id = ?",
                (canonical_id, project_id),
            )
            await self._db.commit()
        return scopes

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def list_grants(self, canonical_id: str) -> list[dict]:
        """Return all grants for *canonical_id*."""
        if self._db is None:
            raise RuntimeError("AgentGrantsStore not initialised")
        async with self._write_lock:  # never show a write that is rolled back
            cursor = await self._db.execute(
                "SELECT * FROM agent_grants WHERE canonical_id = ? ORDER BY granted_at",
                (canonical_id,),
            )
            return [_row_to_dict(r) for r in await cursor.fetchall()]

    async def list_active_grants(self) -> list[dict]:
        """Return all grants that are not yet expired.

        Grants without an expiry (expires_at IS NULL) are always active.
        Grants with a future expiry (expires_at > now) are also active.
        Expired grants (expires_at <= now) are excluded.
        """
        if self._db is None:
            raise RuntimeError("AgentGrantsStore not initialised")
        now = datetime.now(timezone.utc).isoformat()
        async with self._write_lock:  # as in list_grants
            cursor = await self._db.execute(
                "SELECT * FROM agent_grants WHERE expires_at IS NULL OR expires_at > ? "
                "ORDER BY canonical_id, scope",
                (now,),
            )
            return [_row_to_dict(r) for r in await cursor.fetchall()]

    # ------------------------------------------------------------------
    # Shelf grants (memory service)
    # ------------------------------------------------------------------

    @staticmethod
    def _shelf_record(row) -> dict:
        d = _row_to_dict(row)
        # Feed shape the memory service reads: shelf grants are never project
        # bound and carry no tier of their own.
        d["project_id"] = None
        d["tier"] = "once"
        return d

    async def add_shelf_grant(
        self,
        canonical_id: str,
        scope: str,
        shelf: str,
        *,
        expires_at: Optional[str] = None,
    ) -> dict:
        """Grant *canonical_id* ``memory:shelf`` or ``memory:read`` on one shelf.

        ``shelf`` must be a well-formed taOSmd shelf name: the service reads a
        record with a missing or invalid shelf as granting nothing, so one is
        refused here instead of being stored as a silent no-op.
        """
        if self._db is None:
            raise RuntimeError("AgentGrantsStore not initialised — call init() first")
        if scope not in SHELF_SCOPES:
            raise ValueError(f"scope must be one of {SHELF_SCOPES}")
        if not isinstance(shelf, str) or not SHELF_NAME_RE.fullmatch(shelf):
            raise ValueError("invalid shelf name")
        if not canonical_id:
            raise ValueError("canonical_id required")
        now = datetime.now(timezone.utc).isoformat()
        async with self._write_lock:
            await self._db.execute(
                "INSERT INTO agent_shelf_grants (canonical_id, scope, shelf, granted_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (canonical_id, scope, shelf) DO UPDATE SET expires_at = excluded.expires_at",
                (canonical_id, scope, shelf, now, expires_at),
            )
            await self._db.commit()
            row = await (
                await self._db.execute(
                    "SELECT * FROM agent_shelf_grants WHERE canonical_id = ? AND scope = ? AND shelf = ?",
                    (canonical_id, scope, shelf),
                )
            ).fetchone()
        return self._shelf_record(row)

    async def revoke_shelf_grant(self, canonical_id: str, scope: str, shelf: str) -> bool:
        """Delete one exact shelf grant.  True when a row was removed."""
        if self._db is None:
            raise RuntimeError("AgentGrantsStore not initialised")
        async with self._write_lock:
            cur = await self._db.execute(
                "DELETE FROM agent_shelf_grants WHERE canonical_id = ? AND scope = ? AND shelf = ?",
                (canonical_id, scope, shelf),
            )
            await self._db.commit()
        return cur.rowcount > 0

    async def revoke_shelf_grants_on_shelf(self, scope: str, shelf: str) -> int:
        """Delete every grant of *scope* on *shelf* (any holder)."""
        if self._db is None:
            raise RuntimeError("AgentGrantsStore not initialised")
        async with self._write_lock:
            cur = await self._db.execute(
                "DELETE FROM agent_shelf_grants WHERE scope = ? AND shelf = ?", (scope, shelf)
            )
            await self._db.commit()
        return cur.rowcount

    async def revoke_all_shelf_grants(self, canonical_id: str) -> int:
        """Delete every shelf grant *canonical_id* holds."""
        if self._db is None:
            raise RuntimeError("AgentGrantsStore not initialised")
        async with self._write_lock:
            cur = await self._db.execute(
                "DELETE FROM agent_shelf_grants WHERE canonical_id = ?", (canonical_id,)
            )
            await self._db.commit()
        return cur.rowcount

    async def list_shelf_grants(self, canonical_id: str) -> list[dict]:
        """All shelf grants held by *canonical_id* (expired included)."""
        if self._db is None:
            raise RuntimeError("AgentGrantsStore not initialised")
        cur = await self._db.execute(
            "SELECT * FROM agent_shelf_grants WHERE canonical_id = ? ORDER BY scope, shelf",
            (canonical_id,),
        )
        return [self._shelf_record(r) for r in await cur.fetchall()]

    async def list_active_shelf_grants(self) -> list[dict]:
        """Every unexpired shelf grant, in the shape of the grants feed."""
        if self._db is None:
            raise RuntimeError("AgentGrantsStore not initialised")
        now = datetime.now(timezone.utc).isoformat()
        cur = await self._db.execute(
            "SELECT * FROM agent_shelf_grants WHERE expires_at IS NULL OR expires_at > ? "
            "ORDER BY canonical_id, scope, shelf",
            (now,),
        )
        return [self._shelf_record(r) for r in await cur.fetchall()]
