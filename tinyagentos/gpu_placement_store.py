"""SQLite store for GPU placement records (see ``gpu_placement``)."""

from __future__ import annotations

import json
import time

from tinyagentos.base_store import BaseStore
from tinyagentos.gpu_placement import (
    ANY,
    GpuPlacement,
    default_placement,
    make_placement,
)
from tinyagentos.gpu_probe import GpuDevice

SCHEMA = """
CREATE TABLE IF NOT EXISTS gpu_placement (
    kind           TEXT NOT NULL,
    subject_id     TEXT NOT NULL,
    gpus           TEXT NOT NULL DEFAULT '"any"',
    ram_limit_mib  INTEGER,
    updated_at     REAL NOT NULL,
    PRIMARY KEY (kind, subject_id)
);
"""


class GpuPlacementStore(BaseStore):
    """Stored placement per subject. No row reads as "any card, no cap"."""

    SCHEMA = SCHEMA

    async def get(self, kind: str, subject_id: str) -> GpuPlacement:
        """The stored placement, or the default when none is stored."""
        async with self._db.execute(
            "SELECT gpus, ram_limit_mib FROM gpu_placement "
            "WHERE kind = ? AND subject_id = ?",
            (kind, subject_id),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return default_placement(kind, subject_id)
        return make_placement(kind, subject_id, json.loads(row[0]), row[1])

    async def set(
        self,
        kind: str,
        subject_id: str,
        gpus: object = ANY,
        ram_limit_mib: int | None = None,
    ) -> GpuPlacement:
        """Validate and store a placement; returns what was stored."""
        placement = make_placement(kind, subject_id, gpus, ram_limit_mib)
        stored = placement.gpus if placement.is_any else list(placement.gpus)
        await self._db.execute(
            "INSERT INTO gpu_placement "
            "(kind, subject_id, gpus, ram_limit_mib, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(kind, subject_id) DO UPDATE SET "
            "gpus = excluded.gpus, ram_limit_mib = excluded.ram_limit_mib, "
            "updated_at = excluded.updated_at",
            (kind, subject_id, json.dumps(stored), placement.ram_limit_mib, time.time()),
        )
        await self._db.commit()
        return placement

    async def delete(self, kind: str, subject_id: str) -> bool:
        """Drop a stored placement (back to the default). True if one existed."""
        cur = await self._db.execute(
            "DELETE FROM gpu_placement WHERE kind = ? AND subject_id = ?",
            (kind, subject_id),
        )
        await self._db.commit()
        return cur.rowcount > 0

    async def list(self, kind: str | None = None) -> list[GpuPlacement]:
        """Every stored placement, optionally for one kind."""
        sql = "SELECT kind, subject_id, gpus, ram_limit_mib FROM gpu_placement"
        args: tuple = ()
        if kind is not None:
            sql += " WHERE kind = ?"
            args = (kind,)
        async with self._db.execute(sql + " ORDER BY kind, subject_id", args) as cur:
            rows = await cur.fetchall()
        return [make_placement(k, i, json.loads(g), r) for k, i, g, r in rows]

    async def allowed_devices(
        self, kind: str, subject_id: str, devices: list[GpuDevice],
    ) -> list[GpuDevice]:
        """Which of *devices* may this subject use? The arbiter's question."""
        return (await self.get(kind, subject_id)).allowed_devices(devices)

    async def ram_limit_mib(self, kind: str, subject_id: str) -> int | None:
        """The subject's RAM cap in MiB, or None for no cap."""
        return (await self.get(kind, subject_id)).ram_limit_mib
