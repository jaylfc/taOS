"""Groups and labels for the per-person agent view.

Missing and foreign rows raise ViewNotFound inside the write transaction, so
the revision does not move and the route publishes nothing.
"""

from __future__ import annotations

import time

from tinyagentos.agent_view_schema import MAX_LABELS_PER_PERSON, AgentViewError, ViewNotFound

_GROUP = "agent_view_group"
_LABEL = "agent_view_label"


class AgentViewGroupsMixin:
    async def create_group_with_members(self, user_id: str, name: str, colour: str, agent_ids: list[str]) -> int:
        """Create a group and place the named agents at positions 0, 1, 2, ..."""

        async def work():
            gid = await self._create_group_locked(user_id, name, colour)
            now = int(time.time())
            for index, aid in enumerate(agent_ids):
                await self._db.execute(
                    "INSERT INTO agent_view (user_id, agent_id, group_id, position, updated_at) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(user_id, agent_id) DO UPDATE SET "
                    "group_id = excluded.group_id, position = excluded.position, "
                    "updated_at = excluded.updated_at",
                    (user_id, aid, gid, index, now),
                )
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view group create")

    async def _create_group_locked(self, user_id: str, name: str, colour: str) -> int:
        async with self._db.execute(
            "SELECT COALESCE(MAX(position), -1) + 1 FROM agent_view_group WHERE user_id = ?",
            (user_id,),
        ) as cur:
            position = (await cur.fetchone())[0]
        cur = await self._db.execute(
            "INSERT INTO agent_view_group (user_id, name, colour, position, updated_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, name, colour, position, int(time.time())),
        )
        return int(cur.lastrowid)

    async def list_groups(self, user_id: str) -> list[dict]:
        async with self._db.execute(
            "SELECT id, name, colour, position, collapsed FROM agent_view_group "
            "WHERE user_id = ? ORDER BY position, id",
            (user_id,),
        ) as cur:
            return [
                {"id": r[0], "name": r[1], "colour": r[2], "position": r[3], "collapsed": bool(r[4])}
                for r in await cur.fetchall()
            ]

    async def patch_group(self, user_id: str, group_id: int, **fields) -> int:
        """Rename, recolour or collapse a group. Missing or foreign is ViewNotFound."""
        fields = self._allowed_fields(fields, {"name", "colour", "collapsed"})
        if not fields:
            return await self.revision(user_id)

        async def work():
            await self._update_own(_GROUP, group_id, user_id, fields, touch=True)
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view group patch")

    async def delete_group(self, user_id: str, group_id: int) -> int:
        """Delete a group. Its agents keep their position and lose the group."""

        async def work():
            await self._delete_own(_GROUP, group_id, user_id)
            await self._db.execute(
                "UPDATE agent_view SET group_id = NULL WHERE user_id = ? AND group_id = ?",
                (user_id, group_id),
            )
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view group delete")

    async def create_label_and_bump(self, user_id: str, text: str, colour: str) -> tuple[int, int]:
        """Create a label and bump the revision. Returns (label_id, revision)."""

        async def work():
            label_id = await self._create_label_locked(user_id, text, colour)
            return label_id, await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view label create")

    async def _create_label_locked(self, user_id: str, text: str, colour: str) -> int:
        async with self._db.execute(
            "SELECT COUNT(*) FROM agent_view_label WHERE user_id = ?",
            (user_id,),
        ) as cur:
            count = (await cur.fetchone())[0]
        if count >= MAX_LABELS_PER_PERSON:
            raise AgentViewError(f"at most {MAX_LABELS_PER_PERSON} labels per person")
        async with self._db.execute(
            "SELECT COALESCE(MAX(position), -1) + 1 FROM agent_view_label WHERE user_id = ?",
            (user_id,),
        ) as cur:
            position = (await cur.fetchone())[0]
        cur = await self._db.execute(
            "INSERT INTO agent_view_label (user_id, text, colour, position) VALUES (?, ?, ?, ?)",
            (user_id, text, colour, position),
        )
        return int(cur.lastrowid)

    async def list_labels(self, user_id: str) -> list[dict]:
        async with self._db.execute(
            "SELECT id, text, colour, position FROM agent_view_label WHERE user_id = ? ORDER BY position, id",
            (user_id,),
        ) as cur:
            return [{"id": r[0], "text": r[1], "colour": r[2], "position": r[3]} for r in await cur.fetchall()]

    async def patch_label(self, user_id: str, label_id: int, **fields) -> int:
        """Rename or recolour a label. Missing or foreign is ViewNotFound."""
        fields = self._allowed_fields(fields, {"text", "colour"})
        if not fields:
            return await self.revision(user_id)

        async def work():
            await self._update_own(_LABEL, label_id, user_id, fields, touch=False)
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view label patch")

    async def delete_label(self, user_id: str, label_id: int) -> int:
        """Delete a label and every agent link to it."""

        async def work():
            await self._delete_own(_LABEL, label_id, user_id)
            await self._db.execute(
                "DELETE FROM agent_view_agent_label WHERE user_id = ? AND label_id = ?",
                (user_id, label_id),
            )
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view label delete")

    def _allowed_fields(self, fields: dict, allowed: set[str]) -> dict:
        unknown = set(fields) - allowed
        if unknown:
            raise AgentViewError(f"unknown field(s): {sorted(unknown)}")
        return {k: v for k, v in fields.items() if k in allowed}

    async def _update_own(self, table: str, row_id: int, user_id: str, fields: dict, *, touch: bool) -> None:
        assignments = ", ".join(f"{key} = ?" for key in fields)
        values = list(fields.values())
        if touch:
            sql = f"UPDATE {table} SET {assignments}, updated_at = ? WHERE id = ? AND user_id = ?"
            params = [*values, int(time.time()), row_id, user_id]
        else:
            sql = f"UPDATE {table} SET {assignments} WHERE id = ? AND user_id = ?"
            params = [*values, row_id, user_id]
        cur = await self._db.execute(sql, params)
        # A same-value UPDATE can report rowcount 0 even when the row exists.
        if cur.rowcount == 0:
            await self._require_own(table, row_id, user_id)

    async def _delete_own(self, table: str, row_id: int, user_id: str) -> None:
        cur = await self._db.execute(
            f"DELETE FROM {table} WHERE id = ? AND user_id = ?",
            (row_id, user_id),
        )
        if cur.rowcount == 0:
            raise ViewNotFound()

    async def _require_own(self, table: str, row_id: int, user_id: str) -> None:
        async with self._db.execute(
            f"SELECT 1 FROM {table} WHERE id = ? AND user_id = ?",
            (row_id, user_id),
        ) as cur:
            found = await cur.fetchone()
        if found is None:
            raise ViewNotFound()
