"""One switch per model: may its orb be shown on the screensavers of the
owner's devices. Off for every model until its owner says so, because a model
can also be used by somebody else's agents. The signed-in owner only: no agent,
no device, no host token and no admin bypass.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.activity.models import short_names
from tinyagentos.activity.view import forget
from tinyagentos.routes.activity_agents import _own, _view
from tinyagentos.routes.agent_registry import _audit_governance
from tinyagentos.routes.device_rights import _signed_in_person

router = APIRouter()


def _store(request: Request):
    store = getattr(request.app.state, "agent_registry", None)
    if store is None or store._db is None:
        raise HTTPException(status_code=503, detail="agent registry not ready")
    return store


class ShownIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    shown: bool


async def _listed(store, user_id: str) -> list[dict]:
    """Every model the owner's active agents used recently or switched."""
    active = await _own(store, user_id)
    name_by_cid = {r["canonical_id"]: _view(r)["name"] for r in active}
    by_model: dict[str, set[str]] = {}
    for model, cid in await store.models_used_recently(user_id):
        if cid in name_by_cid:
            by_model.setdefault(model, set()).add(cid)
    shown_by_model = {r["model"]: r["shown"] for r in await store.list_model_shown(user_id)}
    for model in shown_by_model:
        by_model.setdefault(model, set())
    out = []
    for model, cids in by_model.items():
        out.append(
            {
                "model": model,
                "name": short_names([model]).get(model, model),
                "shown": shown_by_model.get(model, True),
                "agents": sorted(name_by_cid[c] for c in cids),
            }
        )
    out.sort(key=lambda m: (m["name"].lower(), m["model"]))
    return out


@router.get("/api/activity/models")
async def list_models(request: Request, user_id: str = Depends(_signed_in_person)):
    return {"models": await _listed(_store(request), user_id)}


@router.put("/api/activity/models/{model:path}")
async def set_model_shown(
    model: str, body: ShownIn, request: Request, user_id: str = Depends(_signed_in_person)
):
    store = _store(request)
    listed = {m["model"] for m in await _listed(store, user_id)}
    if model not in listed:
        return JSONResponse({"error": "not found"}, status_code=404)
    shown_by_model = {r["model"]: r["shown"] for r in await store.list_model_shown(user_id)}
    before = shown_by_model.get(model, True)
    await store.set_model_shown(user_id, model, body.shown)
    forget(request.app.state, user_id)
    await _audit_governance(
        request, action="activity-model-shown", canonical_id=model, actor_user_id=user_id,
        before_status="active", after_status="active",
        before_shown=before, after_shown=body.shown)
    return {"model": model, "name": short_names([model]).get(model, model), "shown": body.shown}
