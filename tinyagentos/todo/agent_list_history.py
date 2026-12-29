"""History and reorder operations for the agent list store (tsk-gs5qe4).

Kept separate from :mod:`tinyagentos.todo.agent_list_store` so both files stay
under the project's 300-line file rule. These are the write-half operations
that every change funnels through: the one history row per change, and the
multi-item reorder in a single transaction. They are mixed into
:class:`AgentListStore` so ``self`` is the store (it owns ``_db``, ``_read_item``,
``_tx_lock`` and ``_immediate_write``).

Nothing here deletes: the new kind has no delete at all, in the store or on a
route; the old kinds keep theirs.
"""

from __future__ import annotations

import json
import time

from tinyagentos.todo.agent_list_schema import (
    PROOF_MAX,
    REASON_MAX,
    STATES,
    ConflictError,
    new_id,
    row,
)


class AgentListHistoryMixin:
    """History + reorder operations mixed into :class:`AgentListStore`."""

    def _collect_change(
        self, existing: dict, *, state, proof, reason, text, position,
        project_id, card_id, question_id,
    ) -> tuple[list[str], list, dict]:
        """Validate and collect one change into ``(sets, params, changes)``.

        Kept out of the store module so it stays under the 300-line file rule.
        Entering ``done`` requires proof, ``dropped`` requires a reason, and
        ``text`` is correctable with the previous text kept for the history row
        (point 10). Raises ``ValueError`` on an invalid change.
        """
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

        # Proof and reason can be corrected while the item is in the state they
        # belong to; the earlier words stay in the history. Anywhere else they
        # are refused, never dropped in silence.
        after = state or existing["state"]
        for field, value, home, limit in (
            ("proof", proof, "done", PROOF_MAX), ("reason", reason, "dropped", REASON_MAX),
        ):
            if value is None or field in changes:
                continue
            if after != home:
                raise ValueError(f"{field} belongs to the state {home}")
            value = value.strip()
            if not value or len(value) > limit:
                raise ValueError(f"{field} must have 1..{limit} characters")
            if value != existing[field]:
                sets.append(f"{field} = ?")
                params.append(value)
                changes[field] = value

        if text is not None:
            text = (text or "").strip()
            if not text:
                raise ValueError("Item text cannot be empty or whitespace-only")
            if text != existing["text"]:
                sets.append("text = ?")
                params.append(text)
                changes["text"] = text
                changes["old_text"] = existing["text"]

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

        return sets, params, changes

    async def reorder_items(
        self, entries: list[tuple], *, agent_id: str
    ) -> list[dict]:
        """Move several items in ONE transaction (point 6).

        Each entry is ``(item_id, position, by, base_version)``; every item must
        belong to *agent_id* and match its ``base_version``, else nothing is
        written. Returns the updated items.
        """
        if not entries:
            return []
        now = time.time()

        async def work() -> list[dict]:
            moved: list[dict] = []  # a locked database runs this again
            for item_id, position, by, base_version in entries:
                cur = await self._db.execute(
                    "SELECT agent_id, version FROM agent_list_items WHERE id = ?",
                    (item_id,),
                )
                raw = await cur.fetchone()
                if raw is None or raw[0] != agent_id:
                    raise KeyError(item_id)
                if raw[1] != base_version:
                    present = await self._read_item(item_id)
                    raise ConflictError(present)
                new_version = raw[1] + 1
                await self._db.execute(
                    "UPDATE agent_list_items SET position = ?, version = ?, updated_at = ? "
                    "WHERE id = ? AND version = ?",
                    (position, new_version, now, item_id, raw[1]),
                )
                cur2 = await self._db.execute("SELECT changes()")
                if not (await cur2.fetchone())[0]:
                    present = await self._read_item(item_id)
                    raise ConflictError(present)
                await self._write_history(
                    item_id=item_id, version=new_version, who=by, at=now,
                    changes={"position": position},
                )
                moved.append(await self._read_item(item_id))
            return moved

        return await self._immediate_write(work, what="agent_list_store.reorder_items")

    # ---------------------------------------------------------------- history

    async def history_for_item(self, item_id: str) -> list[dict]:
        async with self._tx_lock:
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
