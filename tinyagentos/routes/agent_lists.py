"""Agent list REST API (tsk-gs5qe4): one running to-do list per agent.

Rights (the card's words):
- the agent by its own token changes its own list and reads no other;
- a person: lists of their own agents; in a project only that project's items
  of agents that belong to it; everybody else 404;
- done needs proof, dropped needs a reason (422);
- changes carry the version they are based on; an old one gets 409;
- the person's words cannot be changed by the agent (403);
- several items in one request, all or none.

Identity is the agent's OWN sign-in, never a name in the arguments. The models,
auth helpers and change notifications live in :mod:`agent_list_support`; this
module holds only the route handlers. No route deletes.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_context import agent_bound_name, is_agent_caller
from tinyagentos.projects.member_ids import project_agent_ids
from tinyagentos.routes.agent_list_support import (
    AddItemIn,
    BulkAddIn,
    ChangeItemIn,
    ReorderIn,
    authorize,
    emit_change,
    get_store,
    owner_of,
    session_user,
)
from tinyagentos.todo.agent_list_questions import reopen_if_not_waiting
from tinyagentos.todo.agent_list_store import ConflictError

router = APIRouter()


def _added_by(request: Request, canonical: str) -> str:
    """Who is making the change: the agent (its name, or its registry id for a registry token), else the person."""
    if is_agent_caller(request):
        return agent_bound_name(request) or canonical
    user = session_user(request)
    return user.user_id if user else ""


# --------------------------------------------------------------- agent routes

@router.get("/api/agents/{agent_id}/list")
async def read_list(
    agent_id: str,
    request: Request,
    project_id: str | None = None,
    state: str | None = None,
):
    store = get_store(request)
    auth = await authorize(request, agent_id)
    if isinstance(auth, JSONResponse):
        return auth
    canonical, _record = auth
    items = await store.list_items(
        agent_id=canonical, project_id=project_id, state=state
    )
    return {"items": items}


@router.post("/api/agents/{agent_id}/list/items")
async def add_item(agent_id: str, body: AddItemIn, request: Request):
    store = get_store(request)
    auth = await authorize(request, agent_id)
    if isinstance(auth, JSONResponse):
        return auth
    canonical, record = auth

    # P7: an item may only land in a project the agent is a member of. The same
    # membership check the project's lists use; a project it is not in is 404,
    # existence-hiding, so it cannot confirm the project exists.
    err = await _check_project_membership(request, canonical, body.project_id)
    if err is not None:
        return err

    added_by = _added_by(request, canonical)
    try:
        item = await store.add_item(
            agent_id=canonical,
            text=body.text,
            asked=body.asked,
            added_by=added_by,
            project_id=body.project_id,
            card_id=body.card_id,
            question_id=body.question_id,
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    owner = owner_of(record)
    await emit_change(request, owner_id=owner, canonical=canonical,
                      item=item, what="added")
    return item


@router.post("/api/agents/{agent_id}/list/items/bulk")
async def add_items_bulk(agent_id: str, body: BulkAddIn, request: Request):
    """Several items in one request, all or none (one transaction)."""
    store = get_store(request)
    auth = await authorize(request, agent_id)
    if isinstance(auth, JSONResponse):
        return auth
    canonical, record = auth

    added_by = _added_by(request, canonical)
    entries = []
    for entry in body.items:
        err = await _check_project_membership(request, canonical, entry.project_id)
        if err is not None:
            return err
        entries.append((
            entry.text, entry.asked, added_by, entry.project_id,
            entry.card_id, entry.question_id,
        ))
    try:
        # One transaction, everything validated up front: all or none.
        created = await store.add_items(entries, agent_id=canonical)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    owner = owner_of(record)
    for item in created:
        await emit_change(request, owner_id=owner, canonical=canonical,
                          item=item, what="added")
    return {"items": created}


@router.patch("/api/agents/{agent_id}/list/items/{item_id}")
async def change_item(agent_id: str, item_id: str, body: ChangeItemIn,
                      request: Request):
    store = get_store(request)
    auth = await authorize(request, agent_id)
    if isinstance(auth, JSONResponse):
        return auth
    canonical, record = auth

    item = await store.get_item(item_id)
    if item is None or item["agent_id"] != canonical:
        return JSONResponse({"error": "not found"}, status_code=404)

    # ``asked`` is fixed for good, for persons too: a caller that sends it is
    # refused (403), not silently dropped. The model drops undeclared keys, so
    # the raw body is inspected.
    try:
        raw = await request.json()
    except Exception:  # noqa: BLE001
        raw = {}
    if isinstance(raw, dict) and "asked" in raw:
        return JSONResponse({"error": "forbidden"}, status_code=403)

    # P7: moving an item into (or within) a project requires membership.
    err = await _check_project_membership(request, canonical, body.project_id)
    if err is not None:
        return err

    added_by = _added_by(request, canonical)
    try:
        updated = await store.change_item(
            item_id,
            by=added_by,
            base_version=body.base_version,
            state=body.state,
            proof=body.proof,
            reason=body.reason,
            text=body.text,
            position=body.position,
            project_id=body.project_id,
            card_id=body.card_id,
            question_id=body.question_id,
        )
    except ConflictError as exc:
        return JSONResponse(
            {"error": "version conflict", "item": exc.item}, status_code=409
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    except KeyError:
        return JSONResponse({"error": "not found"}, status_code=404)

    owner = owner_of(record)
    # tsk-viqom5: a PATCH that changes nothing is a no-op in the store (no SET
    # clauses, no version bump, no history row) and must not wake the person's
    # event stream or every open page. The store returns the item unchanged, so
    # an unchanged version means nothing moved.
    if updated["version"] != item["version"]:
        await emit_change(request, owner_id=owner, canonical=canonical,
                          item=updated, what="changed")
    return await reopen_if_not_waiting(request, updated)


@router.put("/api/agents/{agent_id}/list/items/reorder")
async def reorder_items(agent_id: str, body: ReorderIn, request: Request):
    """Move several items in ONE transaction (point 6).

    Each entry carries the version it is based on; an old one gets 409 with the
    present item, and one event is emitted per moved item.
    """
    store = get_store(request)
    auth = await authorize(request, agent_id)
    if isinstance(auth, JSONResponse):
        return auth
    canonical, record = auth
    added_by = _added_by(request, canonical)

    entries = [
        (e.id, e.position, added_by, e.base_version) for e in body.items
    ]
    try:
        moved = await store.reorder_items(entries, agent_id=canonical)
    except ConflictError as exc:
        return JSONResponse(
            {"error": "version conflict", "item": exc.item}, status_code=409
        )
    except KeyError:
        return JSONResponse({"error": "not found"}, status_code=404)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)

    owner = owner_of(record)
    for item in moved:
        await emit_change(request, owner_id=owner, canonical=canonical,
                          item=item, what="reordered")
    return {"items": moved}


# ------------------------------------------------------------- project route

@router.get("/api/projects/{project_id}/agent-lists")
async def project_agent_lists(project_id: str, request: Request):
    """Only that project's items of agents that belong to the project.

    A person sees the project's items only after the same membership check the
    project's lists have today; everybody else gets 404. Owning the project is
    not owning its agents: a person sees the items of their own agents, an
    admin those of all. The view gives no hint of the others: no count, title
    or order.
    """
    store = get_store(request)
    pstore = getattr(request.app.state, "project_store", None)
    if pstore is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    # None for an agent's token too: it stands for its owner elsewhere, but an
    # agent reads only its own list, not the project's.
    user = session_user(request)
    project = await pstore.get_project(project_id)
    if project is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    if user is None or (not user.is_admin and user.user_id != project["user_id"]):
        return JSONResponse({"error": "not found"}, status_code=404)

    # The view gives only this project's items; no hint of the others.
    # Only agents that are in the project now; an agent that left keeps its items on its own list.
    visible = await project_agent_ids(request.app.state, pstore, project_id)
    if not user.is_admin:
        own = await request.app.state.agent_registry.list_for_user(user.user_id)
        visible &= {record["canonical_id"] for record in own}
    items = await store.list_items(project_id=project_id)
    return {"items": [i for i in items if i["agent_id"] in visible]}


# ------------------------------------------------------------------ membership

async def _check_project_membership(request: Request, canonical: str,
                                    project_id: str | None):
    """Return a JSONResponse when the agent may NOT write into *project_id*.

    An item may only land in a project the agent is a member of, under
    whichever spelling the member row holds (``projects/member_ids.py``). A
    project the agent is not in is refused 404, so it cannot confirm the
    project exists. ``None`` when the item stays out of a project or the agent
    is a member.
    """
    if not project_id:
        return None
    pstore = getattr(request.app.state, "project_store", None)
    if pstore is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    if canonical not in await project_agent_ids(request.app.state, pstore, project_id):
        return JSONResponse({"error": "not found"}, status_code=404)
    return None
