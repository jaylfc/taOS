"""Per-mutation history recording helpers + the task_events schema upgrade.

Split out of task_history.py (tsk-jn37rt round 4 split) so both modules stay
under the 500-line file-size cap. TaskRecordMixin carries the helpers the
task mutations call to record one event each (status transitions, field
updates, comments, relationships) and the idempotent schema upgrade that
stamps one 'imported' event per pre-existing card. TaskHistoryMixin in
task_history.py composes this mixin; ProjectTaskStore mixes the whole in.
"""
from __future__ import annotations

import json
import logging
import sqlite3

from tinyagentos.projects.ids import new_id

logger = logging.getLogger(__name__)

class TaskRecordMixin:
    """Per-mutation history recording helpers (tsk-jn37rt)."""

    # Late-bound history collaborators, initialised by the host store so the
    # mixin needs no __init__ of its own (ProjectTaskStore sets these via
    # set_memory_archive / set_agent_registry after construction).
    _archive = None
    _agent_registry = None

    async def _record_created_event(
        self, task_id: str, project_id: str, created_by: str, title: str, *,
        actor_kind: str = "human", context: dict | None = None,
        actor_handle: str | None = None,
    ) -> None:
        """One event for a new task (create_task). Verbatim from the inline block."""
        await self._record_event(
            task_id, project_id, created_by, "task.created",
            actor_kind=actor_kind,
            after={"title": title},
            actor=created_by,
            context=context,
            actor_handle=actor_handle,
        )

    async def _read_status_before(self, task_id: str) -> tuple[str, str]:
        """Pre-read (project_id, status) inside the caller's tx (close/quarantine).

        Verbatim from the per-mutation in-tx pre-reads: under BEGIN IMMEDIATE no
        other writer can move the row between this read and the UPDATE, so the
        event's before status is the real one.
        """
        async with self._read(
            "SELECT project_id, status FROM project_tasks WHERE id = ?",
            (task_id,),
        ) as cur:
            prow = await cur.fetchone()
        return (prow[0] if prow else "", prow[1] if prow else "")

    async def _read_project_id_if(self, task_id: str, status: str) -> str:
        """Pre-read project_id gated on ``status`` (reopen/unquarantine).

        The WHERE status guard makes a non-match a no-op, so the event only
        lands on a real transition. Verbatim from the per-mutation pre-reads.
        """
        async with self._read(
            "SELECT project_id FROM project_tasks WHERE id = ? AND status = ?",
            (task_id, status),
        ) as cur:
            prow = await cur.fetchone()
        return prow[0] if prow else ""

    async def _record_status_event(
        self, task_id: str, actor: str, action: str,
        from_status: str, to_status: str, *,
        actor_kind: str = "human", context: dict | None = None,
        project_id: str | None = None,
    ) -> None:
        """Record a status-transition event; reads project_id in the caller's tx.

        Shared by the lifecycle mutations (claim/release/park/close/reopen/
        quarantine/unquarantine). ``from_status`` is supplied by the caller
        (static, or pre-read inside the tx before the UPDATE for close and
        quarantine). Verbatim event shape from the per-mutation blocks.
        ``project_id`` may be passed by callers that already pre-read it;
        otherwise it is read here.
        """
        if project_id is None:
            async with self._read(
                "SELECT project_id FROM project_tasks WHERE id = ?", (task_id,)
            ) as cur:
                prow = await cur.fetchone()
            project_id = prow[0] if prow else ""
        await self._record_event(
            task_id, project_id, actor, action,
            actor_kind=actor_kind, field="status",
            before=from_status, after=to_status, actor=actor,
            context=context,
        )

    async def _read_history_before_values(self, task_id: str) -> dict:
        """Capture the BEFORE values of every updateable field (update_task).

        Reads inside the caller's transaction so the before/after pairs are
        correct. Verbatim from update_task's in-tx pre-read.
        """
        before_values: dict = {}
        async with self._read(
            "SELECT project_id, title, body, priority, labels, status, "
            "assignee_id, parent_task_id, element_id FROM project_tasks WHERE id = ?",
            (task_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is not None:
            keys = [d[0] for d in cur.description]
            before_values = dict(zip(keys, row))
        return before_values

    async def _record_field_updates(
        self, task_id: str, before_values: dict, patch: dict,
        actor: str, *, actor_kind: str = "human", context: dict | None = None,
    ) -> None:
        """One event per changed field (update_task), with the pre-edit value.

        Verbatim from update_task's per-field history loop.
        """
        project_id = before_values.get("project_id") or ""
        for col, new_value in patch.items():
            if col in ("claimed_by", "claimed_at"):
                continue  # claim bookkeeping rides the status event
            old = before_values.get(col)
            if col == "labels" and isinstance(old, str):
                try:
                    old = json.loads(old)
                except (ValueError, TypeError):
                    pass
            await self._record_event(
                task_id, project_id, actor, "task.updated",
                actor_kind=actor_kind, field=col,
                before=old, after=new_value, actor=actor,
                context=context,
            )

    async def _record_comment_event(
        self, task_id: str, author_id: str, cid: str, body: str,
        replies_to_comment_id: str | None, *, actor_kind: str = "human",
        context: dict | None = None,
    ) -> None:
        """One event for a new comment (add_comment); reads project_id in-tx."""
        async with self._read(
            "SELECT project_id FROM project_tasks WHERE id = ?", (task_id,)
        ) as cur:
            prow = await cur.fetchone()
        project_id = prow[0] if prow else ""
        await self._record_event(
            task_id, project_id, author_id, "comment.added",
            actor_kind=actor_kind, field=None,
            after={"id": cid, "body": body, "replies_to_comment_id": replies_to_comment_id},
            actor=author_id, context=context,
        )

    async def _record_relationship_added_event(
        self, from_task_id: str, project_id: str, created_by: str,
        rid: str, to_task_id: str, kind: str, *, actor_kind: str = "human",
        context: dict | None = None,
    ) -> None:
        """One event on the dependent task for a new relationship (add_relationship)."""
        await self._record_event(
            from_task_id, project_id, created_by, "relationship.added",
            field=None,
            after={"id": rid, "to_task_id": to_task_id, "kind": kind},
            actor=created_by, actor_kind=actor_kind, context=context,
        )

    async def _record_relationship_removed_event(
        self, relationship_id: str, actor: str,
    ) -> None:
        """Read the edge, then record its removal (remove_relationship)."""
        async with self._read(
            "SELECT from_task_id, to_task_id, kind, project_id FROM task_relationships WHERE id = ?",
            (relationship_id,),
        ) as cur:
            row = await cur.fetchone()
        keys = [d[0] for d in cur.description] if row is not None else []
        edge = dict(zip(keys, row)) if row is not None else None
        await self._db.execute(
            "DELETE FROM task_relationships WHERE id = ?", (relationship_id,)
        )
        if edge is not None:
            await self._record_event(
                edge["from_task_id"], edge["project_id"], actor, "relationship.removed",
                field=None,
                after={"id": relationship_id, "to_task_id": edge["to_task_id"], "kind": edge["kind"]},
                actor=actor,
            )

    async def _upgrade_history_schema(self) -> None:
        """Create/upgrade task_events + stamp imported events (verbatim
        from _post_init). Fresh installs get the table from HISTORY_SCHEMA;
        older databases get it here. Idempotent.
        """
        # tsk-jn37rt: task_events upgrade. Fresh installs already have the
        # table from SCHEMA; databases created before this feature get it
        # here (CREATE TABLE IF NOT EXISTS is a no-op on fresh installs).
        # Then stamp ONE 'imported' event per pre-existing card that has no
        # history at all, so the "nothing forgotten" rule covers cards that
        # predate the feature. Idempotent: cards that already have events are
        # skipped, so re-running init never duplicates the imported row.
        async with self._tx():
            await self._db.execute(
                """CREATE TABLE IF NOT EXISTS task_events (
                       id TEXT PRIMARY KEY,
                       task_id TEXT NOT NULL,
                       project_id TEXT NOT NULL,
                       actor_id TEXT NOT NULL,
                       actor_kind TEXT NOT NULL DEFAULT 'human',
                       action TEXT NOT NULL,
                       field TEXT,
                       before_json TEXT,
                       after_json TEXT,
                       ts REAL NOT NULL
                   )"""
            )
            await self._db.execute(
                "CREATE INDEX IF NOT EXISTS idx_task_events_task ON task_events(task_id, ts)"
            )
            await self._db.execute(
                "CREATE INDEX IF NOT EXISTS idx_task_events_project ON task_events(project_id, ts)"
            )
            await self._db.execute(
                "CREATE INDEX IF NOT EXISTS idx_task_events_actor ON task_events(actor_id, ts)"
            )
            # tsk-jn37rt AMENDMENT: denormalised per-event context. Additive,
            # nullable columns; existing databases (pre-fix-round) get them
            # added here and their rows keep NULL context, which is correct --
            # the context was never captured for them.
            for col in (
                "project_name TEXT", "project_slug TEXT", "element_id TEXT",
                "task_title TEXT", "actor_handle TEXT", "context_json TEXT",
            ):
                try:
                    await self._db.execute(
                        f"ALTER TABLE task_events ADD COLUMN {col}"
                    )
                except sqlite3.OperationalError as e:
                    if "duplicate column" not in str(e):
                        raise
            async with self._db.execute(
                """SELECT t.id, t.project_id, t.created_by, t.created_at
                   FROM project_tasks t
                   WHERE NOT EXISTS (
                       SELECT 1 FROM task_events e WHERE e.task_id = t.id
                   )"""
            ) as cur:
                legacy = await cur.fetchall()
            for tid, project_id, created_by, created_at in legacy:
                await self._db.execute(
                    """INSERT INTO task_events
                       (id, task_id, project_id, actor_id, actor_kind, action, field,
                        before_json, after_json, ts)
                       VALUES (?, ?, ?, ?, 'human', 'imported', NULL, NULL, NULL, ?)""",
                    (new_id("evt"), tid, project_id, created_by or "system", created_at),
                )
