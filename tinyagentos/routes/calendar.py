"""Calendar Engine API routes.

Unified SQLite-backed calendar backend for native Qt and web views.
Multi-user account-scoped with live SSE events on /api/events/stream.
"""
from __future__ import annotations

import re
import math
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from tinyagentos.auth_context import CurrentUser, agent_bound_name, current_user, is_agent_token
from tinyagentos.calendar_store import CalendarGone, CalendarNotEmpty, CalendarStore


def _people_only(request: Request) -> None:
    """403 for an agent: there is no calendar permission for agents yet."""
    via = str(getattr(request.state, "via", None) or "")
    if is_agent_token(request) or agent_bound_name(request) or via.startswith("registry_jwt"):
        raise HTTPException(status_code=403, detail="agents have no access to the calendar")


router = APIRouter(dependencies=[Depends(_people_only)])

_HEX_COLOR = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")


# --------------------------------------------------------------------- models


class CalendarCreate(BaseModel):
    name: str = Field(..., min_length=1)
    color: str = "#3b82f6"
    description: str = ""
    is_default: bool = False

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be empty or whitespace-only")
        return v

    @field_validator("color")
    @classmethod
    def _validate_color(cls, v: str) -> str:
        v = v.strip()
        if not _HEX_COLOR.fullmatch(v):
            raise ValueError("color must be a hex color like #3b82f6 or #fff")
        return v


