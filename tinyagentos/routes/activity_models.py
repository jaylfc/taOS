"""One switch per model: may its orb be shown on the screensavers of the
owner's devices. A model is shown until its owner switches it off: a model
without a row counts as shown, so nobody sees a difference who never touches
the switch. The signed-in owner only: no agent, no device, no host token and
no admin bypass.
"""
from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.activity.model_switches import set_off, switches, uses
from tinyagentos.activity.models import short_names
from tinyagentos.activity.view import forget, kept_models
from tinyagentos.device_scopes import ALL_SCOPES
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


async def _listed(store, user_id: str, within: float = 30 * 86400) -> list[dict]:
    """Every model the owner's active agents used recently, that the screensaver
    picture still keeps, or that has a switch."""
    active = await _own(store, user_id)
    name_by_cid = {r["canonical_id"]: _view(r)["name"] for r in active}
    by_model: dict[str, set[str]] = {}
    for model, cid, _route, _last in await uses(store, user_id, within=within):
        # Every use is the owner's; a session with no linked agent has no
        # canonical id and is still listed, with no agent under it.
        by_model.setdefault(model, set())
        if cid in name_by_cid:
            by_model[model].add(cid)
    # A model the picture still keeps is listed even when its last use is older
    # than the window, else the owner could not hide it (GET leaves it out, PUT
    # gives 404). ONE shared rule (kept_models) decides this, the same one the
    # screensaver view uses, so the two never drift. The signed-in owner passes
    # all rights (16788c), so a model kept by a session is listed here even when
    # no device of the owner may see it.
    all_uses = await uses(store, user_id)
    kept = kept_models(all_uses, set(name_by_cid), set(), ALL_SCOPES)
    # The same rule per agent says which agents keep it, so that a kept model is
    # never listed with no agent under it.
    for model in kept:
        by_model.setdefault(model, set())
    for cid in name_by_cid:
        own = [use for use in all_uses if use[1] == cid]
        for model in kept_models(own, {cid}, set(), ALL_SCOPES):
            by_model[model].add(cid)
    chosen = await switches(store, user_id)
    for model in chosen:
        by_model.setdefault(model, set())
    models = list(by_model)
    names = short_names(models)
    # Two models that still share a name show their id instead of a repeat.
    dupes = {n for n, c in Counter(names.values()).items() if c > 1}
    for model in models:
        if names[model] in dupes:
            names[model] = model
    out = [
        {
            "model": model,
            "name": names[model],
            "shown": chosen.get(model, True),
            "agents": sorted(name_by_cid[c] for c in by_model[model]),
        }
        for model in models
    ]
    out.sort(key=lambda m: (m["name"].lower(), m["model"]))
    return out


@router.get("/api/activity/model-switches")
async def list_models(request: Request, user_id: str = Depends(_signed_in_person)):
    return {"models": await _listed(_store(request), user_id)}


@router.put("/api/activity/model-switches/{model:path}")
async def set_model_shown(
    model: str, body: ShownIn, request: Request, user_id: str = Depends(_signed_in_person)
):
    store = _store(request)
    listed = {m["model"]: m for m in await _listed(store, user_id)}
    if model not in listed:
        return JSONResponse({"error": "not found"}, status_code=404)
    before = listed[model]["shown"]
    await set_off(store, user_id, model, body.shown)
    forget(request.app.state, user_id)
    await _audit_governance(
        request, action="activity-model-shown", canonical_id=model, actor_user_id=user_id,
        before_status="active", after_status="active",
        before_shown=before, after_shown=body.shown)
    return {"model": model, "name": listed[model]["name"], "shown": body.shown}
