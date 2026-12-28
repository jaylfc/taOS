from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Iterable

from tinyagentos.base_store import BaseStore
from tinyagentos.device_scopes import default_scopes, effective_scopes, serialize_scopes

DEVICE_TOKEN_PREFIX = "taosdev_"

# Columns returned to internal callers (includes the secret scoped_token).
_FULL_COLS = (
    "device_id, user_id, platform, push_token, scoped_token, "
    "display_name, registered_at, last_seen, revoked, blocked, scopes"
)
# Columns safe to return to the owning user (no scoped_token).
_SAFE_COLS = (
    "device_id, user_id, platform, push_token, "
    "display_name, registered_at, last_seen, revoked, blocked, scopes"
)


def _push_hash(push_token: str) -> str:
    """Return the sha256 hex digest of a push token address."""
    return hashlib.sha256(push_token.encode()).hexdigest()


def _row(cols: str, values) -> dict:
    return dict(zip(cols.split(", "), values))


class DeviceStore(BaseStore):
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS devices (
        device_id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        platform TEXT NOT NULL,
        push_token TEXT NOT NULL DEFAULT '',
        cleared_push_hash TEXT NOT NULL DEFAULT '',
        scoped_token TEXT NOT NULL UNIQUE,
        display_name TEXT NOT NULL DEFAULT '',
        registered_at INTEGER NOT NULL DEFAULT (strftime('%s','now')),
        last_seen INTEGER NOT NULL DEFAULT (strftime('%s','now')),
        revoked INTEGER NOT NULL DEFAULT 0,
        blocked INTEGER NOT NULL DEFAULT 0,
        scopes TEXT
    );
    CREATE INDEX IF NOT EXISTS idx_devices_user ON devices(user_id);
    CREATE INDEX IF NOT EXISTS idx_devices_token ON devices(scoped_token);
    """

    async def _post_init(self) -> None:
        # `blocked` was added after the initial devices ship. Guarded ALTER so
        # existing databases gain it without a destructive migration (SQLite
        # lacks ADD COLUMN IF NOT EXISTS before 3.37). Mirrors decision_store.py.
        cols = {
            row[1]
            for row in await (
                await self._db.execute("PRAGMA table_info(devices)")
            ).fetchall()
        }
        if "blocked" not in cols:
            await self._db.execute(
                "ALTER TABLE devices ADD COLUMN blocked INTEGER NOT NULL DEFAULT 0"
            )
            await self._db.commit()
        # `cleared_push_hash` is the sha256 of a push token that was cleared
        # by the push service (410). Guarded ALTER for existing databases.
        if "cleared_push_hash" not in cols:
            await self._db.execute(
                "ALTER TABLE devices ADD COLUMN cleared_push_hash TEXT NOT NULL DEFAULT ''"
            )
            await self._db.commit()
        # `scopes` is nullable on purpose: NULL marks a token minted before
        # scopes existed (resolved by device_scopes.effective_scopes). No
        # backfill, and never '' as the marker ('' is an explicit empty set).
        if "scopes" not in cols:
            await self._db.execute("ALTER TABLE devices ADD COLUMN scopes TEXT")
            await self._db.commit()
        # An unpaired device used to stay as a revoked row with its push token,
        # name, rights and key. Nothing of it is kept now.
        await self._db.execute("DELETE FROM devices WHERE revoked = 1 AND blocked = 0")
        await self._db.execute(
            "UPDATE devices SET scopes = '', scoped_token = 'removed:' || device_id "
            "WHERE blocked = 1")
        await self._db.commit()

    async def paired_ids(self) -> set[str]:
        """The devices that are paired now: not removed and not blocked."""
        assert self._db is not None
        cur = await self._db.execute("SELECT device_id FROM devices WHERE revoked = 0")
        return {row[0] for row in await cur.fetchall()}

    async def register(
        self,
        *,
        user_id: str,
        platform: str,
        push_token: str = "",
        display_name: str = "",
        scopes: Iterable[str] | None = None,
    ) -> dict:
        assert self._db is not None
        # Every new mint stores an explicit list; None means the platform default.
        stored = serialize_scopes(default_scopes(platform) if scopes is None else scopes)
        device_id = uuid.uuid4().hex
        scoped_token = DEVICE_TOKEN_PREFIX + secrets.token_urlsafe(32)
        await self._db.execute(
            "INSERT INTO devices (device_id, user_id, platform, push_token, "
            "scoped_token, display_name, scopes) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (device_id, user_id, platform, push_token, scoped_token, display_name, stored),
        )
        await self._db.commit()
        got = await self.get(device_id)
        assert got is not None
        return got

    async def set_scopes(self, device_id: str, scopes: Iterable[str]) -> dict | None:
        """Replace a device's scope list. Unknown names raise ValueError."""
        assert self._db is not None
        stored = serialize_scopes(scopes)
        await self._db.execute(
            "UPDATE devices SET scopes = ? WHERE device_id = ?", (stored, device_id)
        )
        await self._db.commit()
        return await self.get(device_id)

    async def change_scope(self, device_id: str, scope: str, enabled: bool) -> dict | None:
        """Add or remove one right, keeping every other change made meanwhile.

        The write holds only if the stored list is still the one it was worked
        out from; otherwise it is worked out again. None for a device that is
        removed or blocked, also when that happens during the change.
        """
        assert self._db is not None
        while True:
            device = await self.get(device_id)
            if device is None or device["revoked"] or device["blocked"]:
                return None
            held = effective_scopes(device)
            stored = serialize_scopes(held | {scope} if enabled else held - {scope})
            cur = await self._db.execute(
                "UPDATE devices SET scopes = ? WHERE device_id = ? AND scopes IS ? "
                "AND revoked = 0 AND blocked = 0",
                (stored, device_id, device["scopes"]),
            )
            await self._db.commit()
            if cur.rowcount:
                return await self.get(device_id)

    async def get(self, device_id: str) -> dict | None:
        assert self._db is not None
        cur = await self._db.execute(
            f"SELECT {_FULL_COLS} FROM devices WHERE device_id = ?", (device_id,)
        )
        row = await cur.fetchone()
        return _row(_FULL_COLS, row) if row else None

    async def get_by_token(self, scoped_token: str) -> dict | None:
        assert self._db is not None
        cur = await self._db.execute(
            f"SELECT {_FULL_COLS} FROM devices WHERE scoped_token = ? "
            "AND revoked = 0 AND blocked = 0",
            (scoped_token,),
        )
        row = await cur.fetchone()
        return _row(_FULL_COLS, row) if row else None

    async def list_for_user(self, user_id: str) -> list[dict]:
        assert self._db is not None
        cur = await self._db.execute(
            f"SELECT {_SAFE_COLS} FROM devices WHERE user_id = ? "
            "AND (revoked = 0 OR blocked = 1) "
            "ORDER BY registered_at DESC, device_id DESC",
            (user_id,),
        )
        return [_row(_SAFE_COLS, r) for r in await cur.fetchall()]

    async def remove_user(self, user_id: str) -> int:
        """Delete every device of *user_id*, blocked ones included.

        Returns how many rows went. An empty user_id deletes nothing: rows
        with no person (old installs with a single password) are never swept
        by an account removal.
        """
        assert self._db is not None
        if not user_id:
            return 0
        cur = await self._db.execute("DELETE FROM devices WHERE user_id = ?", (user_id,))
        await self._db.commit()
        return cur.rowcount or 0

    async def list_deliverable(self) -> list[dict]:
        """Every registered device, across users, that may receive a push:
        not revoked and not blocked."""
        assert self._db is not None
        cur = await self._db.execute(
            f"SELECT {_SAFE_COLS} FROM devices WHERE revoked = 0 AND blocked = 0 "
            "ORDER BY registered_at DESC, device_id DESC"
        )
        return [_row(_SAFE_COLS, r) for r in await cur.fetchall()]

    async def update_push_token(self, device_id: str, push_token: str) -> dict | None:
        assert self._db is not None
        await self._db.execute(
            "UPDATE devices SET push_token = ?, "
            "cleared_push_hash = CASE WHEN ? != '' THEN '' ELSE cleared_push_hash END "
            "WHERE device_id = ? AND revoked = 0",
            (push_token, push_token, device_id),
        )
        await self._db.commit()
        return await self.get(device_id)

    async def clear_push_token(self, device_id: str, push_token: str) -> bool:
        """Drop a push token the push service reported as permanently dead.

        Scoped to the exact token that failed, so a device that re-registered a
        fresh token between the fan-out and the 410 response keeps the new one.
        The device row itself is kept: the device is still paired and still
        visible to its owner, it simply has no deliverable push token until it
        registers another. A blocked device keeps its token: that is how it is
        known when it asks again. Returns True when a row was cleared.
        """
        assert self._db is not None
        cleared = _push_hash(push_token)
        cur = await self._db.execute(
            "UPDATE devices SET push_token = '', cleared_push_hash = ? "
            "WHERE device_id = ? AND push_token = ? AND blocked = 0",
            (cleared, device_id, push_token),
        )
        await self._db.commit()
        return cur.rowcount > 0

    async def touch(self, device_id: str) -> None:
        assert self._db is not None
        await self._db.execute(
            "UPDATE devices SET last_seen = strftime('%s','now') WHERE device_id = ?",
            (device_id,),
        )
        await self._db.commit()

    async def revoke(self, device_id: str) -> bool:
        """Unpair: the row is deleted, key, push token, name and rights with it.
        A blocked device stays blocked."""
        assert self._db is not None
        cur = await self._db.execute(
            "DELETE FROM devices WHERE device_id = ? AND blocked = 0", (device_id,))
        await self._db.commit()
        return cur.rowcount > 0

    async def block(self, device_id: str) -> bool:
        """Block a device: its key and rights are gone and it may not register
        again. What stays is what the block needs and the owner reads: platform,
        name, push token and the hash of an address the push service cleared."""
        assert self._db is not None
        cur = await self._db.execute(
            "UPDATE devices SET revoked = 1, blocked = 1, scopes = '', "
            "scoped_token = 'removed:' || device_id "
            "WHERE device_id = ? AND blocked = 0",
            (device_id,),
        )
        await self._db.commit()
        return cur.rowcount > 0

    async def unblock(self, device_id: str) -> bool:
        """Lift a block. Nothing of the device is left after it, so it pairs
        again as a new one."""
        assert self._db is not None
        cur = await self._db.execute(
            "DELETE FROM devices WHERE device_id = ? AND blocked = 1", (device_id,))
        await self._db.commit()
        return cur.rowcount > 0

    async def find_blocked_by_push_token(self, user_id: str, push_token: str) -> str | None:
        """Return the device_id of a BLOCKED device for this user that shares
        the given push token, or None.

        NOTE: push_token is client-supplied on register. A well-behaved client
        re-sends the same APNs token it was paired with, so this check catches
        the common silent-re-pair case. But a caller that sends a DIFFERENT
        push token also slips past it -- this is defense-in-depth against
        silent re-pair, NOT a hard guarantee. The register route already
        requires the owner's auth, so the caller could simply call unblock
        instead; this gate only prevents the accidental case."""
        assert self._db is not None
        if not push_token:
            return None
        cleared = _push_hash(push_token)
        cur = await self._db.execute(
            "SELECT device_id FROM devices "
            "WHERE user_id = ? AND blocked = 1 AND "
            "(push_token = ? OR cleared_push_hash = ?)",
            (user_id, push_token, cleared),
        )
        row = await cur.fetchone()
        return row[0] if row else None
