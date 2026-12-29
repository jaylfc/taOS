from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from tinyagentos.auth import get_current_user
from tinyagentos.auth_context import is_human_admin

router = APIRouter()


@router.get("/api/events")
async def list_system_events(
    request: Request,
    limit: int = 100,
    kind: str | None = None,
    user: dict = Depends(get_current_user),
):
    """Return the system event trace log (newest first).

    An admin (and the owner of a one-password install) reads the whole log.
    Everybody else reads the events addressed to them, target ``user:<id>``,
    of every kind: the same channel their event stream listens on.
    """
    store = request.app.state.system_events
    target = None if is_human_admin(request) else f"user:{user.get('id', '')}"
    events = await store.list(limit=limit, kind=kind, target=target)
    return {"events": events, "count": len(events)}
