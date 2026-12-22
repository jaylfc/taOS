"""Source rules of the Library store (the ``library_rules`` table)."""

from __future__ import annotations

import time
import uuid

import aiosqlite


class LibraryRulesMixin:
    """Source-rule methods of :class:`tinyagentos.library_store.LibraryStore`."""

    # -- source rules -----------------------------------------------------

    async def create_rule(
        self,
        source_pattern: str,
        quality: str = "720",
        auto_download: bool = False,
        enabled: bool = True,
    ) -> str:
        rule_id = uuid.uuid4().hex[:16]
        now = time.time()
        # Single-statement insert-if-absent: the duplicate check and the
        # insert are atomic, so concurrent creates cannot both succeed.
        cursor = await self._db.execute(
            """INSERT INTO library_rules
               (id, source_pattern, quality, auto_download, enabled, created_at)
               SELECT ?, ?, ?, ?, ?, ?
               WHERE NOT EXISTS (
                   SELECT 1 FROM library_rules
                   WHERE LOWER(source_pattern) = LOWER(?)
               )""",
            (
                rule_id, source_pattern, quality,
                int(auto_download), int(enabled), now,
                source_pattern,
            ),
        )
        if cursor.rowcount == 0:
            raise ValueError(
                f"A rule for source_pattern {source_pattern!r} already exists"
            )
        await self._db.commit()
        return rule_id

    async def list_rules(self) -> list[dict]:
        self._db.row_factory = aiosqlite.Row
        async with self._db.execute(
            "SELECT * FROM library_rules ORDER BY created_at DESC"
        ) as cursor:
            rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_rule(self, rule_id: str) -> dict | None:
        self._db.row_factory = aiosqlite.Row
        async with self._db.execute(
            "SELECT * FROM library_rules WHERE id = ?", (rule_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def delete_rule(self, rule_id: str) -> None:
        await self._db.execute(
            "DELETE FROM library_rules WHERE id = ?", (rule_id,)
        )
        await self._db.commit()

    async def match_rules(self, source_url: str) -> list[dict]:
        """Return all enabled rules whose source_pattern matches source_url."""
        self._db.row_factory = aiosqlite.Row
        async with self._db.execute(
            "SELECT * FROM library_rules WHERE enabled = 1 ORDER BY created_at"
        ) as cursor:
            rows = await cursor.fetchall()
        rules = [dict(r) for r in rows]
        import fnmatch
        return [
            r for r in rules
            if fnmatch.fnmatch(source_url.lower(), r["source_pattern"].lower())
        ]
