"""One running to-do list per agent, kept for good (tsk-gs5qe4).

The agent list is its own store, with new tables in the SAME database file as
TodoStore (todo.db). That store is the only master: the person's own To do and
a project's own lists stay exactly as they are, and ProjectsDBStore gets no row,
no copy and no reference.

Rules this store enforces (the card's words):
- the person's words (``asked``) are written once and never changed after;
- ``done`` needs proof (1..4000 chars), ``dropped`` needs a reason (1..4000);
- nothing is deleted: there is no delete method here and no delete route;
- every change writes one row to the history table (item, version, who, when,
  what changed), so going back to open keeps the old proof in the history;
- every change carries the version it is based on; a stale one is refused with
  a ConflictError carrying the present item. The version check is atomic: the
  read, the compare and the write happen inside one transaction, and the UPDATE
  carries ``WHERE id = ? AND version = ?`` so two changes from the same version
  cannot both win.

State machine: open, working, asks, done, dropped.
"""

from __future__ import annotations

import time

from tinyagentos.base_store import BaseStore
from tinyagentos.todo.agent_list_history import AgentListHistoryMixin
from tinyagentos.todo.agent_list_schema import (
    ASKED_MAX,
    AGENT_LIST_SCHEMA,
    ConflictError,
    new_id,
    row,
)


