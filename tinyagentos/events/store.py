from __future__ import annotations

import json

from tinyagentos.base_store import BaseStore
from tinyagentos.events.bus import SystemEvent

_SCHEMA = """
CREATE TABLE IF NOT EXISTS system_events (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    kind     TEXT    NOT NULL,
    source   TEXT    NOT NULL,
    targets  TEXT    NOT NULL,
    level    TEXT    NOT NULL,
    payload  TEXT    NOT NULL,
    ts       REAL    NOT NULL,
    trace_id TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sev_ts   ON system_events(ts DESC);
CREATE INDEX IF NOT EXISTS idx_sev_kind ON system_events(kind);
"""


class SystemEventStore(BaseStore):
    SCHEMA = _SCHEMA

    async def add(self, event: SystemEvent) -> None:
        await self._db.execute(
            """INSERT INTO system_events
               (kind, source, targets, level, payload, ts, trace_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                event.kind,
                event.source,
                json.dumps(event.targets),
                event.level,
                json.dumps(event.payload),
                event.ts,
                event.trace_id,
            ),
        )
        await self._db.commit()

    async def list(
        self, limit: int = 100, kind: str | None = None, target: str | None = None
    ) -> list[dict]:
        """Newest first. *target* keeps only events addressed to exactly that
        target; the limit counts what is left after the filters."""
        limit = max(1, min(int(limit), 1000))
        where: list[str] = []
        params: list = []
        if kind is not None:
            where.append("kind = ?")
            params.append(kind)
        if target is not None:
            where.append("EXISTS (SELECT 1 FROM json_each(targets) WHERE value = ?)")
            params.append(target)
        sql = (
            "SELECT id, kind, source, targets, level, payload, ts, trace_id "
            "FROM system_events"
            + (" WHERE " + " AND ".join(where) if where else "")
            + " ORDER BY ts DESC LIMIT ?"
        )
        params.append(limit)
        async with self._db.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
        return [
            {
                "id": r[0],
                "kind": r[1],
                "source": r[2],
                "targets": json.loads(r[3]),
                "level": r[4],
                "payload": json.loads(r[5]),
                "ts": r[6],
                "trace_id": r[7],
            }
            for r in rows
        ]
