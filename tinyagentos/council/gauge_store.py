from __future__ import annotations

import logging
import time
import uuid

from tinyagentos.base_store import BaseStore

logger = logging.getLogger(__name__)

GAUGE_STORE_SCHEMA = """
CREATE TABLE IF NOT EXISTS council_gauges (
    id              TEXT PRIMARY KEY,
    role_slug       TEXT NOT NULL,
    model_id        TEXT NOT NULL,
    score           REAL NOT NULL,
    suite_version   TEXT NOT NULL,
    submitter       TEXT NOT NULL,
    trusted         INTEGER NOT NULL DEFAULT 0,
    confirmer       TEXT,
    confirmed_at    TEXT,
    recorded_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_council_gauges_role_model
    ON council_gauges (role_slug, model_id);
"""


class GaugeStore(BaseStore):
    """Role-benchmark records for the Council / taOS Teams (jaylfc/taOS#2142).

    One row per (role_slug, model_id) audition result: the score a model earned
    for a role in a gauge suite, who submitted it, and whether the community
    trust path (N independent confirmations within tolerance, per
    docs/design/taos-council.md) has marked it trusted.  History is kept: a
    re-run of the same pair inserts a new row rather than overwriting, so the
    listing shows the progression.
    """

    SCHEMA = GAUGE_STORE_SCHEMA

    async def record_gauge(
        self,
        *,
        role_slug: str,
        model_id: str,
        score: float,
        suite_version: str,
        submitter: str,
        trusted: bool = False,
    ) -> dict:
        gauge_id = uuid.uuid4().hex
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        await self._db.execute(
            """
            INSERT INTO council_gauges
                (id, role_slug, model_id, score, suite_version, submitter,
                 trusted, confirmer, confirmed_at, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
            """,
            (
                gauge_id,
                role_slug,
                model_id,
                float(score),
                suite_version,
                submitter,
                1 if trusted else 0,
                now,
            ),
        )
        await self._db.commit()
        return {
            "id": gauge_id,
            "role_slug": role_slug,
            "model_id": model_id,
            "score": float(score),
            "suite_version": suite_version,
            "submitter": submitter,
            "trusted": bool(trusted),
            "confirmer": None,
            "confirmed_at": None,
            "recorded_at": now,
        }

    async def list_gauges(
        self,
        *,
        role_slug: str | None = None,
        model_id: str | None = None,
        trusted: bool | None = None,
    ) -> list[dict]:
        clauses: list[str] = []
        params: list[object] = []
        if role_slug is not None:
            clauses.append("role_slug = ?")
            params.append(role_slug)
        if model_id is not None:
            clauses.append("model_id = ?")
            params.append(model_id)
        if trusted is not None:
            clauses.append("trusted = ?")
            params.append(1 if trusted else 0)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        async with self._db.execute(
            "SELECT id, role_slug, model_id, score, suite_version, submitter,"
            " trusted, confirmer, confirmed_at, recorded_at"
            " FROM council_gauges" + where + " ORDER BY recorded_at DESC, rowid DESC",
            tuple(params),
        ) as cursor:
            rows = await cursor.fetchall()
        return [self._row_to_dict(r) for r in rows]

    async def get_gauge(self, gauge_id: str) -> dict | None:
        async with self._db.execute(
            "SELECT id, role_slug, model_id, score, suite_version, submitter,"
            " trusted, confirmer, confirmed_at, recorded_at"
            " FROM council_gauges WHERE id = ?",
            (gauge_id,),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        return self._row_to_dict(row)

    async def confirm_gauge(self, gauge_id: str, *, confirmer: str) -> dict | None:
        """Mark a gauge community-trusted (the N-confirmation tolerance path
        collapses to a single confirm flag for this S3 backend slice)."""
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        await self._db.execute(
            "UPDATE council_gauges SET trusted = 1, confirmer = ?, confirmed_at = ?"
            " WHERE id = ?",
            (confirmer, now, gauge_id),
        )
        await self._db.commit()
        return await self.get_gauge(gauge_id)

    @staticmethod
    def _row_to_dict(row) -> dict:
        return {
            "id": row[0],
            "role_slug": row[1],
            "model_id": row[2],
            "score": row[3],
            "suite_version": row[4],
            "submitter": row[5],
            "trusted": bool(row[6]),
            "confirmer": row[7],
            "confirmed_at": row[8],
            "recorded_at": row[9],
        }