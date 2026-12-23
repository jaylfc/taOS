"""``storage_areas``: the filesystems a person has adopted (phase 1a)."""
from __future__ import annotations

import json
import sqlite3
import time

from tinyagentos.base_store import BaseStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS storage_areas (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    mount_point TEXT NOT NULL,
    fstype      TEXT NOT NULL,
    encrypted   INTEGER NOT NULL DEFAULT 0,
    content     TEXT NOT NULL DEFAULT '[]',
    created_at  REAL NOT NULL
);
"""


class AlreadyAdopted(Exception):
    """The area id is already recorded."""


def _row(r) -> dict:
    return {
        "id": r[0], "name": r[1], "mount_point": r[2], "fstype": r[3],
        "encrypted": bool(r[4]), "content": json.loads(r[5]), "created_at": r[6],
    }


class StorageAreaStore(BaseStore):
    SCHEMA = SCHEMA

    async def adopt(self, *, area_id: str, name: str, mount_point: str, fstype: str,
                    encrypted: bool, content: list[str]) -> dict:
        # BEGIN IMMEDIATE (inside _immediate_write): the insert takes the write lock
        # up front, so two adopts at the same moment queue on this store's write
        # lock instead of both passing a pre-check and one losing the row. The loser
        # gets a clean AlreadyAdopted, never a silently dropped adopt.
        async def _insert():
            await self._db.execute(
                "INSERT INTO storage_areas (id, name, mount_point, fstype, encrypted, content, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (area_id, name, mount_point, fstype, int(encrypted), json.dumps(content), time.time()),
            )

        try:
            await self._immediate_write(_insert, what="storage_areas.adopt")
        except BaseException as exc:
            # A failed insert must never leave a write transaction open.
            await self._rollback_safe("storage_areas.adopt")
            if isinstance(exc, sqlite3.IntegrityError):
                raise AlreadyAdopted(area_id) from exc
            raise
        return await self.get(area_id)

    async def get(self, area_id: str) -> dict | None:
        cur = await self._db.execute(
            "SELECT id, name, mount_point, fstype, encrypted, content, created_at"
            " FROM storage_areas WHERE id = ?", (area_id,))
        row = await cur.fetchone()
        return _row(row) if row else None

    async def list(self) -> list[dict]:
        cur = await self._db.execute(
            "SELECT id, name, mount_point, fstype, encrypted, content, created_at"
            " FROM storage_areas ORDER BY created_at")
        return [_row(r) for r in await cur.fetchall()]
