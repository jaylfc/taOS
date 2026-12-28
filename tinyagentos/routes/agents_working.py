"""GET /api/agents/working: signed-in owner's agents and their live working moods (tsk-uzix4x).

Mounted before tinyagentos.routes.agents so the literal /api/agents/working path
is never caught by /api/agents/{name} while an agent named "working" still
reaches its own sub-routes.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_context import CurrentUser, current_user
from tinyagentos.saver_cards import owner_agent_moods

router = APIRouter()


@router.get("/api/agents/working")
async def list_working_agents(request: Request, user: CurrentUser = Depends(current_user)):
    """Return this signed-in person's agents and whether each is actually working."""
    if getattr(request.state, "agent_name", None):
        raise HTTPException(status_code=403, detail="forbidden")
    agents = await owner_agent_moods(request, user.user_id, is_admin=user.is_admin)
    working = sum(1 for a in agents if a["mood"] == "working")
    return JSONResponse(
        {"agents": agents, "working": working},
        headers={"Cache-Control": "no-store"},
    )
