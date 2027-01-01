"""Per-person agent view over the agent registry.

Every write bumps the caller's revision in the same transaction. The route
publishes ``agents.view.changed`` to that person's own sessions only. Reads
take the caller's user_id and never return another person's rows.
"""

from __future__ import annotations

import time

from tinyagentos.agent_view_groups import AgentViewGroupsMixin
from tinyagentos.agent_view_layout import AgentViewLayoutMixin
from tinyagentos.agent_view_schema import MAX_LABELS_PER_AGENT, SCHEMA, AgentViewError, ViewNotFound
from tinyagentos.base_store import BaseStore


class AgentViewStore(AgentViewGroupsMixin, AgentViewLayoutMixin, BaseStore):
    SCHEMA = SCHEMA

    async def _post_init(self) -> None:
        await self._db.execute("PRAGMA foreign_keys = ON")

    async def revision(self, user_id: str) -> int:
        async with self._db.execute(
            "SELECT revision FROM agent_view_meta WHERE user_id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0

    async def _bump_locked(self, user_id: str) -> int:
        await self._db.execute(
            "INSERT INTO agent_view_meta (user_id, revision) VALUES (?, 1) "
            "ON CONFLICT(user_id) DO UPDATE SET revision = revision + 1",
            (user_id,),
        )
        async with self._db.execute(
            "SELECT revision FROM agent_view_meta WHERE user_id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        return int(row[0])

    async def patch_agent(
        self, user_id: str, agent_id: str, fields: dict, label_ids: list[int] | None,
    ) -> int:
        """Apply field changes and/or labels in one transaction. Returns the new revision."""

        async def work():
            if fields:
                await self._upsert_agent_locked(user_id, agent_id, fields)
            if label_ids is not None:
                await self._set_agent_labels_locked(user_id, agent_id, label_ids)
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view patch agent")

    async def _upsert_agent_locked(self, user_id: str, agent_id: str, fields: dict) -> None:
        now = int(time.time())
        columns = ["user_id", "agent_id", "updated_at", *fields.keys()]
        assignments = ", ".join(f"{k} = ?" for k in fields)
        insert_values = [user_id, agent_id, now, *fields.values()]
        await self._db.execute(
            f"INSERT INTO agent_view ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' * len(columns))}) "
            f"ON CONFLICT(user_id, agent_id) DO UPDATE SET {assignments}, updated_at = ?",
            [*insert_values, *fields.values(), now],
        )

    async def _set_agent_labels_locked(self, user_id: str, agent_id: str, label_ids: list[int]) -> None:
        distinct = list(dict.fromkeys(label_ids))
        if len(distinct) > MAX_LABELS_PER_AGENT:
            raise AgentViewError(f"at most {MAX_LABELS_PER_AGENT} labels per agent")
        if distinct:
            placeholders = ",".join("?" * len(distinct))
            async with self._db.execute(
                f"SELECT id FROM agent_view_label WHERE user_id = ? AND id IN ({placeholders})",
                [user_id, *distinct],
            ) as cur:
                owned = {row[0] for row in await cur.fetchall()}
            if any(lid not in owned for lid in distinct):
                raise ViewNotFound()
        await self._db.execute(
            "DELETE FROM agent_view_agent_label WHERE user_id = ? AND agent_id = ?",
            (user_id, agent_id),
        )
        for label_id in distinct:
            await self._db.execute(
                "INSERT INTO agent_view_agent_label (user_id, agent_id, label_id) VALUES (?, ?, ?)",
                (user_id, agent_id, label_id),
            )

    async def snapshot(self, user_id: str, agent_ids: list[str] | None) -> dict:
        """Everything the view shows, with the revision it belongs to.

        ``agent_ids`` picks whose labels are read; None means every agent's.

        Waits for a running write: reads share its connection, so without the
        lock they would see new rows beside the old revision.
        """
        async with self._tx_lock:
            return {
                "revision": await self.revision(user_id),
                "rows": await self.all_rows(user_id),
                "groups": await self.list_groups(user_id),
                "labels": await self.list_labels(user_id),
                "agent_labels": (
                    await self.all_agent_labels(user_id) if agent_ids is None
                    else await self.agent_labels(user_id, agent_ids)
                ),
            }

    async def all_rows(self, user_id: str) -> list[dict]:
        async with self._db.execute(
            "SELECT agent_id, shown_name, colour, group_id, position, hidden "
            "FROM agent_view WHERE user_id = ?",
            (user_id,),
        ) as cur:
            return [
                {
                    "agent_id": r[0],
                    "shown_name": r[1],
                    "colour": r[2],
                    "group_id": r[3],
                    "position": r[4],
                    "hidden": bool(r[5]),
                }
                for r in await cur.fetchall()
            ]

    async def agent_labels(self, user_id: str, agent_ids: list[str]) -> dict[str, list[int]]:
        """Label ids per agent, for this person's own agents."""
        if not agent_ids:
            return {}
        placeholders = ",".join("?" * len(agent_ids))
        result: dict[str, list[int]] = {agent_id: [] for agent_id in agent_ids}
        async with self._db.execute(
            "SELECT agent_id, label_id FROM agent_view_agent_label "
            f"WHERE user_id = ? AND agent_id IN ({placeholders})",
            [user_id, *agent_ids],
        ) as cur:
            for agent_id, label_id in await cur.fetchall():
                result.setdefault(agent_id, []).append(label_id)
        return result

    async def all_agent_labels(self, user_id: str) -> dict[str, list[int]]:
        """All label ids per agent for *user_id*, including label-only agents."""
        result: dict[str, list[int]] = {}
        async with self._db.execute(
            "SELECT agent_id, label_id FROM agent_view_agent_label WHERE user_id = ? ORDER BY label_id",
            (user_id,),
        ) as cur:
            for agent_id, label_id in await cur.fetchall():
                result.setdefault(agent_id, []).append(label_id)
        return result

    async def rekey_agent(self, old_id: str, new_id: str) -> int:
        """Move all per-user view rows and labels from *old_id* to *new_id* in one transaction.

        Used when a config-only agent (previously keyed ``config:<id>``) gains a
        canonical registry id so saved names, colours, groups, positions, hidden
        flags and labels survive the transition. Labels already on *new_id* come
        first; old ones only fill up to ``MAX_LABELS_PER_AGENT``. Returns the
        number of users whose view was updated.
        """
        if not old_id or not new_id or old_id == new_id:
            return 0

        async def work() -> int:
            async with self._db.execute(
                "SELECT DISTINCT user_id FROM agent_view WHERE agent_id = ? "
                "UNION SELECT DISTINCT user_id FROM agent_view_agent_label WHERE agent_id = ?",
                (old_id, old_id),
            ) as cur:
                users = [row[0] for row in await cur.fetchall()]
            if not users:
                return 0
            await self._db.execute(
                "UPDATE OR IGNORE agent_view SET agent_id = ? WHERE agent_id = ?",
                (new_id, old_id),
            )
            await self._db.execute(
                "DELETE FROM agent_view WHERE agent_id = ?",
                (old_id,),
            )
            for user_id in users:
                async with self._db.execute(
                    "SELECT COUNT(*) FROM agent_view_agent_label WHERE user_id = ? AND agent_id = ?",
                    (user_id, new_id),
                ) as cur:
                    free = max(0, MAX_LABELS_PER_AGENT - (await cur.fetchone())[0])
                await self._db.execute(
                    "UPDATE agent_view_agent_label SET agent_id = ? "
                    "WHERE user_id = ? AND agent_id = ? AND label_id IN ("
                    "SELECT label_id FROM agent_view_agent_label WHERE user_id = ? AND agent_id = ? "
                    "AND label_id NOT IN (SELECT label_id FROM agent_view_agent_label "
                    "WHERE user_id = ? AND agent_id = ?) ORDER BY label_id LIMIT ?)",
                    (new_id, user_id, old_id, user_id, old_id, user_id, new_id, free),
                )
            await self._db.execute(
                "DELETE FROM agent_view_agent_label WHERE agent_id = ?",
                (old_id,),
            )
            for user_id in users:
                await self._bump_locked(user_id)
            return len(users)

        return await self._immediate_write(work, what="agent_view rekey agent")
