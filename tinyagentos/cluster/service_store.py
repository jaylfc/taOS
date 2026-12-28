"""Cluster service records (worker-hosted engines/services)."""
from __future__ import annotations

import json
import time

from tinyagentos.base_store import BaseStore
from tinyagentos.cluster.service_limits import MAX_LABEL_LEN

SCHEMA = """
CREATE TABLE IF NOT EXISTS cluster_services (
    id TEXT PRIMARY KEY,
    host TEXT NOT NULL,
    host_id TEXT,
    label TEXT NOT NULL,
    label_override TEXT,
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

_SELECT_COLS = (
    "id, host, host_id, label, label_override, kind, capabilities, cards, "
    "control, url, status, missing_heartbeats, updated_at"
)


def _row_to_dict(r) -> dict:
    worker_label = r[3]
    override = r[4]
    return {
        "id": r[0],
        "host": r[1],
        "host_id": r[2],
        "label": override if override else worker_label,
        "worker_label": worker_label,
        "label_override": override,
        "kind": r[5],
        "capabilities": json.loads(r[6]),
        "cards": json.loads(r[7]),
        "control": bool(r[8]),
        "url": r[9],
        "status": r[10],
        "missing_heartbeats": r[11],
        "updated_at": r[12],
    }


class ClusterServiceStore(BaseStore):
    SCHEMA = SCHEMA

    async def init(self) -> None:
        await super().init()
        async with self._db.execute("PRAGMA table_info(cluster_services)") as cur:
            cols = {row[1] for row in await cur.fetchall()}
        if "label_override" not in cols:
            await self._db.execute("ALTER TABLE cluster_services ADD COLUMN label_override TEXT")
        # At controller startup every persisted service starts offline until a fresh heartbeat;
        # label_override is preserved untouched.
        await self._db.execute("UPDATE cluster_services SET status='offline' WHERE status!='offline'")
        await self._db.commit()

    async def list(self) -> list[dict]:
        async with self._db.execute(
            f"SELECT {_SELECT_COLS} FROM cluster_services ORDER BY host, id"
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_dict(r) for r in rows]

    async def get(self, service_id: str) -> dict | None:
        async with self._db.execute(
            f"SELECT {_SELECT_COLS} FROM cluster_services WHERE id = ?",
            (service_id,),
        ) as cur:
            r = await cur.fetchone()
        return _row_to_dict(r) if r else None

    async def upsert(self, rec: dict, *, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        worker_label = rec.get("worker_label", rec["label"])
        cur = await self._db.execute(
            """
            INSERT INTO cluster_services (id, host, host_id, label, kind, capabilities, cards, control, url, status, missing_heartbeats, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                host_id=excluded.host_id, label=excluded.label, kind=excluded.kind,
                capabilities=excluded.capabilities, cards=excluded.cards, control=excluded.control,
                url=excluded.url, status=excluded.status, missing_heartbeats=excluded.missing_heartbeats,
                updated_at=excluded.updated_at
            WHERE cluster_services.host = excluded.host
            """,
            (
                rec["id"], rec["host"], rec.get("host_id"), worker_label, rec["kind"],
                json.dumps(rec.get("capabilities", [])), json.dumps(rec.get("cards", [])),
                1 if rec.get("control") else 0, rec["url"], rec.get("status", "online"),
                int(rec.get("missing_heartbeats", 0)), now,
            ),
        )
        await self._db.commit()
        return cur.rowcount > 0

    async def set_host_status(self, host: str, status: str) -> None:
        await self._db.execute(
            "UPDATE cluster_services SET status=?, updated_at=? WHERE host=? AND status!=?",
            (status, time.time(), host, status),
        )
        await self._db.commit()

    async def mark_offline(self, service_id: str) -> None:
        await self._db.execute(
            "UPDATE cluster_services SET status='offline', updated_at=? WHERE id=? AND status!='offline'",
            (time.time(), service_id),
        )
        await self._db.commit()

    async def mark_host_offline(self, host: str) -> None:
        await self._db.execute(
            "UPDATE cluster_services SET status='offline', updated_at=? WHERE host=? AND status!='offline'",
            (time.time(), host),
        )
        await self._db.commit()

    async def rename(self, service_id: str, label: str) -> dict | None:
        if not isinstance(label, str):
            raise ValueError("label must be a string")
        clean = label.strip()
        if len(clean) > MAX_LABEL_LEN:
            raise ValueError(f"label must be at most {MAX_LABEL_LEN} characters")
        rec = await self.get(service_id)
        if rec is None:
            return None
        override = clean if clean else None
        await self._db.execute(
            "UPDATE cluster_services SET label_override=?, updated_at=? WHERE id=?",
            (override, time.time(), service_id),
        )
        await self._db.commit()
        return await self.get(service_id)
