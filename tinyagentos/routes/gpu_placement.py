"""GPU placement API: which cards an app, engine or model may use, a model's RAM cap and a VRAM budget.

Reads are open to any signed-in user; changes need an admin (or the host local token).
A change wakes jobs waiting in the GPU queue so they re-read placement.
A PUT replaces the row, except that leaving ``vram_budget_mib`` out keeps the stored budget
(``null`` lifts it), so a client that predates the budget never clears one. A field the API
does not know is refused (422), never dropped.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StrictInt

from tinyagentos.auth_context import require_admin
from tinyagentos.gpu_broker.placement_service import get_placement_store, notify_broker
from tinyagentos.gpu_placement import KINDS, PlacementError

router = APIRouter()


class PlacementBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gpus: str | list[str | int] = "any"
    ram_limit_mib: StrictInt | None = None  # strict: true is not 1 MiB
    vram_budget_mib: StrictInt | None = None


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {list(KINDS)}")
    return kind


@router.get("/api/gpu/placement")
async def list_placements(request: Request, kind: str | None = None):
    store = await get_placement_store(request.app)
    return {"placements": [p.to_dict() for p in await store.list(_kind(kind) if kind else None)]}


@router.get("/api/gpu/placement/{kind}/{subject_id:path}")
async def get_placement(request: Request, kind: str, subject_id: str):
    store = await get_placement_store(request.app)
    return (await store.get(_kind(kind), subject_id)).to_dict()


@router.put("/api/gpu/placement/{kind}/{subject_id:path}", dependencies=[Depends(require_admin)])
async def put_placement(request: Request, kind: str, subject_id: str, body: PlacementBody):
    store = await get_placement_store(request.app)
    budget = body.vram_budget_mib
    if "vram_budget_mib" not in body.model_fields_set:  # a client that predates the budget never clears it
        budget = (await store.get(_kind(kind), subject_id)).vram_budget_mib
    try:
        placement = await store.set(_kind(kind), subject_id, body.gpus, body.ram_limit_mib, budget)
    except PlacementError as exc:
        raise HTTPException(400, str(exc)) from exc
    notify_broker(request.app)
    return placement.to_dict()


@router.delete("/api/gpu/placement/{kind}/{subject_id:path}", dependencies=[Depends(require_admin)])
async def delete_placement(request: Request, kind: str, subject_id: str):
    store = await get_placement_store(request.app)
    if not await store.delete(_kind(kind), subject_id):
        raise HTTPException(404, "no stored placement (it already reads as any card, no cap)")
    notify_broker(request.app)
    return {"kind": kind, "id": subject_id, "cleared": True}
