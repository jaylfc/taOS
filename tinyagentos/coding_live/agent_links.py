"""Which machine an agent runs on, so that a device can show the agent's own
live session. Written by the agent's owner, or by taOS for a container it
manages; nothing a machine or an agent sends ever sets or changes a link."""
from __future__ import annotations

LINKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS coding_live_agent_links (
    canonical_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    container_id TEXT NOT NULL,
    machine TEXT NOT NULL,
    set_by TEXT NOT NULL,
    set_at REAL NOT NULL
);
"""


class AgentLinks:
    """Mixed into ``CodingLiveStore``. A container is kept by its record's id
    and a joined machine by its name: a collector id changes with every new
    credential. A row with neither means that the owner wants no link."""

    async def set_agent_link(self, user_id: str, canonical_id: str, *, container_id: str = "",
                             machine: str = "", by_owner: bool) -> bool:
        """False: the owner has decided about this agent, so taOS does not."""
        async def work():
            cur = await self._db.execute(
                "INSERT INTO coding_live_agent_links "
                "(canonical_id, user_id, container_id, machine, set_by, set_at) "
                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (canonical_id) DO UPDATE SET "
                "user_id = excluded.user_id, container_id = excluded.container_id, "
                "machine = excluded.machine, set_by = excluded.set_by, set_at = excluded.set_at "
                "WHERE excluded.set_by = 'owner' OR coding_live_agent_links.set_by = 'taos' "
                "OR coding_live_agent_links.user_id != excluded.user_id",
                (canonical_id, user_id, container_id, machine,
                 "owner" if by_owner else "taos", self._now()))
            return cur.rowcount > 0

        return await self._write(work, what="link agent")

    async def agent_links(self, user_id: str) -> dict[str, dict]:
        rows = await self._read(
            "SELECT canonical_id, container_id, machine, set_by FROM coding_live_agent_links "
            "WHERE user_id = ?", (user_id,))
        return {r[0]: {"container_id": r[1], "machine": r[2], "set_by": r[3]} for r in rows}

    async def linked_sessions(self, user_id: str) -> list[tuple[str, str]]:
        """(session id, agent) for every session on a machine an agent of this
        person is linked to, while that machine's line is live and theirs."""
        rows = await self._read(
            "SELECT s.id, l.canonical_id FROM coding_live_agent_links l "
            "JOIN coding_live_collectors c ON c.user_id = l.user_id AND c.revoked_at IS NULL "
            "AND ((l.container_id != '' AND c.container_id = l.container_id) "
            "OR (l.machine != '' AND c.container_id = '' AND c.machine = l.machine)) "
            "JOIN coding_live_sessions s ON s.collector_id = c.collector_id AND s.user_id = l.user_id "
            "WHERE l.user_id = ?", (user_id,))
        return [tuple(r) for r in rows]
