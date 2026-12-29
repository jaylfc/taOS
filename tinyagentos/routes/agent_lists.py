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

from tinyagentos.auth_context import agent_bound_name
from tinyagentos.routes.agent_list_support import (
    AddItemIn,
    BulkAddIn,
    ChangeItemIn,
    ReorderIn,
    authorize,
    emit_change,
    get_store,
    is_agent_caller,
    owner_of,
    session_user,
)
from tinyagentos.todo.agent_list_store import ConflictError

router = APIRouter()


# --------------------------------------------------------------- agent routes

@router.get("/api/agents/{agent_id}/list")
async def read_list(
    agent_id: str,
    request: Request,
    project_id: str | None = None,
    state: str | None = None,
):
    store = get_store(request)
    canonical = await authorize(request, agent_id)
    if isinstance(canonical, JSONResponse):
        return canonical
    items = await store.list_items(
        agent_id=canonical, project_id=project_id, state=state
    )
    return {"items": items}


@router.post("/api/agents/{agent_id}/list/items")
async def add_item(agent_id: str, body: AddItemIn, request: Request):
    store = get_store(request)
    canonical = await authorize(request, agent_id)
    if isinstance(canonical, JSONResponse):
        return canonical
    user = session_user(request)
    added_by = agent_bound_name(request) or (user.user_id if user else "")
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
    owner = owner_of(request, canonical) or added_by
    await emit_change(request, owner_id=owner, canonical=canonical,
                      item=item, what="added")
    return item


@router.post("/api/agents/{agent_id}/list/items/bulk")
async def add_items_bulk(agent_id: str, body: BulkAddIn, request: Request):
    """Several items in one request, all or none."""
    store = get_store(request)
    canonical = await authorize(request, agent_id)
    if isinstance(canonical, JSONResponse):
        return canonical
    user = session_user(request)
    added_by = agent_bound_name(request) or (user.user_id if user else "")
    # Validate every item before any write: all or none.
    for entry in body.items:
        if not (entry.text or "").strip():
            return JSONResponse(
                {"error": "every item needs text"}, status_code=422
            )
    created = []
    try:
        for entry in body.items:
            created.append(await store.add_item(
                agent_id=canonical,
                text=entry.text,
                asked=entry.asked,
                added_by=added_by,
                project_id=entry.project_id,
                card_id=entry.card_id,
                question_id=entry.question_id,
            ))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    owner = owner_of(request, canonical) or added_by
    for item in created:
        await emit_change(request, owner_id=owner, canonical=canonical,
                          item=item, what="added")
    return {"items": created}


@router.patch("/api/agents/{agent_id}/list/items/{item_id}")
async def change_item(agent_id: str, item_id: str, body: ChangeItemIn,
                      request: Request):
    store = get_store(request)
    canonical = await authorize(request, agent_id)
    if isinstance(canonical, JSONResponse):
        return canonical

    item = await store.get_item(item_id)
    if item is None or item["agent_id"] != canonical:
        return JSONResponse({"error": "not found"}, status_code=404)

    # The person's words cannot be changed by the agent. ``asked`` is not a
    # field on the model, so Pydantic drops it; the raw body is inspected so an
    # agent that tries to rewrite it is refused (403), not silently ignored.
    if is_agent_caller(request):
        try:
            raw = await request.json()
        except Exception:  # noqa: BLE001
            raw = {}
        if isinstance(raw, dict) and "asked" in raw:
            return JSONResponse({"error": "forbidden"}, status_code=403)

    user = session_user(request)
    by = agent_bound_name(request) or (user.user_id if user else "")
    try:
        updated = await store.change_item(
            item_id,
            by=by,
            base_version=body.base_version,
            state=body.state,
            proof=body.proof,
            reason=body.reason,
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

    owner = owner_of(request, canonical) or by
    await emit_change(request, owner_id=owner, canonical=canonical,
                      item=updated, what="changed")
    return updated


@router.put("/api/agents/{agent_id}/list/items/reorder")
async def reorder_items(agent_id: str, body: ReorderIn, request: Request):
    store = get_store(request)
    canonical = await authorize(request, agent_id)
    if isinstance(canonical, JSONResponse):
        return canonical
    try:
        for entry in body.items:
            item = await store.get_item(entry.id)
            if item is None or item["agent_id"] != canonical:
                return JSONResponse({"error": "not found"}, status_code=404)
            await store.change_item(entry.id, position=entry.position,
                                    by=agent_bound_name(request) or "")
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    return {"ok": True}


# ------------------------------------------------------------- project route

@router.get("/api/projects/{project_id}/agent-lists")
async def project_agent_lists(project_id: str, request: Request):
    """Only that project's items of agents that belong to the project.

    A person sees the project's items only after the same membership check the
    project's lists have today; everybody else gets 404. The view gives no hint
    of the others: no count, title or order.
    """
    store = get_store(request)
    pstore = getattr(request.app.state, "project_store", None)
    if pstore is None:
        return JSONResponse({"error": "not found"}, status_code=404)

    user = session_user(request)
    project = await pstore.get_project(project_id)
    if project is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    if user is None or (not user.is_admin and user.user_id != project["user_id"]):
        return JSONResponse({"error": "not found"}, status_code=404)

    items = await store.list_items(project_id=project_id)
    return {"items": items}