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
  a ConflictError carrying the present item.

State machine: open, working, asks, done, dropped.
"""

from __future__ import annotations

import json
import time

from tinyagentos.base_store import BaseStore
from tinyagentos.todo.agent_list_schema import (
    ASKED_MAX,
    PROOF_MAX,
    REASON_MAX,
    STATES,
    AGENT_LIST_SCHEMA,
    ConflictError,
    new_id,
    row,
)


class AgentListStore(BaseStore):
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
        text = (text or "").strip()
        if not text:
            raise ValueError("Item text cannot be empty or whitespace-only")
        if len(asked or "") > ASKED_MAX:
            raise ValueError("asked is longer than the allowed maximum")

        item_id = new_id("ali")
        now = time.time()
        await self._db.execute("BEGIN IMMEDIATE")
        try:
            await self._db.execute(
                "INSERT INTO agent_list_items "
                "(id, agent_id, text, asked, state, project_id, position, "
                " added_by, card_id, question_id, version, created_at, updated_at) "
                "SELECT ?, ?, ?, ?, 'open', ?, "
                " COALESCE(MAX(position), -1) + 1, ?, ?, ?, 1, ?, ? "
                "FROM agent_list_items WHERE agent_id = ?",
                (item_id, agent_id, text, asked or "", project_id, added_by,
                 card_id, question_id, now, now, agent_id),
            )
            await self._write_history(
                item_id=item_id, version=1, who=added_by, at=now,
                changes={"created": True, "state": "open", "text": text},
            )
            await self._db.commit()
        except Exception:
            await self._rollback_safe("agent_list_store.add_item")
            raise
        return await self.get_item(item_id)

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
    ) -> dict:
        """Apply a change. ``asked`` is never accepted: the person's words are
        written once and never changed after creation.

        Entering ``done`` requires proof; entering ``dropped`` requires a
        reason. When ``base_version`` is given and does not match the present
        version, a ConflictError carrying the present item is raised.
        """
        existing = await self.get_item(item_id)
        if existing is None:
            raise KeyError(item_id)

        if base_version is not None and existing["version"] != base_version:
            raise ConflictError(existing)

        if state is not None and state not in STATES:
            raise ValueError(f"unknown state: {state!r}")

        changes: dict = {}
        sets: list[str] = []
        params: list = []

        if state is not None and state != existing["state"]:
            if state == "done":
                proof = (proof or "").strip()
                if not proof or len(proof) > PROOF_MAX:
                    raise ValueError("entering done requires proof (1..4000 chars)")
                sets.append("proof = ?")
                params.append(proof)
                changes["proof"] = proof
            elif state == "dropped":
                reason = (reason or "").strip()
                if not reason or len(reason) > REASON_MAX:
                    raise ValueError("entering dropped requires a reason (1..4000 chars)")
                sets.append("reason = ?")
                params.append(reason)
                changes["reason"] = reason
            sets.append("state = ?")
            params.append(state)
            changes["state"] = state

        if position is not None:
            sets.append("position = ?")
            params.append(position)
            changes["position"] = position
        if project_id is not None and project_id != existing["project_id"]:
            sets.append("project_id = ?")
            params.append(project_id)
            changes["project_id"] = project_id
        if card_id is not None and card_id != existing["card_id"]:
            sets.append("card_id = ?")
            params.append(card_id)
            changes["card_id"] = card_id
        if question_id is not None and question_id != existing["question_id"]:
            sets.append("question_id = ?")
            params.append(question_id)
            changes["question_id"] = question_id

        if not sets:
            return existing

        new_version = existing["version"] + 1
        now = time.time()
        sets.append("version = ?")
        params.append(new_version)
        sets.append("updated_at = ?")
        params.append(now)
        params.append(item_id)

        await self._db.execute("BEGIN IMMEDIATE")
        try:
            await self._db.execute(
                f"UPDATE agent_list_items SET {', '.join(sets)} WHERE id = ?",
                tuple(params),
            )
            await self._write_history(
                item_id=item_id, version=new_version, who=by, at=now,
                changes=changes,
            )
            await self._db.commit()
        except Exception:
            await self._rollback_safe("agent_list_store.change_item")
            raise
        return await self.get_item(item_id)

    async def current_version(self, item_id: str) -> int | None:
        cur = await self._db.execute(
            "SELECT version FROM agent_list_items WHERE id = ?", (item_id,)
        )
        raw = await cur.fetchone()
        return raw[0] if raw is not None else None

    # ---------------------------------------------------------------- history

    async def history_for_item(self, item_id: str) -> list[dict]:
        cur = await self._db.execute(
            "SELECT * FROM agent_list_history WHERE item_id = ? ORDER BY version",
            (item_id,),
        )
        rows = await cur.fetchall()
        out = []
        for r in rows:
            entry = row(cur.description, r)
            try:
                entry.update(json.loads(entry.get("what") or "{}"))
            except (ValueError, TypeError):
                pass
            out.append(entry)
        return out

    async def _write_history(self, *, item_id: str, version: int, who: str,
                             at: float, changes: dict) -> None:
        await self._db.execute(
            "INSERT INTO agent_list_history "
            "(id, item_id, version, who, changed_at, what) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (new_id("alh"), item_id, version, who or "", at,
             json.dumps(changes, sort_keys=True)),
        )

    # NOTE: there is deliberately no delete_item or delete method. The new kind
    # has no delete at all, in the store or on a route; the old kinds keep theirs.