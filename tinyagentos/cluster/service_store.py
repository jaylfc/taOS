"""Cluster service records (worker-hosted engines/services)."""
from __future__ import annotations

import json
import time

from tinyagentos.base_store import BaseStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS cluster_services (
    id TEXT PRIMARY KEY,
    host TEXT NOT NULL,
    host_id TEXT,
    label TEXT NOT NULL,
    kind TEXT NOT NULL,
    capabilities TEXT NOT NULL DEFAULT '[]',
    cards TEXT NOT NULL DEFAULT '[]',
    control INTEGER NOT NULL DEFAULT 0,
    url TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'online',
    missing_heartbeats INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cluster_services_host ON cluster_services(host);
"""


class ClusterServiceStore(BaseStore):
    SCHEMA = SCHEMA

    async def list(self) -> list[dict]:
        async with self._db.execute(
            "SELECT id, host, host_id, label, kind, capabilities, cards, control, url, status, missing_heartbeats, updated_at "
            "FROM cluster_services ORDER BY host, id"
        ) as cur:
            rows = await cur.fetchall()
        out = []
        for r in rows:
            out.append({
                "id": r[0], "host": r[1], "host_id": r[2], "label": r[3], "kind": r[4],
                "capabilities": json.loads(r[5]), "cards": json.loads(r[6]),
                "control": bool(r[7]), "url": r[8], "status": r[9],
                "missing_heartbeats": r[10], "updated_at": r[11],
            })
        return out

    async def get(self, service_id: str) -> dict | None:
        async with self._db.execute(
            "SELECT id, host, host_id, label, kind, capabilities, cards, control, url, status, missing_heartbeats, updated_at "
            "FROM cluster_services WHERE id = ?",
            (service_id,),
        ) as cur:
            r = await cur.fetchone()
        if not r:
            return None
        return {
            "id": r[0], "host": r[1], "host_id": r[2], "label": r[3], "kind": r[4],
            "capabilities": json.loads(r[5]), "cards": json.loads(r[6]),
            "control": bool(r[7]), "url": r[8], "status": r[9],
            "missing_heartbeats": r[10], "updated_at": r[11],
        }

    async def upsert(self, rec: dict, *, now: float | None = None) -> None:
        now = time.time() if now is None else now
        await self._db.execute(
            """
            INSERT INTO cluster_services (id, host, host_id, label, kind, capabilities, cards, control, url, status, missing_heartbeats, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                host=excluded.host, host_id=excluded.host_id, label=excluded.label, kind=excluded.kind,
                capabilities=excluded.capabilities, cards=excluded.cards, control=excluded.control,
                url=excluded.url, status=excluded.status, missing_heartbeats=excluded.missing_heartbeats,
                updated_at=excluded.updated_at
            """,
            (rec["id"], rec["host"], rec.get("host_id"), rec["label"], rec["kind"],
             json.dumps(rec.get("capabilities", [])), json.dumps(rec.get("cards", [])),
             1 if rec.get("control") else 0, rec["url"], rec.get("status", "online"),
             int(rec.get("missing_heartbeats", 0)), now),
        )
        await self._db.commit()

    async def mark_offline(self, service_id: str) -> None:
        await self._db.execute(
            "UPDATE cluster_services SET status='offline', updated_at=? WHERE id=?",
            (time.time(), service_id),
        )
        await self._db.commit()

    async def mark_host_offline(self, host: str) -> None:
        await self._db.execute(
            "UPDATE cluster_services SET status='offline', updated_at=? WHERE host=?",
            (time.time(), host),
        )
        await self._db.commit()

    async def rename(self, service_id: str, label: str) -> dict | None:
        rec = await self.get(service_id)
        if rec is None:
            return None
        await self._db.execute(
            "UPDATE cluster_services SET label=?, updated_at=? WHERE id=?",
            (label, time.time(), service_id),
        )
        await self._db.commit()
        return await self.get(service_id)
