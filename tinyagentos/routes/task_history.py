"""Task-history read/revert/search routes (tsk-jn37rt round-4 split).

Verbatim move out of ``routes/projects.py`` to keep that module under the
file-size baseline. The router is mounted by ``routes/__init__.py`` with the
SAME ``_csrf`` dependency as the projects router, so the security posture is
unchanged. Shared authorisation helpers (``_authorize_task_actor``,
``_require_task_in_project``, ``_get_owned_project``, ``_beads_mark_dirty``)
stay in ``projects.py`` and are imported here -- one direction only, no cycle.
``_event_context`` also stays in ``projects.py`` (10 mutation routes use it).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tinyagentos.auth_context import CurrentUser, current_user
from tinyagentos.routes.projects import (
    _authorize_task_actor,
    _beads_mark_dirty,
    _require_task_in_project,
    _TaskRequestModelMixin,
)

router = APIRouter()


class RevertIn(_TaskRequestModelMixin, BaseModel):
    event_id: str


async def _list_project_ids_for_member(pstore, member_id: str) -> list[str]:
    """Every project id *member_id* belongs to (as owner OR member).

    Moved here from ``ProjectStore`` (tsk-jn37rt round-4 split) to keep
    ``project_store.py`` under the file-size baseline. Used to scope
    cross-project history reads to the projects a non-admin caller is
    entitled to see. An admin does not need this (they see everything).
    """
    if not member_id:
        return []
    async with pstore._read(
        """SELECT id FROM projects WHERE user_id = ?
           UNION
           SELECT project_id FROM project_members WHERE member_id = ?""",
        (member_id, member_id),
    ) as cur:
        rows = await cur.fetchall()
    return [r[0] for r in rows]

@router.get("/api/projects/{project_id}/tasks/{task_id}/history")
async def list_task_history(
    project_id: str,
    task_id: str,
    request: Request,
):
    """The task's append-only history, newest first (tsk-jn37rt).

    Members only: authorized exactly like GET comments (session owner/admin
    or an agent holding ``project_tasks`` bound to this project), with the
    existence-hiding 404 for anyone else.
    """
    pstore = request.app.state.project_store
    auth = await _authorize_task_actor(request, pstore, project_id)
    if isinstance(auth, JSONResponse):
        return auth
    store = request.app.state.project_task_store
    guard = await _require_task_in_project(store, project_id, task_id)
    if isinstance(guard, JSONResponse):
        return guard
    items = await store.list_history(task_id)
    # Expose the parsed payloads under clean keys (before/after) so consumers
    # never re-parse JSON and the wire shape matches the card's table. The
    # denormalised context (tsk-jn37rt AMENDMENT) rides along so a renamed or
    # moved card still shows the name/title it had AT EVENT TIME.
    out = []
    for e in items:
        out.append({
            "id": e["id"],
            "task_id": e["task_id"],
            "project_id": e["project_id"],
            "project_name": e.get("project_name"),
            "project_slug": e.get("project_slug"),
            "element_id": e.get("element_id"),
            "task_title": e.get("task_title"),
            "actor_id": e["actor_id"],
            "actor_kind": e["actor_kind"],
            "actor_handle": e.get("actor_handle"),
            "action": e["action"],
            "field": e["field"],
            "before": e.get("before_json"),
            "after": e.get("after_json"),
            "context": e.get("context_json"),
            "ts": e["ts"],
        })
    return {"items": out}


@router.post("/api/projects/{project_id}/tasks/{task_id}/revert")
async def revert_task_event(
    project_id: str,
    task_id: str,
    payload: RevertIn,
    request: Request,
):
    """Restore one history event's before value as a NEW event (tsk-jn37rt).

    Authorization: the project owner/admin session, the project LEAD
    (``lead_member_id``), or the ORIGINAL actor of the event being reverted.
    Anyone else gets a 403. The revert itself is recorded (action
    ``task.reverted``, actor = the reverter, ``reverts`` = the event id), so
    the history stays append-only.
    """
    pstore = request.app.state.project_store
    auth = await _authorize_task_actor(request, pstore, project_id)
    if isinstance(auth, JSONResponse):
        return auth
    actor_id, is_agent, project = auth
    store = request.app.state.project_task_store
    guard = await _require_task_in_project(store, project_id, task_id)
    if isinstance(guard, JSONResponse):
        return guard
    # Fetch the event to authorise against it: owner/lead always pass; a plain
    # actor may only revert their OWN event.
    history = await store.list_history(task_id)
    event = next((e for e in history if e["id"] == payload.event_id), None)
    if event is None:
        return JSONResponse({"error": "event not found"}, status_code=404)
    is_owner_or_admin = not is_agent  # _authorize_task_actor session path = owner/admin
    is_lead = project.get("lead_member_id") == actor_id
    is_original_actor = event.get("actor_id") == actor_id
    if not (is_owner_or_admin or is_lead or is_original_actor):
        return JSONResponse(
            {"error": "only the owner, the project lead, or the original actor may revert"},
            status_code=403,
        )
    try:
        new_event = await store.revert_event(
            task_id, payload.event_id, actor_id,
            actor_kind="agent" if is_agent else "human",
        )
    except ValueError as e:
        # Unknown event -> 404; a non-revertable event (comment, relationship,
        # lifecycle transition) -> 409: the request is well-formed but the
        # state cannot honour it.
        msg = str(e)
        code = 409 if "not revertable" in msg else 400
        return JSONResponse({"error": msg}, status_code=code)
    _beads_mark_dirty(request, project_id)
    return new_event


@router.get("/api/history/search")
async def search_history(
    request: Request,
    project_id: str | None = None,
    task_id: str | None = None,
    actor_id: str | None = None,
    action: str | None = None,
    field: str | None = None,
    ts_from: float | None = None,
    ts_to: float | None = None,
    q: str | None = None,
    limit: int = 200,
    user: CurrentUser = Depends(current_user),
):
    """Cross-project card-history search (tsk-jn37rt AMENDMENT).

    An owner/admin searches across ALL projects; a plain session member is
    scoped to the projects they own or belong to, so the search can never leak
    another project's history. Filters AND together: ``project_id`` (must be a
    project the caller may see), ``task_id``, ``actor_id``, ``action``,
    ``field``, a ``ts_from``/``ts_to`` time window, and ``q`` free text matched
    against the denormalised project name/slug, card title, actor handle and
    the before/after/context payloads. Newest first.
    """
    pstore = request.app.state.project_store
    store = request.app.state.project_task_store
    # Scope: admins see every project; everyone else only their own projects.
    if user.is_admin:
        allowed_ids: "list[str] | None" = None  # None = no restriction
    else:
        allowed_ids = await _list_project_ids_for_member(pstore, user.user_id)
        if not allowed_ids:
            return {"items": []}
    # When a specific project is requested, it must be in the allowed set
    # (admins: any project; members: only their own). Existence-hiding: a
    # project the caller cannot see answers the same empty result as one with
    # no matching events.
    if project_id is not None:
        if allowed_ids is not None and project_id not in allowed_ids:
            return {"items": []}
        # Scope the search to just this project.
        scope_ids = [project_id]
    else:
        scope_ids = allowed_ids
    if limit < 1 or limit > 500:
        return JSONResponse(
            {"error": "limit must be between 1 and 500"}, status_code=400
        )
    try:
        events = await store.search_history(
            project_ids=scope_ids,
            task_id=task_id,
            actor_id=actor_id,
            action=action,
            field=field,
            ts_from=ts_from,
            ts_to=ts_to,
            query=q,
            limit=limit,
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    out = []
    for e in events:
        out.append({
            "id": e["id"],
            "task_id": e["task_id"],
            "project_id": e["project_id"],
            "project_name": e.get("project_name"),
            "project_slug": e.get("project_slug"),
            "element_id": e.get("element_id"),
            "task_title": e.get("task_title"),
            "actor_id": e["actor_id"],
            "actor_kind": e["actor_kind"],
            "actor_handle": e.get("actor_handle"),
            "action": e["action"],
            "field": e["field"],
            "before": e.get("before_json"),
            "after": e.get("after_json"),
            "context": e.get("context_json"),
            "ts": e["ts"],
        })
    return {"items": out}
