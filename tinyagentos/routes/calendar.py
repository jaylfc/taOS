"""Calendar API under /api/calendar/.

Every route works on the signed-in person's own rows; anyone else's answers
404. Agents have no calendar permission yet and get 403. Live changes go to the
person's /api/events/stream.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth_context import CurrentUser, current_user, is_agent_caller
from tinyagentos.calendar_events_store import CalendarGone, CalendarNotFound
from tinyagentos.calendar_models import CalendarCreate, CalendarPatch, EventCreate, EventMove, EventPatch
from tinyagentos.calendar_store import CalendarNotEmpty, CalendarStore, VersionConflict
from tinyagentos.calendar_times import changed_time, make_time, parse_range


def _people_only(request: Request) -> None:
    """403 for an agent: there is no calendar permission for agents yet."""
    if is_agent_caller(request):
        raise HTTPException(status_code=403, detail="agents have no access to the calendar")


router = APIRouter(dependencies=[Depends(_people_only)])

_Version = Query(None, ge=1, description="Refuse with 409 if the stored version differs")


def _get_store(request: Request) -> CalendarStore:
    store = getattr(request.app.state, "calendar_store", None)
    if store is None:
        raise HTTPException(status_code=500, detail="calendar_store not available")
    return store


def _error(status: int, message: str, **extra) -> JSONResponse:
    return JSONResponse({"error": message, **extra}, status_code=status)


async def _answer(work, wrap: str | None = None):
    """Run a store call and turn what it raises, or None, into the HTTP answer."""
    try:
        result = await work
    except VersionConflict as e:
        return _error(409, "version conflict", current=e.current)
    except (CalendarNotEmpty, CalendarGone) as e:
        return _error(409, str(e))
    except CalendarNotFound as e:
        return _error(404, str(e))
    except ValueError as e:
        return _error(400, str(e))
    if result is None:
        return _error(404, "not found")
    return {"status": wrap, "event": result} if wrap else result


# ---------------------------------------------------------------- calendars


@router.get("/api/calendar/calendars")
async def list_calendars(
    request: Request, include_deleted: bool = False, user: CurrentUser = Depends(current_user)
):
    return await _get_store(request).list_calendars(user.user_id, include_deleted=include_deleted)


@router.post("/api/calendar/calendars")
async def create_calendar(
    body: CalendarCreate, request: Request, user: CurrentUser = Depends(current_user)
):
    return await _get_store(request).create_calendar(user_id=user.user_id, **body.model_dump())


@router.get("/api/calendar/calendars/{calendar_id}")
async def get_calendar(calendar_id: str, request: Request, user: CurrentUser = Depends(current_user)):
    return await _answer(_get_store(request).get_calendar(calendar_id, user.user_id))


@router.patch("/api/calendar/calendars/{calendar_id}")
async def patch_calendar(
    calendar_id: str,
    body: CalendarPatch,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    return await _answer(store.update_calendar(calendar_id, user.user_id, **body.model_dump()))


@router.delete("/api/calendar/calendars/{calendar_id}")
async def delete_calendar(
    calendar_id: str,
    request: Request,
    version: Optional[int] = _Version,
    user: CurrentUser = Depends(current_user),
):
    result = await _answer(
        _get_store(request).delete_calendar(calendar_id, user.user_id, version=version)
    )
    return result if isinstance(result, JSONResponse) else {"status": "deleted", "calendar": result}


@router.post("/api/calendar/calendars/{calendar_id}/restore")
async def restore_calendar(
    calendar_id: str,
    request: Request,
    version: Optional[int] = _Version,
    user: CurrentUser = Depends(current_user),
):
    result = await _answer(
        _get_store(request).restore_calendar(calendar_id, user.user_id, version=version)
    )
    return result if isinstance(result, JSONResponse) else {"status": "restored", "calendar": result}


# ---------------------------------------------------------------- events


@router.get("/api/calendar/events")
async def list_events(
    request: Request,
    start: str = Query(..., description="ISO datetime with offset, inclusive"),
    end: str = Query(..., description="ISO datetime with offset, exclusive"),
    calendar_id: Optional[str] = Query(None, description="Filter by calendar"),
    include_deleted: bool = False,
    user: CurrentUser = Depends(current_user),
):
    try:
        span = parse_range(start, end)
    except ValueError as e:
        return _error(400, str(e))
    return await _get_store(request).list_events(
        user.user_id, span=span, calendar_id=calendar_id, include_deleted=include_deleted
    )


@router.post("/api/calendar/events")
async def create_event(body: EventCreate, request: Request, user: CurrentUser = Depends(current_user)):
    try:
        when = make_time(
            is_all_day=body.all_day, start=body.start, end=body.end, zone=body.timezone
        )
    except ValueError as e:
        return _error(400, str(e))
    return await _answer(_get_store(request).create_event(
        user_id=user.user_id,
        calendar_id=body.calendar_id,
        title=body.title,
        when=when,
        location=body.location,
        notes=body.notes,
        attendees=[a.model_dump() for a in body.attendees],
    ))


@router.get("/api/calendar/events/{event_id}")
async def get_event(
    event_id: str,
    request: Request,
    include_deleted: bool = False,
    user: CurrentUser = Depends(current_user),
):
    return await _answer(
        _get_store(request).get_event(event_id, user.user_id, include_deleted=include_deleted)
    )


@router.patch("/api/calendar/events/{event_id}")
async def patch_event(
    event_id: str,
    body: EventPatch,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    retime = None
    if any(v is not None for v in (body.start, body.end, body.timezone, body.all_day)):
        def retime(old):
            return changed_time(
                old, is_all_day=body.all_day, start=body.start, end=body.end, zone=body.timezone
            )
    return await _answer(_get_store(request).update_event(
        event_id,
        user.user_id,
        version=body.version,
        retime=retime,
        title=body.title,
        location=body.location,
        notes=body.notes,
        calendar_id=body.calendar_id,
        attendees=None if body.attendees is None else [a.model_dump() for a in body.attendees],
    ))


@router.post("/api/calendar/events/{event_id}/move")
async def move_event(
    event_id: str,
    body: EventMove,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    by_days = body.shift_days is not None
    times = (body.start, body.end)
    if (by_days and any(times)) or (not by_days and not all(times)):
        return _error(400, "must provide start+end OR shift_days")
    if by_days:
        return await _answer(
            store.shift_event(event_id, user.user_id, body.shift_days, version=body.version)
        )

    def retime(old):
        return changed_time(old, is_all_day=None, start=body.start, end=body.end, zone=None)

    return await _answer(
        store.update_event(event_id, user.user_id, version=body.version, retime=retime)
    )


@router.delete("/api/calendar/events/{event_id}")
async def delete_event(
    event_id: str,
    request: Request,
    version: Optional[int] = _Version,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    return await _answer(store.delete_event(event_id, user.user_id, version=version), "deleted")


@router.post("/api/calendar/events/{event_id}/restore")
async def restore_event(
    event_id: str,
    request: Request,
    version: Optional[int] = _Version,
    user: CurrentUser = Depends(current_user),
):
    store = _get_store(request)
    return await _answer(store.restore_event(event_id, user.user_id, version=version), "restored")
