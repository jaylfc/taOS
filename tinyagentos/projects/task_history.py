"""Task history: append-only event writer, revert, search, archive mirror.

Extracted verbatim from projects/task_store.py (tsk-jn37rt round 4 split).
TaskHistoryMixin composes TaskRecordMixin (task_history_record.py) with the core
event writer and history read/revert/search methods; ProjectTaskStore mixes the
whole in. Behaviour is unchanged: events are still written inside each mutation
transaction.
"""
from __future__ import annotations

import json
import logging
import time
from typing import TYPE_CHECKING

from tinyagentos.projects.ids import new_id
from tinyagentos.projects.task_history_record import TaskRecordMixin

if TYPE_CHECKING:
    from tinyagentos.agent_registry_store import AgentRegistryStore

logger = logging.getLogger(__name__)

HISTORY_SCHEMA = """
CREATE TABLE IF NOT EXISTS task_events (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    actor_kind TEXT NOT NULL DEFAULT 'human',
    action TEXT NOT NULL,
    field TEXT,
    before_json TEXT,
    after_json TEXT,
    ts REAL NOT NULL,
    project_name TEXT,
    project_slug TEXT,
    element_id TEXT,
    task_title TEXT,
    actor_handle TEXT,
    context_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_task_events_task ON task_events(task_id, ts);
CREATE INDEX IF NOT EXISTS idx_task_events_project ON task_events(project_id, ts);
CREATE INDEX IF NOT EXISTS idx_task_events_actor ON task_events(actor_id, ts);
"""

