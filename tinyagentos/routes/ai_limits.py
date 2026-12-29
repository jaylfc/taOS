"""GET /api/ai-limits and its switch: how much of each AI plan is left.

A person's own plans only, an admin's too. Agent identities are refused, as on
/api/agents/working. The switch is off until the person turns it on.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.auth_context import CurrentUser, current_user
from tinyagentos.routes.coding_collectors import signed_in_person

router = APIRouter()


class SwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    on: bool


@router.get("/api/ai-limits")
async def ai_limits(request: Request, user: CurrentUser = Depends(current_user)):
    if getattr(request.state, "agent_name", None):
        raise HTTPException(status_code=403, detail="forbidden")
    found = await request.app.state.coding_live_store.ai_limits(user.user_id)
    return JSONResponse(found, headers={"Cache-Control": "no-store"})


@router.put("/api/ai-limits/switch")
async def set_switch(body: SwitchIn, request: Request, user_id: str = Depends(signed_in_person)):
    await request.app.state.coding_live_store.set_limits_on(user_id, body.on)
    return {"on": body.on}
