"""Which machine an agent runs on, so that a device can show the agent's own
live session. Written by the agent's owner, or by taOS for a container it
manages; nothing a machine or an agent sends ever sets or changes a link."""
from __future__ import annotations

from collections.abc import Iterable

LINKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS coding_live_agent_links (
    canonical_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    container_id TEXT NOT NULL,
    machine TEXT NOT NULL,
    set_by TEXT NOT NULL,
    set_at REAL NOT NULL,
    project TEXT NOT NULL DEFAULT ''
);
"""

# The folder a tool was first seen in stays with the session until another
# process runs there: a session that goes to another folder is not a new one.
# None stays too: it began in a home folder, whose name is never sent.
KEEP_FIRST_PROJECT = (
    "first_project = CASE WHEN tool = excluded.tool AND tool_pid IS excluded.tool_pid "
    "AND tool_started IS excluded.tool_started "
    "THEN first_project ELSE excluded.first_project END, "
)


class AgentLinks:
    """Mixed into ``CodingLiveStore``. A container is kept by its record's id
    and a joined machine by its name: a collector id changes with every new
    credential. A row with neither means that the owner wants no link.

    ``project`` narrows a link to the sessions in one folder, "" is the whole
    machine. The machine reports it, so it separates the agents that share a
    machine and proves nothing."""

    async def _links_post_init(self, session_columns: set[str]) -> None:
        cur = await self._db.execute("PRAGMA table_info(coding_live_agent_links)")
        if "project" not in {row[1] for row in await cur.fetchall()}:
            await self._db.execute(
                "ALTER TABLE coding_live_agent_links ADD COLUMN project TEXT NOT NULL DEFAULT ''")
        if "first_project" not in session_columns:
            await self._db.execute("ALTER TABLE coding_live_sessions ADD COLUMN first_project TEXT")
            await self._db.execute("UPDATE coding_live_sessions SET first_project = project")

    async def set_agent_link(self, user_id: str, canonical_id: str, *, container_id: str = "",
                             machine: str = "", project: str = "", by_owner: bool,
                             instead_of: Iterable[str] = ()) -> bool:
        """False: the owner has decided about this agent, so taOS does not.
        ``instead_of``: other ids of the same agent; they lose theirs in the
        same write, so that of two orders at once the later one counts."""
        async def work():
            insert = (
                "INSERT INTO coding_live_agent_links "
                "(canonical_id, user_id, container_id, machine, project, set_by, set_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (canonical_id) DO UPDATE SET "
                "user_id = excluded.user_id, container_id = excluded.container_id, "
                "machine = excluded.machine, project = excluded.project, set_by = excluded.set_by, set_at = excluded.set_at "
                "WHERE excluded.set_by = 'owner' OR coding_live_agent_links.set_by = 'taos' "
                "OR coding_live_agent_links.user_id != excluded.user_id")
            said = ("owner" if by_owner else "taos", self._now())
            for other in set(instead_of) - {canonical_id}:
                await self._db.execute(insert, (other, user_id, "", "", "", *said))
            cur = await self._db.execute(
                insert, (canonical_id, user_id, container_id, machine, project, *said))
            return cur.rowcount > 0

        return await self._write(work, what="link agent")

    async def agent_links(self, user_id: str) -> dict[str, dict]:
        rows = await self._read(
            "SELECT canonical_id, container_id, machine, project, set_by FROM coding_live_agent_links "
            "WHERE user_id = ?", (user_id,))
        return {r[0]: {"container_id": r[1], "machine": r[2], "project": r[3], "set_by": r[4]} for r in rows}

    async def sessions_and_links(self, user_id: str) -> tuple[list[dict], list[tuple[str, str, bool]]]:
        """This person's sessions and ``_linked``, both of the same moment."""
        async with self._tx_lock:
            return await self._sessions_now(user_id), await self._linked(user_id)

    async def _linked(self, user_id: str) -> list[tuple[str, str, bool]]:
        """(session id, agent, sure) for every session on a machine an agent of
        this person is linked to, while that machine's line is live and theirs.

        A link with a project takes the sessions that are in that folder or
        began there. One that only came there later is not surely the agent's."""
        rows = await self._all(
            "SELECT s.id, l.canonical_id, l.project = '' OR s.first_project IS l.project "
            "FROM coding_live_agent_links l "
            "JOIN coding_live_collectors c ON c.user_id = l.user_id AND c.revoked_at IS NULL "
            "AND ((l.container_id != '' AND c.container_id = l.container_id) "
            "OR (l.machine != '' AND c.container_id = '' AND c.machine = l.machine)) "
            "JOIN coding_live_sessions s ON s.collector_id = c.collector_id AND s.user_id = l.user_id "
            "AND (l.project = '' OR s.project = l.project OR s.first_project = l.project) "
            "WHERE l.user_id = ?", (user_id,))
        return [(r[0], r[1], bool(r[2])) for r in rows]

    async def projects_to_choose(self, user_id: str) -> dict[str, list[str]]:
        """Collector id -> the folders on a machine with more than one session."""
        rows = await self._read(
            "SELECT collector_id, project FROM coding_live_sessions WHERE user_id = ?", (user_id,))
        found: dict[str, list] = {}
        for collector, project in rows:
            found.setdefault(collector, []).append(project)
        return {c: sorted({p for p in all_ if p}) for c, all_ in found.items() if len(all_) > 1}
