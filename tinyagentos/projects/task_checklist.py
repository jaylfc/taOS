"""Checklist items of a project task (part of ``ProjectTaskStore``)."""
from __future__ import annotations

import time

from tinyagentos.projects.ids import new_id


def _row_to_checklist_item(row, description) -> dict:
    keys = [d[0] for d in description]
    c = dict(zip(keys, row))
    c["done"] = bool(c.get("done", 0))
    c["verified"] = bool(c.get("verified", 0))
    c["reported"] = bool(c.get("reported", 0))
    c["archived"] = bool(c.get("archived", 0))
    return c


class TaskChecklistMixin:
    """Checklist methods. Needs ``get_task``, ``_publish`` and the store's database helpers."""

    async def create_checklist_item(
        self,
        task_id: str,
        text: str,
        created_by: str,
    ) -> dict:
        """Create a checklist item on a task.

        Raises ValueError if the task does not exist: the item's only route to
        a project subscriber is the task's ``project_id``, so a missing task
        leaves nothing to publish under. Resolved before the INSERT so a refusal
        never leaves an orphan row behind.
        """
        task = await self.get_task(task_id)
        if task is None:
            raise ValueError(f"task not found: {task_id}")
        now = time.time()
        async with self._tx():
            cid = await self._insert_with_retry(
                """INSERT INTO task_checklist_items
                   (id, task_id, text, done, verified, reported, archived, created_by, created_at, updated_at)
                   VALUES (?, ?, ?, 0, 0, 0, 0, ?, ?, ?)""",
                (new_id("cki"), task_id, text, created_by, now, now),
                id_index=0,
                new_id_fn=lambda: new_id("cki"),
            )
        async with self._read(
            "SELECT * FROM task_checklist_items WHERE id = ?", (cid,)
        ) as cur:
            row = await cur.fetchone()
            desc = cur.description
        item = _row_to_checklist_item(row, desc)
        await self._publish(task["project_id"], "checklist.item.created", {"id": item["id"], "text": item["text"], "task_id": task_id})
        return item

    async def list_checklist_items(
        self,
        task_id: str,
        *,
        include_archived: bool = False,
    ) -> list[dict]:
        conds = ["task_id = ?"]
        params: list = [task_id]
        if not include_archived:
            conds.append("archived = 0")
        sql = f"SELECT * FROM task_checklist_items WHERE {' AND '.join(conds)} ORDER BY created_at ASC"
        async with self._read(sql, params) as cur:
            rows = await cur.fetchall()
            desc = cur.description
        return [_row_to_checklist_item(r, desc) for r in rows]

    async def update_checklist_item(
        self,
        item_id: str,
        *,
        done: bool | None = None,
        verified: bool | None = None,
        reported: bool | None = None,
    ) -> dict | None:
        now = time.time()
        candidates: list[tuple[str, object]] = []
        if done is not None:
            candidates.append(("done", 1 if done else 0))
        if verified is not None:
            candidates.append(("verified", 1 if verified else 0))
        if reported is not None:
            candidates.append(("reported", 1 if reported else 0))
        if not candidates:
            return await self.get_checklist_item(item_id)
        sets: list[str] = []
        params: list = []
        for col, val in candidates:
            sets.append(f"{col} = ?")
            params.append(val)
        sets.append("updated_at = ?")
        params.append(now)
        params.append(item_id)
        async with self._tx():
            await self._db.execute(
                f"UPDATE task_checklist_items SET {', '.join(sets)} WHERE id = ?", params
            )
        return await self.get_checklist_item(item_id)

    async def archive_checklist_item(self, item_id: str) -> dict:
        """Archive a checklist item. Only valid if verified=1 and reported=1.

        Raises ValueError if the item cannot be archived because it lacks
        verification or a report, or because its task is gone — the task
        carries the ``project_id`` that ``checklist.item.archived`` is
        published under, and project subscribers listen at project scope only.
        Resolved before the UPDATE so a refusal leaves the item untouched.
        """
        item = await self.get_checklist_item(item_id)
        if item is None:
            raise ValueError(f"checklist item not found: {item_id}")
        if item["verified"] != 1:
            raise ValueError("item cannot be archived: not verified")
        if item["reported"] != 1:
            raise ValueError("item cannot be archived: not reported")
        task = await self.get_task(item["task_id"])
        if task is None:
            raise ValueError(f"task not found: {item['task_id']}")
        now = time.time()
        async with self._tx():
            # The invariant is enforced by the UPDATE, not only by the reads
            # above it: an update_checklist_item that cleared `verified` or
            # `reported` between the two would otherwise archive an item that
            # no longer satisfies it -- and announce the archival. Matching no
            # row is that race, so it is refused rather than reported as done.
            cursor = await self._db.execute(
                "UPDATE task_checklist_items SET archived = 1, updated_at = ? "
                "WHERE id = ? AND verified = 1 AND reported = 1",
                (now, item_id),
            )
            archived = cursor.rowcount == 1
        if not archived:
            raise ValueError(
                "item cannot be archived: verification or report was withdrawn"
            )
        await self._publish(task["project_id"], "checklist.item.archived", {"id": item_id, "task_id": item["task_id"], "archived": True})
        return await self.get_checklist_item(item_id)

    async def get_checklist_item(self, item_id: str) -> dict | None:
        async with self._read(
            "SELECT * FROM task_checklist_items WHERE id = ?", (item_id,)
        ) as cur:
            row = await cur.fetchone()
            if row is None:
                return None
            desc = cur.description
            return _row_to_checklist_item(row, desc)