class TaskHistoryMixin(TaskRecordMixin):
    """History read/write behaviour for ProjectTaskStore (tsk-jn37rt)."""

    def set_memory_archive(self, archive) -> None:
        """Late-bind the taOSmd archive writer (tsk-jn37rt).

        Card history events are mirrored to the taOSmd archive best-effort
        ("memory is comms": kept forever, searchable). The archive is opened by
        the lifespan AFTER the stores are constructed, so the factory wires it
        in here; ``None`` (no archive, or a store used outside the app) simply
        skips the mirror. Idempotent; safe to call more than once.
        """
        self._archive = archive

    def set_agent_registry(self, registry: "AgentRegistryStore") -> None:
        """Late-bind the agent registry for handle resolution (tsk-jn37rt).

        The registry store is built in the lifespan after the task store, so
        the factory wires it in here (same late-binding pattern as the event
        bus and the archive). When absent, agent actors simply record no
        ``actor_handle`` -- the id is still captured.
        """
        self._agent_registry = registry

    def late_bind(self, *, event_bus=None, archive=None, registry=None) -> None:
        """Wire the lifespan-built collaborators in one call (keeps app.py from growing).

        The OS event bus (tsk-yh36f7), the taOSmd archive mirror and the agent registry
        (tsk-jn37rt) are all built after this store, so the lifespan hands them over here.
        """
        self.set_event_bus(event_bus)
        self.set_memory_archive(archive)
        self.set_agent_registry(registry)

    async def _resolve_actor_handle(self, actor_id: str) -> str | None:
        """The actor's registry handle, or None for humans / unknown agents.

        Best-effort: a registry miss or lookup failure leaves the handle NULL
        rather than failing the mutation that is already inside its write
        transaction.
        """
        if self._agent_registry is None or not actor_id:
            return None
        try:
            record = await self._agent_registry.get(actor_id)
        except Exception:
            logger.debug("actor handle lookup failed for %s", actor_id, exc_info=True)
            return None
        if record is None:
            return None
        handle = record.get("handle") or None
        return handle or None

    async def _record_event(
        self,
        task_id: str,
        project_id: str,
        actor_id: str,
        action: str,
        *,
        actor_kind: str = "human",
        field: str | None = None,
        before=None,
        after=None,
        actor: str | None = None,
        context: dict | None = None,
        actor_handle: str | None = None,
        task_title: str | None = None,
        element_id: str | None = None,
    ) -> str:
        """Append one append-only history event (tsk-jn37rt).

        Called INSIDE the mutation's own ``async with self._tx():`` block so
        the event commits with the change it describes (or not at all). Rows
        are never updated or deleted: the only statements that touch
        ``task_events`` are this INSERT and the SELECTs that read history.

        ``actor`` overrides the recorded actor id (the lifecycle methods take
        their own actor parameter name); when absent, ``actor_id`` is used.

        Denormalised context (tsk-jn37rt AMENDMENT): the project name/slug,
        the card title and element, and the actor's registry handle are
        resolved AT EVENT TIME and written onto the row, so the event keeps
        telling the truth after a later rename, move or delete. ``context``
        carries the caller-supplied bundle (via, origin host, trace id,
        reason); it is stored as one JSON object, or NULL when absent.
        """
        aid = actor if actor is not None else actor_id
        project_name = None
        project_slug = None
        if self._project_store is not None and project_id:
            try:
                project = await self._project_store.get_project(project_id)
            except Exception:
                project = None
            if project is not None:
                project_name = project.get("name")
                project_slug = project.get("slug")
        if task_title is None or element_id is None:
            # Read the row inside this event's own transaction: the mutation's
            # writes are already visible to the owning task's reads, so this
            # is the state AT EVENT TIME. A failure leaves the columns NULL
            # rather than failing the mutation that already committed.
            try:
                async with self._read(
                    "SELECT title, element_id FROM project_tasks WHERE id = ?",
                    (task_id,),
                ) as cur:
                    trow = await cur.fetchone()
                if trow is not None:
                    if task_title is None:
                        task_title = trow[0]
                    if element_id is None:
                        element_id = trow[1]
            except Exception:
                logger.debug("task context read failed for %s", task_id, exc_info=True)
        if actor_handle is None and actor_kind == "agent":
            actor_handle = await self._resolve_actor_handle(aid)
        eid = await self._insert_with_retry(
            """INSERT INTO task_events
               (id, task_id, project_id, actor_id, actor_kind, action, field,
                before_json, after_json, ts, project_name, project_slug,
                element_id, task_title, actor_handle, context_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                new_id("evt"), task_id, project_id, aid, actor_kind, action,
                field,
                json.dumps(before) if before is not None or field is not None else None,
                json.dumps(after) if after is not None else None,
                time.time(),
                project_name, project_slug, element_id, task_title,
                actor_handle,
                json.dumps(context) if context else None,
            ),
            id_index=0,
            new_id_fn=lambda: new_id("evt"),
        )
        await self._mirror_event_to_archive(
            eid, task_id, project_id, aid, actor_kind, action, field,
            before, after, project_name, project_slug, element_id, task_title,
            actor_handle, context,
        )
        return eid

    async def _mirror_event_to_archive(self, *args) -> None:
        """Queue a best-effort taOSmd mirror of one event; never blocks a write.

        The archive lives in the controller's one-writer registry and may not be
        open yet (or at all outside the app); a failure here must never roll
        back or stall the task mutation that already committed, so the mirror
        runs as a post-commit effect with its own error guard.  It is queued on
        the enclosing transaction's after-commit list (NOT detached with
        ``loop.create_task``): detached, it fired before the commit and survived
        a rollback, mirroring events that never happened, and the dropped task
        reference could be garbage-collected mid-run.  ``_after_commit`` keeps a
        strong reference, runs the effect once the outermost scope commits, and
        drops it when that scope rolls back.
        """
        if self._archive is None:
            return
        archive = self._archive  # narrowed: not None on this path
        (
            eid, task_id, project_id, aid, actor_kind, action, field,
            before, after, project_name, project_slug, element_id, task_title,
            actor_handle, context,
        ) = args

        async def _mirror() -> None:
            try:
                await archive.record(
                    event_type="task_event",
                    data={
                        "event_id": eid,
                        "task_id": task_id,
                        "project_id": project_id,
                        "project_name": project_name,
                        "project_slug": project_slug,
                        "element_id": element_id,
                        "actor_id": aid,
                        "actor_kind": actor_kind,
                        "actor_handle": actor_handle,
                        "action": action,
                        "field": field,
                        "before": before,
                        "after": after,
                        "task_title": task_title,
                        "context": context,
                    },
                    agent_name="projects",
                    summary=f"{action} {field or ''} on {task_id} by {aid}".strip(),
                )
            except Exception:
                logger.warning(
                    "task history archive mirror failed for event %s", eid,
                    exc_info=True,
                )

        await self._after_commit(_mirror)

    async def list_history(self, task_id: str) -> list[dict]:
        """The task's history, NEWEST FIRST, with before/after parsed.

        ``before_json``/``after_json`` are decoded back into their Python
        values (``None`` stays ``None``) so consumers never re-parse JSON.
        """
        async with self._read(
            "SELECT * FROM task_events WHERE task_id = ? ORDER BY ts DESC, id DESC",
            (task_id,),
        ) as cur:
            rows = await cur.fetchall()
            keys = [d[0] for d in cur.description]
        out: list[dict] = []
        for row in rows:
            e = dict(zip(keys, row))
            for f in ("before_json", "after_json"):
                if e.get(f) is not None:
                    try:
                        e[f] = json.loads(e[f])
                    except (ValueError, TypeError):
                        pass  # legacy/corrupt payload: keep the raw text
            out.append(e)
        return out

    _REVERTABLE_FIELDS = (
        "title", "body", "priority", "labels", "assignee_id",
        "parent_task_id", "element_id",
    )

    async def search_history(
        self,
        *,
        project_ids: "list[str] | None" = None,
        task_id: str | None = None,
        actor_id: str | None = None,
        action: str | None = None,
        field: str | None = None,
        ts_from: float | None = None,
        ts_to: float | None = None,
        query: str | None = None,
        limit: int = 200,
    ) -> list[dict]:
        """Cross-project history search (tsk-jn37rt AMENDMENT).

        Every filter is optional and they AND together: ``project_ids``
        restricts to a set of projects (None = no restriction, caller's
        responsibility to scope), ``task_id`` / ``actor_id`` / ``action`` /
        ``field`` are exact matches, ``ts_from`` / ``ts_to`` bound the event
        time, and ``query`` is free text matched (case-insensitive LIKE)
        against the denormalised project name/slug, the card title, the actor
        handle, and the before/after JSON payloads. Newest first.

        Returns plain dicts with the stored column names; ``before_json`` /
        ``after_json`` / ``context_json`` are parsed back to Python values so
        consumers never re-parse.
        """
        if limit < 1 or limit > 500:
            raise ValueError("limit must be between 1 and 500")
        conds: list[str] = []
        params: list = []
        if project_ids is not None:
            if not project_ids:
                return []
            placeholders = ",".join("?" for _ in project_ids)
            conds.append(f"project_id IN ({placeholders})")
            params.extend(project_ids)
        if task_id is not None:
            conds.append("task_id = ?")
            params.append(task_id)
        if actor_id is not None:
            conds.append("actor_id = ?")
            params.append(actor_id)
        if action is not None:
            conds.append("action = ?")
            params.append(action)
        if field is not None:
            conds.append("field = ?")
            params.append(field)
        if ts_from is not None:
            conds.append("ts >= ?")
            params.append(ts_from)
        if ts_to is not None:
            conds.append("ts <= ?")
            params.append(ts_to)
        if query:
            # Escape LIKE wildcards so a literal %, _ or the escape char in the
            # query matches itself instead of acting as a wildcard (SQLite has
            # no ESCAPE-less literal LIKE; we pick \ and declare it).
            escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{escaped}%"
            like_clause = (
                "LIKE ? ESCAPE '\\'"
            )
            conds.append(
                f"(project_name {like_clause} OR project_slug {like_clause} "
                f"OR task_title {like_clause} "
                f"OR actor_handle {like_clause} OR before_json {like_clause} "
                f"OR after_json {like_clause} "
                f"OR context_json {like_clause})"
            )
            params.extend([like] * 7)
        where = f"WHERE {' AND '.join(conds)}" if conds else ""
        sql = (
            f"SELECT * FROM task_events {where} "
            "ORDER BY ts DESC, id DESC LIMIT ?"
        )
        params.append(limit)
        async with self._read(sql, params) as cur:
            rows = await cur.fetchall()
            keys = [d[0] for d in cur.description]
        out: list[dict] = []
        for row in rows:
            e = dict(zip(keys, row))
            for f in ("before_json", "after_json", "context_json"):
                if e.get(f) is not None:
                    try:
                        e[f] = json.loads(e[f])
                    except (ValueError, TypeError):
                        pass  # legacy/corrupt payload: keep the raw text
            out.append(e)
        return out

    async def revert_event(
        self, task_id: str, event_id: str, actor: str, *, actor_kind: str = "human"
    ) -> dict:
        """Restore one event's before value as a NEW event (tsk-jn37rt).

        Field-scoped: only the event's own ``field`` column is written back,
        through the same column the original mutation touched. The revert is
        itself recorded (action ``task.reverted``, actor = the reverter, and
        the reverted event id in the envelope) -- the history stays append-only.

        Raises ValueError when the event is unknown, belongs to another task,
        or carries no revertable field (lifecycle/comment/relationship events
        have no single field to restore).
        """
        async with self._read(
            "SELECT * FROM task_events WHERE id = ?", (event_id,)
        ) as cur:
            row = await cur.fetchone()
            keys = [d[0] for d in cur.description]
        if row is None:
            raise ValueError(f"event not found: {event_id}")
        event = dict(zip(keys, row))
        if event["task_id"] != task_id:
            raise ValueError("event does not belong to this task")
        field = event.get("field")
        if field not in self._REVERTABLE_FIELDS:
            raise ValueError(
                f"event action {event['action']!r} is not revertable"
            )
        try:
            before = json.loads(event["before_json"]) if event["before_json"] is not None else None
        except (ValueError, TypeError):
            raise ValueError("event payload is not valid JSON") from None
        project_id = event["project_id"]
        now = time.time()
        serialised = json.dumps(before) if field == "labels" else before
        async with self._tx():
            await self._db.execute(
                f"UPDATE project_tasks SET {field} = ?, updated_at = ? WHERE id = ?",
                (serialised, now, task_id),
            )
            eid = await self._record_event(
                task_id, project_id, actor, "task.reverted",
                actor_kind=actor_kind, field=field,
                before=before, after={"value": before, "reverts": event_id},
                actor=actor,
            )
        return {
            "id": eid,
            "task_id": task_id,
            "project_id": project_id,
            "actor_id": actor,
            "actor_kind": actor_kind,
            "action": "task.reverted",
            "field": field,
            "before": before,
            "after": {"value": before, "reverts": event_id},
        }
