"""One-transaction layout for the per-person agent view.

The revision check and the "this group belongs to this person" check both run
inside the write, so two callers cannot both pass a stale revision.
"""

from __future__ import annotations

import time

from tinyagentos.agent_view_schema import StaleRevision, ViewNotFound


class AgentViewLayoutMixin:
    async def apply_layout(
        self,
        user_id: str,
        ordered: list[str],
        group_agents: dict[int, list[str]],
        expected_revision: int,
    ) -> int:
        """Place named agents and save the order of the named groups.

        An agent in ``ordered`` but not in ``group_agents`` is leaving its
        group: group_id becomes NULL and its position becomes its place in
        ``ordered``. Agents left out of ``ordered`` keep both. Named groups
        take positions 0, 1, 2 in body order; groups not named keep their
        relative order and come after those.
        """

        async def work():
            current = await self.revision(user_id)
            if current != expected_revision:
                raise StaleRevision()
            async with self._db.execute(
                "SELECT id FROM agent_view_group WHERE user_id = ? ORDER BY position, id",
                (user_id,),
            ) as cur:
                owned_order = [row[0] for row in await cur.fetchall()]
            owned = set(owned_order)
            named = list(group_agents)
            if any(gid not in owned for gid in named):
                raise ViewNotFound()
            now = int(time.time())
            await self._place_groups(user_id, named, owned_order, now)
            # Ungrouped names are in `ordered` and absent from this map, so
            # their group_id is written as NULL. There is no fallback.
            agent_group = {aid: gid for gid, members in group_agents.items() for aid in members}
            for index, aid in enumerate(ordered):
                await self._db.execute(
                    "INSERT INTO agent_view (user_id, agent_id, group_id, position, updated_at) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(user_id, agent_id) DO UPDATE SET "
                    "group_id = excluded.group_id, position = excluded.position, "
                    "updated_at = excluded.updated_at",
                    (user_id, aid, agent_group.get(aid), index, now),
                )
            return await self._bump_locked(user_id)

        return await self._immediate_write(work, what="agent_view layout")

    async def _place_groups(self, user_id: str, named: list[int], owned_order: list[int], now: int) -> None:
        position = 0
        named_set = set(named)
        for gid in [*named, *[gid for gid in owned_order if gid not in named_set]]:
            await self._db.execute(
                "UPDATE agent_view_group SET position = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                (position, now, gid, user_id),
            )
            position += 1