class CalendarPatch(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None
    description: Optional[str] = None
    is_default: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            v = v.strip()
            if not v:
                raise ValueError("name must not be empty or whitespace-only")
        return v

    @field_validator("color")
    @classmethod
    def _validate_color(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            v = v.strip()
            if not _HEX_COLOR.fullmatch(v):
                raise ValueError("color must be a hex color like #3b82f6 or #fff")
        return v


class EventCreate(BaseModel):
    title: str = Field(..., min_length=1)
    start: str
    end: str
    all_day: bool = False
    calendar_id: str
    location: str = ""
    notes: str = ""
    attendees: list[dict] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("title must not be empty or whitespace-only")
        return v


class EventPatch(BaseModel):
    title: Optional[str] = None
    start: Optional[str] = None
    end: Optional[str] = None
    all_day: Optional[bool] = None
    location: Optional[str] = None
    notes: Optional[str] = None
    attendees: Optional[list[dict]] = None


class EventMove(BaseModel):
    start: Optional[str] = None
    end: Optional[str] = None
    shift_days: Optional[int] = Field(None, ge=-36500, le=36500)


# -------------------------------------------------------------------- helpers


def _get_store(request: Request) -> CalendarStore:
    store = getattr(request.app.state, "calendar_store", None)
    if store is None:
        raise HTTPException(status_code=500, detail="calendar_store not available")
    return store


def _parse_iso_ts(val: str) -> float:
    """Parse ISO datetime string to UTC timestamp. Requires timezone info."""
    try:
        dt = datetime.fromisoformat(val)
    except ValueError:
        raise ValueError(f"invalid ISO datetime: {val!r}")
    if dt.tzinfo is None:
        raise ValueError(f"datetime requires timezone offset: {val!r}")
    return dt.timestamp()


# The calendar only renders dates between 1900 and 2200, so any event
# timestamp must be finite and fall within that range.
_MIN_TS = datetime(1900, 1, 1, tzinfo=timezone.utc).timestamp()
_MAX_TS = datetime(2200, 12, 31, 23, 59, 59, tzinfo=timezone.utc).timestamp()


def _validate_time_window(
    start_ts: float | None, end_ts: float | None
) -> JSONResponse | None:
    """Return a 400 response when start/end are not finite, out of range, or
    end is before start. None when the window is valid."""
    for label, value in (("start", start_ts), ("end", end_ts)):
        if value is None:
            continue
        if not math.isfinite(value):
            return JSONResponse({"error": f"{label} must be a finite number"}, status_code=400)
        if value < _MIN_TS or value > _MAX_TS:
            return JSONResponse({"error": f"{label} must be between the years 1900 and 2200"}, status_code=400)
    if start_ts is not None and end_ts is not None and start_ts > end_ts:
        return JSONResponse({"error": "start must be before or equal to end"}, status_code=400)
    return None


# ---------------------------------------------------------------- calendars


@router.get("/api/calendar/calendars")
async def list_calendars(
    request: Request, user: CurrentUser = Depends(current_user)
):
    store = _get_store(request)
    return await store.list_calendars(user.user_id)


@router.post("/api/calendar/calendars")
async def create_calendar(
    body: CalendarCreate,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    return await store.create_calendar(
        user_id=user.user_id,
        name=body.name,
        color=body.color,
        description=body.description,
        is_default=body.is_default,
    )


@router.get("/api/calendar/calendars/{calendar_id}")
async def get_calendar(
    calendar_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    cal = await store.get_calendar(calendar_id, user.user_id)
    if cal is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return cal


@router.patch("/api/calendar/calendars/{calendar_id}")
async def patch_calendar(
    calendar_id: str,
    body: CalendarPatch,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    cal = await store.get_calendar(calendar_id, user.user_id)
    if cal is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    cal = await store.update_calendar(
        calendar_id,
        user.user_id,
        name=body.name,
        color=body.color,
        description=body.description,
        is_default=body.is_default,
    )
    if cal is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return cal


@router.delete("/api/calendar/calendars/{calendar_id}")
async def delete_calendar(
    calendar_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    try:
        deleted = await store.delete_calendar(calendar_id, user.user_id)
    except CalendarNotEmpty as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    if not deleted:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"status": "deleted"}


# ---------------------------------------------------------------- events


@router.get("/api/calendar/events")
async def list_events(
    request: Request,
    start: str = Query(..., description="ISO datetime with timezone, inclusive start"),
    end: str = Query(..., description="ISO datetime with timezone, inclusive end"),
    calendar_id: Optional[str] = Query(None, description="Filter by calendar"),
    include_deleted: bool = False,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    try:
        start_ts = _parse_iso_ts(start)
        end_ts = _parse_iso_ts(end)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if start_ts > end_ts:
        return JSONResponse(
            {"error": "start must be before or equal to end"}, status_code=400
        )
    return await store.list_events(
        user.user_id,
        start=start_ts,
        end=end_ts,
        calendar_id=calendar_id,
        include_deleted=include_deleted,
    )


@router.post("/api/calendar/events")
async def create_event(
    body: EventCreate,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    try:
        start_ts = _parse_iso_ts(body.start)
        end_ts = _parse_iso_ts(body.end)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    err = _validate_time_window(start_ts, end_ts)
    if err is not None:
        return err
    # Validate attendees structure
    for a in body.attendees:
        if not isinstance(a, dict) or "name" not in a or "email" not in a:
            return JSONResponse(
                {"error": "each attendee must have name and email"}, status_code=400
            )
        if "status" not in a:
            a["status"] = "pending"
    try:
        return await store.create_event(
            user_id=user.user_id,
            calendar_id=body.calendar_id,
            title=body.title,
            start=start_ts,
            end=end_ts,
            all_day=body.all_day,
            location=body.location,
            notes=body.notes,
            attendees=body.attendees,
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=404)


@router.get("/api/calendar/events/{event_id}")
async def get_event(
    event_id: str,
    request: Request,
    include_deleted: bool = False,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    evt = await store.get_event(event_id, user.user_id, include_deleted=include_deleted)
    if evt is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return evt


@router.patch("/api/calendar/events/{event_id}")
async def patch_event(
    event_id: str,
    body: EventPatch,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    kwargs = {}
    if body.title is not None:
        if not body.title.strip():
            return JSONResponse(
                {"error": "title must not be empty or whitespace-only"}, status_code=400
            )
        kwargs["title"] = body.title.strip()
    if body.start is not None:
        try:
            kwargs["start"] = _parse_iso_ts(body.start)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
    if body.end is not None:
        try:
            kwargs["end"] = _parse_iso_ts(body.end)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
    if body.all_day is not None:
        kwargs["all_day"] = body.all_day
    if body.location is not None:
        kwargs["location"] = body.location
    if body.notes is not None:
        kwargs["notes"] = body.notes
    if body.attendees is not None:
        for a in body.attendees:
            if not isinstance(a, dict) or "name" not in a or "email" not in a:
                return JSONResponse(
                    {"error": "each attendee must have name and email"}, status_code=400
                )
            if "status" not in a:
                a["status"] = "pending"
        kwargs["attendees"] = body.attendees

    err = _validate_time_window(kwargs.get("start"), kwargs.get("end"))
    if err is not None:
        return err

    try:
        evt = await store.update_event(event_id, user.user_id, **kwargs)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if evt is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return evt


@router.post("/api/calendar/events/{event_id}/move")
async def move_event(
    event_id: str,
    body: EventMove,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    if body.shift_days is not None:
        try:
            evt = await store.shift_event(event_id, user.user_id, shift_days=body.shift_days)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
    else:
        if body.start is None or body.end is None:
            return JSONResponse(
                {"error": "must provide start+end OR shift_days"}, status_code=400
            )
        try:
            start_ts = _parse_iso_ts(body.start)
            end_ts = _parse_iso_ts(body.end)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        if start_ts > end_ts:
            return JSONResponse(
                {"error": "start must be before or equal to end"}, status_code=400
            )
        evt = await store.move_event(event_id, user.user_id, start=start_ts, end=end_ts)
    if evt is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return evt


@router.delete("/api/calendar/events/{event_id}")
async def delete_event(
    event_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    evt = await store.delete_event(event_id, user.user_id)
    if evt is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"status": "deleted", "event": evt}


@router.post("/api/calendar/events/{event_id}/restore")
async def restore_event(
    event_id: str,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    try:
        evt = await store.restore_event(event_id, user.user_id)
    except CalendarGone as e:
        return JSONResponse({"error": str(e)}, status_code=409)
    if evt is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"status": "restored", "event": evt}
