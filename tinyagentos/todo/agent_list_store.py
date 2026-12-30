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
  cannot both win;
- a public read waits for a write that is under way (one connection serves
  both), so it never shows a half-done or later undone change; a write answers
  with the rows as it left them, read inside its own transaction.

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

        async def work() -> list[dict]:
            created: list[dict] = []  # a locked database runs this again
            # Position continues after the current maximum for this agent.
            cur = await self._db.execute(
                "SELECT COALESCE(MAX(position), -1) FROM agent_list_items WHERE agent_id = ?",
                (agent_id,),
            )
            max_pos = (await cur.fetchone())[0]
            for offset, (text, asked, added_by, project_id, card_id, question_id) in enumerate(prepared):
                item_id = new_id("ali")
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
                created.append(await self._read_item(item_id))
            return created

        return await self._immediate_write(work, what="agent_list_store.add_items")

    async def get_item(self, item_id: str) -> dict | None:
        async with self._tx_lock:
            return await self._read_item(item_id)

    async def _read_item(self, item_id: str) -> dict | None:
        """``get_item`` for a caller that already holds the transaction."""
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
        async with self._tx_lock:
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

        async def work() -> dict:
            existing = await self._read_item(item_id)
            if existing is None:
                raise KeyError(item_id)
            if existing["version"] != base_version:
                raise ConflictError(existing)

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
            # The compare is in the WHERE too: a row whose version moved
            # matches no row, writes nothing and is refused (point 5).
            await self._db.execute(
                f"UPDATE agent_list_items SET {', '.join(sets + ['version = ?', 'updated_at = ?'])} "
                "WHERE id = ? AND version = ?",
                tuple(params + [new_version, now, item_id, base_version]),
            )
            cur = await self._db.execute("SELECT changes()")
            if not (await cur.fetchone())[0]:
                raise ConflictError(await self._read_item(item_id))
            await self._write_history(
                item_id=item_id, version=new_version, who=by, at=now,
                changes=changes,
            )
            return await self._read_item(item_id)

        return await self._immediate_write(work, what="agent_list_store.change_item")

    async def current_version(self, item_id: str) -> int | None:
        item = await self.get_item(item_id)
        return item["version"] if item is not None else None

    async def reopen_asked_for_question(
        self, question_id: str, item_id: str | None = None,
    ) -> list[dict]:
        """Set items back to ``open`` when the question they asked is answered.

        Only an item still in ``asks`` carrying this ``question_id`` is touched,
        so an item the agent moved on meanwhile (working/done/dropped) is NOT
        overwritten: its state and text stay exactly as they are. The reopen
        reads each item's CURRENT version inside the transaction and writes with
        ``WHERE id = ? AND version = ?`` (the version rule of step 1), so a
        change landing between the read and the write refuses instead of
        clobbering. With ``item_id`` only that item. Returns the items it reopened.
        """
        async def work() -> list[dict]:
            cur = await self._db.execute(
                "SELECT * FROM agent_list_items "
                "WHERE question_id = ? AND state = 'asks' AND (? IS NULL OR id = ?) "
                "ORDER BY position",
                (question_id, item_id, item_id),
            )
            rows = await cur.fetchall()
            reopened: list[dict] = []
            now = time.time()
            for raw in rows:
                item = row(cur.description, raw)
                new_version = item["version"] + 1
                await self._db.execute(
                    "UPDATE agent_list_items SET state = ?, version = ?, updated_at = ? "
                    "WHERE id = ? AND version = ?",
                    ("open", new_version, now, item["id"], item["version"]),
                )
                cur3 = await self._db.execute("SELECT changes()")
                if not (await cur3.fetchone())[0]:
                    # The version moved between the read and the write: the item
                    # changed meanwhile, so it is not overwritten (version rule).
                    continue
                await self._write_history(
                    item_id=item["id"], version=new_version, who="", at=now,
                    changes={"state": "open"},
                )
                reopened.append(await self._read_item(item["id"]))
            return reopened

        return await self._immediate_write(
            work, what="agent_list_store.reopen_asked_for_question"
        )

    # NOTE: there is deliberately no delete_item or delete method. The new kind
    # has no delete at all, in the store or on a route; the old kinds keep theirs.
