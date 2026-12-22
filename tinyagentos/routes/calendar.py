"""Calendar Engine API routes (MC3).

Calendar app: calendars, events, attendees, and SSE event updates.
Per-user scoping: every calendar and event row is keyed by the authenticated user_id.

SSE: calendar.event_updated fires on any event create/update/delete/move.
Clients should refetch the affected view when this fires.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from tinyagentos.auth_context import CurrentUser, current_user

router = APIRouter()


# ---- Models -----------------------------------------------------------------


class CalendarCreate(BaseModel):
    name: str
    color: str = "#6EA8FE"  # default accent
    description: str = ""


class CalendarUpdate(BaseModel):
    name: str | None = None
    color: str | None = None
    description: str | None = None


class EventCreate(BaseModel):
    calendar_id: str
    title: str
    start: str  # ISO 8601 UTC
    end: str    # ISO 8601 UTC
    all_day: bool = False
    description: str = ""
    location: str = ""
    attendees: list[str] = Field(default_factory=list)  # email addresses


class EventUpdate(BaseModel):
    calendar_id: str | None = None
    title: str | None = None
    start: str | None = None
    end: str | None = None
    all_day: bool | None = None
    description: str | None = None
    location: str | None = None
    attendees: list[str] | None = None


class MoveEvent(BaseModel):
    new_start: str  # ISO 8601 UTC
    new_end: str | None = None  # if not provided, keep duration


# ---- Helpers -----------------------------------------------------------------


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _public_calendar(cal: dict) -> dict:
    """Strip internal fields before returning."""
    return {k: v for k, v in cal.items() if k not in ("user_id",)}


def _public_event(ev: dict) -> dict:
    return {k: v for k, v in ev.items() if k not in ("user_id",)}


async def _get_cal_store(request: Request):
    return request.app.state.calendar_store


async def _verify_calendar(store, cal_id: str, user_id: str) -> dict | None:
    """Verify calendar exists and belongs to user."""
    cal = await store.get_calendar(cal_id, user_id)
    return cal


async def _verify_event(store, event_id: str, user_id: str) -> dict | None:
    """Verify event exists and belongs to user."""
    ev = await store.get_event(event_id, user_id)
    return ev


# ---- Calendars ----------------------------------------------------------------


@router.get("/api/calendar/calendars")
async def list_calendars(request: Request, user: CurrentUser = Depends(current_user)):
    store = await _get_cal_store(request)
    calendars = await store.list_calendars(user.user_id)
    return [_public_calendar(c) for c in calendars]


@router.post("/api/calendar/calendars")
async def create_calendar(
    request: Request,
    body: CalendarCreate,
    user: CurrentUser = Depends(current_user),
):
    store = await _get_cal_store(request)
    cal = await store.create_calendar(
        user_id=user.user_id,
        name=body.name,
        color=body.color,
        description=body.description,
    )
    # Fire SSE for new calendar
    await request.app.state.event_stream.publish(
        "calendar.event_updated",
        {"type": "calendar_created", "calendar": _public_calendar(cal)},
        user_id=user.user_id,
    )
    return _public_calendar(cal)


@router.patch("/api/calendar/calendars/{cal_id}")
async def update_calendar(
    request: Request,
    cal_id: str,
    body: CalendarUpdate,
    user: CurrentUser = Depends(current_user),
):
    store = await _get_cal_store(request)
    cal = await _verify_calendar(store, cal_id, user.user_id)
    if not cal:
        return {"error": "calendar not found"}, 404

    updates = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if not updates:
        return _public_calendar(cal)

    cal = await store.update_calendar(cal_id, user.user_id, updates)
    await request.app.state.event_stream.publish(
        "calendar.event_updated",
        {"type": "calendar_updated", "calendar": _public_calendar(cal)},
        user_id=user.user_id,
    )
    return _public_calendar(cal)


@router.delete("/api/calendar/calendars/{cal_id}")
async def delete_calendar(
    request: Request,
    cal_id: str,
    user: CurrentUser = Depends(current_user),
):
    store = await _get_cal_store(request)
    cal = await _verify_calendar(store, cal_id, user.user_id)
    if not cal:
        return {"error": "calendar not found"}, 404

    await store.delete_calendar(cal_id, user.user_id)
    await request.app.state.event_stream.publish(
        "calendar.event_updated",
        {"type": "calendar_deleted", "calendar_id": cal_id},
        user_id=user.user_id,
    )
    return {"status": "deleted"}


# ---- Events -------------------------------------------------------------------


@router.get("/api/calendar/events")
async def list_events(
    request: Request,
    start: str = Query(..., description="ISO 8601 UTC range start"),
    end: str = Query(..., description="ISO 8601 UTC range end"),
    calendar_id: str | None = Query(None, description="Optional calendar filter"),
    user: CurrentUser = Depends(current_user),
):
    store = await _get_cal_store(request)
    events = await store.list_events(
        user_id=user.user_id,
        start=start,
        end=end,
        calendar_id=calendar_id,
    )
    return [_public_event(e) for e in events]


@router.get("/api/calendar/events/{event_id}")
async def get_event(
    request: Request,
    event_id: str,
    user: CurrentUser = Depends(current_user),
):
    store = await _get_cal_store(request)
    ev = await _verify_event(store, event_id, user.user_id)
    if not ev:
        return {"error": "event not found"}, 404
    return _public_event(ev)


@router.post("/api/calendar/events")
async def create_event(
    request: Request,
    body: EventCreate,
    user: CurrentUser = Depends(current_user),
):
    store = await _get_cal_store(request)

    # Verify calendar belongs to user
    cal = await _verify_calendar(store, body.calendar_id, user.user_id)
    if not cal:
        return {"error": "calendar not found"}, 404

    ev = await store.create_event(
        user_id=user.user_id,
        calendar_id=body.calendar_id,
        title=body.title,
        start=body.start,
        end=body.end,
        all_day=body.all_day,
        description=body.description,
        location=body.location,
        attendees=body.attendees,
    )
    await request.app.state.event_stream.publish(
        "calendar.event_updated",
        {"type": "event_created", "event": _public_event(ev)},
        user_id=user.user_id,
    )
    return _public_event(ev)


@router.patch("/api/calendar/events/{event_id}")
async def update_event(
    request: Request,
    event_id: str,
    body: EventUpdate,
    user: CurrentUser = Depends(current_user),
):
    store = await _get_cal_store(request)
    ev = await _verify_event(store, event_id, user.user_id)
    if not ev:
        return {"error": "event not found"}, 404

    # If calendar_id is changing, verify the new one
    if body.calendar_id and body.calendar_id != ev["calendar_id"]:
        cal = await _verify_calendar(store, body.calendar_id, user.user_id)
        if not cal:
            return {"error": "calendar not found"}, 404

    updates = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if not updates:
        return _public_event(ev)

    ev = await store.update_event(event_id, user.user_id, updates)
    await request.app.state.event_stream.publish(
        "calendar.event_updated",
        {"type": "event_updated", "event": _public_event(ev)},
        user_id=user.user_id,
    )
    return _public_event(ev)


@router.post("/api/calendar/events/{event_id}/move")
async def move_event(
    request: Request,
    event_id: str,
    body: MoveEvent,
    user: CurrentUser = Depends(current_user),
):
    """Move (reschedule) an event. Used by 'Move to Next Week' and drag-to-reschedule."""
    store = await _get_cal_store(request)
    ev = await _verify_event(store, event_id, user.user_id)
    if not ev:
        return {"error": "event not found"}, 404

    new_start = body.new_start
    new_end = body.new_end
    if new_end is None:
        # Keep same duration
        try:
            old_start = datetime.fromisoformat(ev["start"].replace("Z", "+00:00"))
            old_end = datetime.fromisoformat(ev["end"].replace("Z", "+00:00"))
            duration = old_end - old_start
            new_start_dt = datetime.fromisoformat(new_start.replace("Z", "+00:00"))
            new_end = (new_start_dt + duration).isoformat().replace("+00:00", "Z")
        except Exception:
            return {"error": "invalid date format"}, 400

    ev = await store.update_event(
        event_id,
        user.user_id,
        {"start": new_start, "end": new_end},
    )
    await request.app.state.event_stream.publish(
        "calendar.event_updated",
        {"type": "event_moved", "event": _public_event(ev)},
        user_id=user.user_id,
    )
    return _public_event(ev)


@router.delete("/api/calendar/events/{event_id}")
async def delete_event(
    request: Request,
    event_id: str,
    user: CurrentUser = Depends(current_user),
):
    store = await _get_cal_store(request)
    ev = await _verify_event(store, event_id, user.user_id)
    if not ev:
        return {"error": "event not found"}, 404

    await store.delete_event(event_id, user.user_id)
    await request.app.state.event_stream.publish(
        "calendar.event_updated",
        {"type": "event_deleted", "event_id": event_id},
        user_id=user.user_id,
    )
    return {"status": "deleted"}


# ---- SSE endpoint for calendar events -----------------------------------------


@router.get("/api/calendar/events/stream")
async def calendar_event_stream(request: Request, user: CurrentUser = Depends(current_user)):
    """SSE stream for calendar event updates. Fires calendar.event_updated on any change."""
    return await request.app.state.event_stream.subscribe(
        request,
        kinds=["calendar.event_updated"],
        user_id=user.user_id,
    )
