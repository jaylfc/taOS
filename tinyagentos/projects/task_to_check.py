"""A claimed card that waits to be checked (part of ``ProjectTaskStore``).

Not a status: the card stays ``claimed`` and keeps its holder, so the ready
list, the dispatcher, strikes and every other reader of ``status`` are
unchanged. ``to_check_at`` says since when it waits. It belongs to the claim;
the trigger in ``task_status_line.py`` clears it when the claim ends.
"""
from __future__ import annotations

import time

_HOLDER_ONLY = "Only the card's holder, the project owner or an admin may do that."


class TaskToCheckMixin:
    """Needs ``get_task``, ``add_comment``, ``_tx``, ``_publish`` and ``_record_audit``."""

    async def mark_to_check(
        self, task_id: str, actor: str, *, holder_only: bool = True
    ) -> tuple[int, str] | None:
        """Returns None, or ``(http_status, sentence)``. A card that already
        waits keeps its first time and is not an error."""
        return await self._set_to_check(task_id, actor, time.time(), "", holder_only)

    async def send_back(
        self, task_id: str, actor: str, comment: str = "", *, holder_only: bool = True
    ) -> tuple[int, str] | None:
        """End the wait. A non-empty *comment* is saved on the card with it."""
        return await self._set_to_check(task_id, actor, None, comment.strip(), holder_only)

    async def _set_to_check(
        self, task_id: str, actor: str, at: float | None, comment: str, holder_only: bool
    ) -> tuple[int, str] | None:
        where = f"id = ? AND status = 'claimed' AND to_check_at IS {'NULL' if at else 'NOT NULL'}"
        params: list = [at, time.time(), task_id]
        if holder_only:
            where += " AND claimed_by = ?"
            params.append(actor)
        async with self._tx():  # the comment and the change land together
            cursor = await self._db.execute(
                f"UPDATE project_tasks SET to_check_at = ?, updated_at = ? WHERE {where}", params
            )
            changed = cursor.rowcount == 1
            if changed and comment:
                await self.add_comment(task_id, actor, comment)
        task = await self.get_task(task_id)
        if task is None:
            return 404, "not found"
        if not changed:
            if holder_only and task["claimed_by"] != actor:
                return 403, _HOLDER_ONLY
            if task["status"] != "claimed":
                return 409, "Only a claimed card can wait to be checked."
            return None if at else (409, "This card is not waiting to be checked.")
        await self._publish(task["project_id"], "task.updated", {"id": task_id, "patch": {"to_check_at": task["to_check_at"]}})
        await self._record_audit(
            task_id, "task.to_check" if at else "task.sent_back", actor,
            "claimed", "claimed", project_id=task["project_id"],
        )
        return None
