"""Which of a person's agents their devices may show at work with each other.

Off for every agent until its owner says so, because an agent can also work for
somebody else. The signed-in owner only: no agent, no device, no host token and
no admin bypass.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.activity.view import forget
from tinyagentos.agent_registry_store import CONTROLLER_ORIGIN
from tinyagentos.routes.activity_reviews import router as reviews_router
from tinyagentos.routes.agent_registry import _audit_governance
from tinyagentos.routes.device_rights import _signed_in_person

router = APIRouter()
router.include_router(reviews_router)


def _store(request: Request):
    store = getattr(request.app.state, "agent_registry", None)
    if store is None or store._db is None:
        raise HTTPException(status_code=503, detail="agent registry not ready")
    return store


async def _own(store, user_id: str) -> list[dict]:
    return [
        row for row in await store.list_for_user(user_id, status="active")
        if not row.get("revoked_at") and row.get("origin") != CONTROLLER_ORIGIN
        and str(row.get("framework") or "").lower() != "script"
    ]


def _view(row: dict) -> dict:
    return {
        "canonical_id": row["canonical_id"],
        "name": row.get("display_name") or str(row.get("handle") or "").lstrip("@") or row["canonical_id"],
        "shown": row.get("activity_shown") == 1,
    }


@router.get("/api/activity/agents")
async def list_agents(request: Request, user_id: str = Depends(_signed_in_person)):
    rows = [_view(r) for r in await _own(_store(request), user_id)]
    return {"agents": sorted(rows, key=lambda r: (r["name"].lower(), r["canonical_id"]))}


class ShownIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    shown: bool


@router.put("/api/activity/agents/{canonical_id}")
async def set_shown(
    canonical_id: str, body: ShownIn, request: Request, user_id: str = Depends(_signed_in_person)
):
    store = _store(request)
    row = next((r for r in await _own(store, user_id) if r["canonical_id"] == canonical_id), None)
    if row is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    async with store._write_lock:
        cur = await store._db.execute(
            "UPDATE agent_registry SET activity_shown = ? WHERE canonical_id = ? AND user_id = ? AND status = 'active'",
            (int(body.shown), canonical_id, user_id))
        await store._db.commit()
    if not cur.rowcount:  # it changed since it was read
        return JSONResponse({"error": "not found"}, status_code=404)
    forget(request.app.state, user_id)
    await _audit_governance(
        request, action="activity-shown", canonical_id=canonical_id, actor_user_id=user_id,
        before_status="active", after_status="active",
        before_shown=row.get("activity_shown") == 1, after_shown=body.shown)
    return {**_view(row), "shown": body.shown}
