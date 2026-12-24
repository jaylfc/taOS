from __future__ import annotations

import time

from tinyagentos.agent_view_schema import (
    MAX_LABELS_PER_AGENT,
    MAX_LABELS_PER_PERSON,
    SCHEMA,
    AgentViewError,
)
from tinyagentos.base_store import BaseStore


class AgentViewStore(BaseStore):
    """Per-person agent view over the agent registry.

    Every write bumps the caller's revision and publishes an
    ``agents.view.changed`` event to that person's own sessions only (done by
    the route, which owns the event bus). Reads take the caller's user_id and
    never return another person's rows.
    """

    SCHEMA = SCHEMA

    async def _post_init(self) -> None:
        await self._db.execute("PRAGMA foreign_keys = ON")

    # -- revision ---------------------------------------------------------

    async def revision(self, user_id: str) -> int:
        async with self._db.execute("SELECT revision FROM agent_view_meta WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0

    async def _bump_revision(self, user_id: str) -> int:
        return await self._immediate_write(
            lambda: self._bump_locked(user_id),
            what="agent_view revision",
        )

    async def _bump_locked(self, user_id: str) -> int:
        await self._db.execute(
            "INSERT INTO agent_view_meta (user_id, revision) VALUES (?, 1) "
            "ON CONFLICT(user_id) DO UPDATE SET revision = revision + 1",
            (user_id,),
        )
        async with self._db.execute("SELECT revision FROM agent_view_meta WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        return int(row[0])

    # -- agents -----------------------------------------------------------

    # -- combined writes (one transaction, one revision bump) -----------------

    async def create_group_with_members(self, user_id: str, name: str, colour: str, agent_ids: list[str]) -> int:
        """Create a group, put the agents in it, and bump the revision, in one
        transaction. Returns the new revision."""

        async def work():
            gid = await self._create_group_locked(user_id, name, colour)
            for aid in agent_ids:
                await self._db.execute(
                    "INSERT INTO agent_view (user_id, agent_id, group_id, updated_at) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(user_id, agent_id) DO UPDATE SET "
                    "group_id = excluded.group_id, updated_at = excluded.updated_at",
                    (user_id, aid, gid, int(time.time())),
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

    async def create_label_and_bump(self, user_id: str, text: str, colour: str) -> tuple[int, int]:
        """Create a label and bump the revision in one transaction.
        Returns (label_id, revision)."""

        async def work():
            label_id = await self._create_label_locked(user_id, text, colour)
            revision = await self._bump_locked(user_id)
            return label_id, revision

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

    async def patch_agent(self, user_id: str, agent_id: str, fields: dict, label_ids: list[int] | None) -> int:
        """Apply field changes and/or labels to one agent in one transaction,
        bumping the revision. Returns the new revision."""

        async def work():
            if fields:
                await self._upsert_agent_locked(user_id, agent_id, fields)
            if label_ids is not None:
                await self._set_agent_labels_locked(user_id, agent_id, label_ids)
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view patch agent")

    async def _upsert_agent_locked(self, user_id: str, agent_id: str, fields: dict) -> None:
        now = int(time.time())
        # Always insert every known column so a fresh row gets the new values,
        # and update them on conflict. Including the field columns in the INSERT
        # is required: ON CONFLICT DO UPDATE does not run when the row is new.
        columns = ["user_id", "agent_id", "updated_at", *fields.keys()]
        assignments = ", ".join(f"{k} = ?" for k in fields)
        insert_values = [user_id, agent_id, now, *fields.values()]
        await self._db.execute(
            f"INSERT INTO agent_view ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' * len(columns))}) "
            f"ON CONFLICT(user_id, agent_id) DO UPDATE SET "
            f"{assignments}, updated_at = ?",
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
                owned = {r[0] for r in await cur.fetchall()}
            missing = [lid for lid in distinct if lid not in owned]
            if missing:
                raise AgentViewError("unknown label")
        await self._db.execute(
            "DELETE FROM agent_view_agent_label WHERE user_id = ? AND agent_id = ?",
            (user_id, agent_id),
        )
        for label_id in distinct:
            await self._db.execute(
                "INSERT INTO agent_view_agent_label (user_id, agent_id, label_id) VALUES (?, ?, ?)",
                (user_id, agent_id, label_id),
            )

    # -- groups -----------------------------------------------------------

    async def list_groups(self, user_id: str) -> list[dict]:
        async with self._db.execute(
            "SELECT id, name, colour, position, collapsed FROM agent_view_group "
            "WHERE user_id = ? ORDER BY position, id",
            (user_id,),
        ) as cur:
            return [
                {
                    "id": r[0],
                    "name": r[1],
                    "colour": r[2],
                    "position": r[3],
                    "collapsed": bool(r[4]),
                }
                for r in await cur.fetchall()
            ]

    async def patch_group(self, user_id: str, group_id: int, **fields) -> int:
        """Rename, recolour or collapse a group. A group of another person is 404.

        Combined write + revision bump in one transaction."""
        allowed = {"name", "colour", "collapsed"}
        unknown = set(fields) - allowed
        if unknown:
            raise AgentViewError(f"unknown field(s): {sorted(unknown)}")
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            # No fields to update: return current revision without change
            return await self.revision(user_id)

        async def work():
            assignments = ", ".join(f"{k} = ?" for k in fields)
            values = list(fields.values())
            cur = await self._db.execute(
                f"UPDATE agent_view_group SET {assignments}, updated_at = ? WHERE id = ? AND user_id = ?",
                [*values, int(time.time()), group_id, user_id],
            )
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view group patch")
    async def delete_group(self, user_id: str, group_id: int) -> int:
        """Delete a group; its agents keep their position and lose the group.

        Combined deletion + revision bump in one transaction. Returns the new revision."""
        async def work():
            # Delete the group
            cur = await self._db.execute(
                "DELETE FROM agent_view_group WHERE id = ? AND user_id = ?",
                (group_id, user_id),
            )
            if cur.rowcount == 0:
                return await self.revision(user_id)  # group not found, return current rev
            # Reset agents' group_id to NULL in the same transaction
            await self._db.execute(
                "UPDATE agent_view SET group_id = NULL WHERE user_id = ? AND group_id = ?",
                (user_id, group_id),
            )
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view group delete")

    async def set_group_members(self, user_id: str, group_id: int, agent_ids: list[str]) -> None:
        """Put the given agents in *group_id*; other agents keep their group.

        An agent already in another group moves to this one. One transaction.
        """

        async def work():
            for agent_id in agent_ids:
                await self._db.execute(
                    "INSERT INTO agent_view (user_id, agent_id, group_id, updated_at) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(user_id, agent_id) DO UPDATE SET "
                    "group_id = excluded.group_id, updated_at = excluded.updated_at",
                    (user_id, agent_id, group_id, int(time.time())),
                )

        await self._immediate_write(work, what="agent_view set group members")

    # -- labels -----------------------------------------------------------

    async def list_labels(self, user_id: str) -> list[dict]:
        async with self._db.execute(
            "SELECT id, text, colour, position FROM agent_view_label WHERE user_id = ? ORDER BY position, id",
            (user_id,),
        ) as cur:
            return [{"id": r[0], "text": r[1], "colour": r[2], "position": r[3]} for r in await cur.fetchall()]

    async def update_label(self, user_id: str, label_id: int, **fields) -> bool:
        allowed = {"text", "colour"}
        unknown = set(fields) - allowed
        if unknown:
            raise AgentViewError(f"unknown field(s): {sorted(unknown)}")
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return False

        async def work():
            assignments = ", ".join(f"{k} = ?" for k in fields)
            values = list(fields.values())
            cur = await self._db.execute(
                f"UPDATE agent_view_label SET {assignments} WHERE id = ? AND user_id = ?",
                [*values, label_id, user_id],
            )
            return cur.rowcount > 0

        return await self._immediate_write(work, what="agent_view label update")

    async def patch_label(self, user_id: str, label_id: int, **fields) -> int:
        """Rename or recolour a label. A label of another person is 404.

        Combined update + revision bump in one transaction. Returns the new revision."""
        allowed = {"text", "colour"}
        unknown = set(fields) - allowed
        if unknown:
            raise AgentViewError(f"unknown field(s): {sorted(unknown)}")
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return await self.revision(user_id)

        async def work():
            assignments = ", ".join(f"{k} = ?" for k in fields)
            values = list(fields.values())
            cur = await self._db.execute(
                f"UPDATE agent_view_label SET {assignments} WHERE id = ? AND user_id = ?",
                [*values, label_id, user_id],
            )
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view label patch")
    async def delete_label(self, user_id: str, label_id: int) -> int:
        """Delete a label and every agent link to it, in one transaction.

        Combined deletion + revision bump in one transaction. Returns the new revision."""
        async def work():
            cur = await self._db.execute(
                "DELETE FROM agent_view_label WHERE id = ? AND user_id = ?",
                (label_id, user_id),
            )
            if cur.rowcount == 0:
                return await self.revision(user_id)
            await self._db.execute(
                "DELETE FROM agent_view_agent_label WHERE user_id = ? AND label_id = ?",
                (user_id, label_id),
            )
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view label delete")
    # -- reads ------------------------------------------------------------

    async def all_rows(self, user_id: str) -> list[dict]:
        async with self._db.execute(
            "SELECT agent_id, shown_name, colour, group_id, position, hidden FROM agent_view WHERE user_id = ?",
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
        """label ids per agent, for the given agents (one person's own)."""
        if not agent_ids:
            return {}
        placeholders = ",".join("?" * len(agent_ids))
        result: dict[str, list[int]] = {a: [] for a in agent_ids}
        async with self._db.execute(
            f"SELECT agent_id, label_id FROM agent_view_agent_label WHERE user_id = ? AND agent_id IN ({placeholders})",
            [user_id, *agent_ids],
        ) as cur:
            for agent_id, label_id in await cur.fetchall():
                result.setdefault(agent_id, []).append(label_id)
        return result

    # -- layout -----------------------------------------------------------

    async def apply_layout(self, user_id: str, ordered: list[str], group_agents: dict[int, list[str]], visible: set[str]) -> int:
        """Apply a layout in one transaction: set group_id and position for named
        agents; unnamed agents keep their current group_id and position. Returns
        the new revision."""

        async def work():
            # Build position map: agent_id -> position (index in ordered list)
            position_map: dict[str, int] = {aid: idx for idx, aid in enumerate(ordered)}

            # Build agent_id -> group_id mapping from the layout
            agent_group_map: dict[str, int] = {}
            for gid, members in group_agents.items():
                for aid in members:
                    agent_group_map[aid] = gid

            # Get current rows for this user
            current_rows: dict[str, dict] = {}
            async with self._db.execute(
                "SELECT agent_id, group_id, position FROM agent_view WHERE user_id = ?",
                (user_id,),
            ) as cur:
                async for row in cur:
                    current_rows[row[0]] = {"group_id": row[1], "position": row[2]}

            # Update or insert named agents
            for aid in ordered:
                new_group = agent_group_map.get(aid)
                new_pos = position_map.get(aid)
                row = current_rows.get(aid)
                if row is None:
                    # Insert new agent row
                    await self._db.execute(
                        "INSERT INTO agent_view (user_id, agent_id, group_id, position, updated_at) "
                        "VALUES (?, ?, ?, ?, ?) "
                        "ON CONFLICT(user_id, agent_id) DO UPDATE SET "
                        "group_id = excluded.group_id, position = excluded.position, updated_at = excluded.updated_at",
                        (user_id, aid, new_group, new_pos, int(time.time())),
                    )
                else:
                    # Update existing agent
                    await self._db.execute(
                        "UPDATE agent_view SET group_id = ?, position = ? WHERE user_id = ? AND agent_id = ?",
                        (new_group if new_group is not None else row["group_id"],
                         new_pos if new_pos is not None else row["position"],
                         user_id, aid),
                    )
            # Unnamed agents (not in ordered) keep their current group_id and position —
            # no action needed, their rows are untouched.

            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view layout")

    # -- reads ------------------------------------------------------------
