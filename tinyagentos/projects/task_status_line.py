"""The status line of a claimed card (part of ``ProjectTaskStore``).

One short line saying what is being done on the card right now. It belongs to
the claim: when the claim ends or the holder changes, it is gone.
"""
from __future__ import annotations

import time
import unicodedata

NOTE_MAX = 120
NOTE_INTERVAL = 10.0

# A trigger, so that no path which ends a claim (release, close, park,
# quarantine, reopen, a plain status edit, or one written later) can forget the
# line or the wait to be checked (``task_to_check.py``), and it happens in the
# same statement as the change itself.
_CLEAR_ON_CLAIM_CHANGE = """
CREATE TRIGGER task_status_line_ends_with_claim
AFTER UPDATE OF status, claimed_by ON project_tasks
WHEN OLD.status IS NOT NEW.status OR OLD.claimed_by IS NOT NEW.claimed_by
BEGIN
    UPDATE project_tasks SET status_note = '', status_note_at = NULL, to_check_at = NULL WHERE id = NEW.id;
END
"""


def _now() -> float:
    return time.time()


def clean_note(text: str) -> str:
    """One line of plain text: breaks become spaces, control characters go.

    Also removed: the direction overrides that can make a line read backwards.
    Other format characters stay, since emoji are built with them.
    """
    kept = []
    for ch in text:
        if ch in "\t\n\r\v\f\u2028\u2029":
            kept.append(" ")
        elif unicodedata.category(ch) in ("Cc", "Cs") or "\u202a" <= ch <= "\u202e" or "\u2066" <= ch <= "\u2069":
            continue
        else:
            kept.append(ch)
    return "".join(kept).strip()


class TaskStatusLineMixin:
    """Status line methods. Needs ``get_task``, ``_tx``, ``_publish`` and ``_record_audit``."""

    async def _create_claim_triggers(self) -> None:
        """Called from ``_post_init`` after the columns exist."""
        async with self._tx():
            await self._db.execute("DROP TRIGGER IF EXISTS task_status_line_ends_with_claim")
            await self._db.execute(_CLEAR_ON_CLAIM_CHANGE)

    async def set_status_note(
        self, task_id: str, actor: str, note: str, *, holder_only: bool = True
    ) -> tuple[int, str] | None:
        """Set or clear the line. Returns None, or ``(http_status, sentence)``.

        ``holder_only`` is False for the project owner and an admin. Asking for
        the line the card already has changes nothing and is not an error.
        """
        note = clean_note(note)
        if len(note) > NOTE_MAX:
            return 422, f"The status line can be at most {NOTE_MAX} characters long."
        now = _now()
        where = "id = ? AND status = 'claimed' AND status_note != ? AND (status_note_at IS NULL OR status_note_at <= ?)"
        params: list = [note, now, now, task_id, note, now - NOTE_INTERVAL]
        if holder_only:
            where += " AND claimed_by = ?"
            params.append(actor)
        async with self._tx():
            cursor = await self._db.execute(
                f"UPDATE project_tasks SET status_note = ?, status_note_at = ?, updated_at = ? WHERE {where}",
                params,
            )
            changed = cursor.rowcount == 1
        task = await self.get_task(task_id)
        if task is None:
            return 404, "not found"
        if not changed:
            if holder_only and task["claimed_by"] != actor:
                return 403, "Only the card's holder, the project owner or an admin may set the status line."
            if task["status"] != "claimed":
                return 409, "Only a claimed card has a status line."
            if task["status_note"] == note:
                return None
            return 429, f"The status line can change once every {NOTE_INTERVAL:.0f} seconds. Try again shortly."
        # From the row as it is now: the claim may have ended since the write.
        patch = {"status_note": task["status_note"], "status_note_at": task["status_note_at"]}
        await self._publish(task["project_id"], "task.updated", {"id": task_id, "patch": patch})
        await self._record_audit(
            task_id, "task.status_note", actor, "claimed", "claimed", project_id=task["project_id"]
        )
        return None