class AgentListStore(AgentListHistoryMixin, BaseStore):
    """SQLite store for per-agent running to-do lists. Lives in todo.db."""

    SCHEMA = AGENT_LIST_SCHEMA

    async def _post_init(self) -> None:
        # An existing database from before the UNIQUE(item_id, version) constraint
        # (point 5) is rebuilt to carry it; a fresh database already has it from
        # SCHEMA and the rebuild keeps its rows. Guarded by a PRAGMA check so it
        # runs at most once (the sanctioned retrofit pattern, not a migration).
        await self._ensure_history_unique()

    async def _ensure_history_unique(self) -> None:
        cur = await self._db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' "
            "AND name='agent_list_history'"
        )
        raw = await cur.fetchone()
        if raw is None:
            return
        ddl = raw[0] or ""
        if "UNIQUE(item_id, version)" in ddl.replace(" ", ""):
            return
        await self._db.executescript(
            """
            CREATE TABLE agent_list_history_new (
                id          TEXT PRIMARY KEY,
                item_id     TEXT NOT NULL,
                version     INTEGER NOT NULL,
                who         TEXT NOT NULL DEFAULT '',
                changed_at  REAL NOT NULL,
                what        TEXT NOT NULL DEFAULT '{}',
                UNIQUE(item_id, version)
            );
            INSERT OR IGNORE INTO agent_list_history_new
                (id, item_id, version, who, changed_at, what)
                SELECT id, item_id, version, who, changed_at, what FROM agent_list_history;
            DROP TABLE agent_list_history;
            ALTER TABLE agent_list_history_new RENAME TO agent_list_history;
            CREATE INDEX IF NOT EXISTS idx_agent_list_history_item
                ON agent_list_history(item_id, version);
            """
        )
        await self._db.commit()

    # ------------------------------------------------------------------ items

    async def add_item(
        self,
        *,
        agent_id: str,
        text: str,
        asked: str = "",
        added_by: str = "",
        project_id: str | None = None,
        card_id: str | None = None,
        question_id: str | None = None,
    ) -> dict:
        """Create one item. ``asked`` is written once and never changed after."""
        created = await self.add_items([(
            text, asked, added_by, project_id, card_id, question_id,
        )], agent_id=agent_id)
        return created[0]

    async def add_items(self, entries: list[tuple], *, agent_id: str) -> list[dict]:
        """Create several items in ONE transaction, all or none (point 6).

        Every entry is validated before any write, so one bad item leaves the
        whole request unwritten. Each entry is
        ``(text, asked, added_by, project_id, card_id, question_id)``.
        """
        if not entries:
            return []
        # Validate everything first: all or none.
        prepared = []
        for text, asked, added_by, project_id, card_id, question_id in entries:
            text = (text or "").strip()
            if not text:
                raise ValueError("Item text cannot be empty or whitespace-only")
            if len(asked or "") > ASKED_MAX:
                raise ValueError("asked is longer than the allowed maximum")
            prepared.append((text, asked or "", added_by, project_id, card_id, question_id))

        now = time.time()
        ids: list[str] = []

        async def work():
            # Position continues after the current maximum for this agent.
            cur = await self._db.execute(
                "SELECT COALESCE(MAX(position), -1) FROM agent_list_items WHERE agent_id = ?",
                (agent_id,),
            )
            max_pos = (await cur.fetchone())[0]
            for offset, (text, asked, added_by, project_id, card_id, question_id) in enumerate(prepared):
                item_id = new_id("ali")
                ids.append(item_id)
                await self._db.execute(
                    "INSERT INTO agent_list_items "
                    "(id, agent_id, text, asked, state, project_id, position, "
                    " added_by, card_id, question_id, version, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?, ?, 1, ?, ?)",
                    (item_id, agent_id, text, asked, project_id, max_pos + 1 + offset,
                     added_by, card_id, question_id, now, now),
                )
                await self._write_history(
                    item_id=item_id, version=1, who=added_by, at=now,
                    changes={"created": True, "state": "open", "text": text},
                )

        await self._immediate_write(work, what="agent_list_store.add_items")
        return [await self.get_item(i) for i in ids]

    async def get_item(self, item_id: str) -> dict | None:
        cur = await self._db.execute(
            "SELECT * FROM agent_list_items WHERE id = ?", (item_id,)
        )
        raw = await cur.fetchone()
        if raw is None:
            return None
        return row(cur.description, raw)

    async def list_items(
        self,
        *,
        agent_id: str | None = None,
        project_id: str | None = None,
        state: str | None = None,
    ) -> list[dict]:
        """Read items, optionally filtered by agent, project and state.

        The project filter returns only that project's items and gives no hint
        of the others: no count, title or order leaks across the boundary.
        """
        where: list[str] = []
        params: list = []
        if agent_id is not None:
            where.append("agent_id = ?")
            params.append(agent_id)
        if project_id is not None:
            where.append("project_id = ?")
            params.append(project_id)
        if state is not None:
            where.append("state = ?")
            params.append(state)
        q = "SELECT * FROM agent_list_items"
        if where:
            q += " WHERE " + " AND ".join(where)
        q += " ORDER BY position"
        cur = await self._db.execute(q, tuple(params))
        rows = await cur.fetchall()
        return [row(cur.description, r) for r in rows]

    async def change_item(
        self,
        item_id: str,
        *,
        by: str = "",
        base_version: int | None = None,
        state: str | None = None,
        proof: str | None = None,
        reason: str | None = None,
        position: int | None = None,
        project_id: str | None = None,
        card_id: str | None = None,
        question_id: str | None = None,
        text: str | None = None,
    ) -> dict:
        """Apply a change. ``asked`` is never accepted: the person's words are
        written once and never changed after creation. ``text`` is correctable;
        the previous text goes to the history row (point 10).

        Entering ``done`` requires proof; entering ``dropped`` requires a
        reason. ``base_version`` is REQUIRED: the read, the compare and the
        write happen inside one transaction and the UPDATE carries
        ``WHERE id = ? AND version = ?``, so a stale change is refused with a
        ConflictError carrying the present item and two changes from the same
        version cannot both win (point 5).
        """
        if base_version is None:
            raise ValueError("base_version is required")

        existing = await self.get_item(item_id)
        if existing is None:
            raise KeyError(item_id)

        sets, params, changes = self._collect_change(
            existing,
            state=state, proof=proof, reason=reason, text=text,
            position=position, project_id=project_id, card_id=card_id,
            question_id=question_id,
        )

        if not sets:
            return existing

        new_version = existing["version"] + 1
        now = time.time()

        async def work():
            # The compare is in the WHERE: a row whose version moved since the
            # read matches no row, so the second of two same-version changes
            # writes nothing and is refused (point 5).
            await self._db.execute(
                f"UPDATE agent_list_items SET {', '.join(sets + ['version = ?', 'updated_at = ?'])} "
                "WHERE id = ? AND version = ?",
                tuple(params + [new_version, now, item_id, base_version]),
            )
            cur = await self._db.execute(
                "SELECT changes()",
            )
            changed = (await cur.fetchone())[0]
            if not changed:
                present = await self.get_item(item_id)
                raise ConflictError(present)
            await self._write_history(
                item_id=item_id, version=new_version, who=by, at=now,
                changes=changes,
            )

        await self._immediate_write(work, what="agent_list_store.change_item")
        return await self.get_item(item_id)

    async def current_version(self, item_id: str) -> int | None:
        cur = await self._db.execute(
            "SELECT version FROM agent_list_items WHERE id = ?", (item_id,)
        )
        raw = await cur.fetchone()
        return raw[0] if raw is not None else None

    # NOTE: there is deliberately no delete_item or delete method. The new kind
    # has no delete at all, in the store or on a route; the old kinds keep theirs.
