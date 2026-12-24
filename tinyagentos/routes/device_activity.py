"""``GET /api/device/v1/activity``: what goes on between this owner's agents and
the services of taOS, as names and times. Never a text, a title or a thread.

Asked again and again while a device shows it, so the right is checked with
every answer. Every device gets the same pulses with the time each happened, so
they can show them at the same moment.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from tinyagentos.activity.view import answer, people
from tinyagentos.device_auth import device_scope
from tinyagentos.device_scopes import AGENTS_READ, effective_scopes

router = APIRouter()


@router.get("/api/device/v1/activity")
async def device_activity(
    request: Request,
    boot: str | None = Query(None, max_length=32),
    after: int | None = Query(None, ge=0),
    device: dict = Depends(device_scope(AGENTS_READ)),
):
    state = request.app.state
    who = await people(request, device["user_id"])
    if who.names:
        await state.activity_bus.read(sorted(who.everybody))
    return answer(state.activity_feed, who, device["user_id"], effective_scopes(device), boot, after)
