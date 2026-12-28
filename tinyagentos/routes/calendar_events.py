"""Events under /api/calendar/events. See calendar.py for who may call.

A repeating event is one record (the series). ``occurrence`` names one of its
occurrences by the ``recurrence_id`` a range answer gave: PATCH, move, DELETE
and restore then touch that one only, and without it the whole series.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request

from tinyagentos.auth_context import CurrentUser, current_user
from tinyagentos.calendar_http import (
    VERSION_QUERY,
    answer,
    error,
    get_store,
    if_match,
    people_only,
)
from tinyagentos.calendar_models import EventCreate, EventMove, EventPatch
from tinyagentos.calendar_times import changed_time, make_time, parse_range, shifted

router = APIRouter(dependencies=[Depends(people_only)])

_Occurrence = Query(None, max_length=40, description="One occurrence of a repeating event")
_IfMatch = Depends(if_match)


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
        return await get_store(request).list_events(
            user.user_id, span=parse_range(start, end), calendar_id=calendar_id,
            include_deleted=include_deleted,
        )
    except ValueError as e:
        return error(400, str(e))


@router.post("/api/calendar/events")
async def create_event(body: EventCreate, request: Request, user: CurrentUser = Depends(current_user)):
    try:
        when = make_time(is_all_day=body.all_day, start=body.start, end=body.end, zone=body.tzid)
    except ValueError as e:
        return error(400, str(e))
    return await answer(get_store(request).create_event(
        user_id=user.user_id,
        calendar_id=body.calendar_id,
        title=body.title,
        when=when,
        location=body.location,
        notes=body.notes,
        attendees=[a.model_dump() for a in body.attendees],
        rrule=body.rrule,
        exdates=body.exdates,
        ical_uid=body.ical_uid,
    ))


@router.get("/api/calendar/events/{event_id}")
async def get_event(
    event_id: str,
    request: Request,
    include_deleted: bool = False,
    user: CurrentUser = Depends(current_user),
):
    return await answer(
        get_store(request).get_event(event_id, user.user_id, include_deleted=include_deleted)
    )


@router.patch("/api/calendar/events/{event_id}")
async def patch_event(
    event_id: str,
    body: EventPatch,
    request: Request,
    matched=_IfMatch,
    user: CurrentUser = Depends(current_user),
):
    retime = None
    if any(v is not None for v in (body.start, body.end, body.tzid, body.all_day)):
        def retime(old):
            return changed_time(
                old, is_all_day=body.all_day, start=body.start, end=body.end, zone=body.tzid
            )
    changes = {
        "version": body.version,
        "if_match": matched,
        "retime": retime,
        "title": body.title,
        "location": body.location,
        "notes": body.notes,
        "attendees": None if body.attendees is None else [a.model_dump() for a in body.attendees],
    }
    store = get_store(request)
    if body.occurrence is None:
        return await answer(store.update_event(
            event_id, user.user_id, **changes,
            calendar_id=body.calendar_id, rrule=body.rrule, exdates=body.exdates,
        ))
    if any(v is not None for v in (body.calendar_id, body.rrule, body.exdates)):
        return error(400, "one occurrence has no rrule, exdates or calendar of its own")
    return await answer(store.change_occurrence(event_id, user.user_id, body.occurrence, **changes))


@router.post("/api/calendar/events/{event_id}/move")
async def move_event(
    event_id: str,
    body: EventMove,
    request: Request,
    matched=_IfMatch,
    user: CurrentUser = Depends(current_user),
):
    by_days = body.shift_days is not None
    times = (body.start, body.end)
    if (by_days and any(times)) or (not by_days and not all(times)):
        return error(400, "must provide start+end OR shift_days")

    def retime(old):
        if by_days:
            return shifted(old, body.shift_days)
        return changed_time(old, is_all_day=None, start=body.start, end=body.end, zone=None)

    store = get_store(request)
    common = {"version": body.version, "if_match": matched, "retime": retime}
    if body.occurrence is None:
        return await answer(store.update_event(event_id, user.user_id, **common))
    return await answer(store.change_occurrence(event_id, user.user_id, body.occurrence, **common))


@router.delete("/api/calendar/events/{event_id}")
async def delete_event(
    event_id: str,
    request: Request,
    occurrence: Optional[str] = _Occurrence,
    version: Optional[int] = VERSION_QUERY,
    matched=_IfMatch,
    user: CurrentUser = Depends(current_user),
):
    store = get_store(request)
    precondition = {"version": version, "if_match": matched}
    if occurrence is None:
        work = store.delete_event(event_id, user.user_id, **precondition)
    else:
        work = store.delete_occurrence(event_id, user.user_id, occurrence, **precondition)
    return await answer(work, ("deleted", "event"))


@router.post("/api/calendar/events/{event_id}/restore")
async def restore_event(
    event_id: str,
    request: Request,
    occurrence: Optional[str] = _Occurrence,
    version: Optional[int] = VERSION_QUERY,
    matched=_IfMatch,
    user: CurrentUser = Depends(current_user),
):
    store = get_store(request)
    precondition = {"version": version, "if_match": matched}
    if occurrence is None:
        work = store.restore_event(event_id, user.user_id, **precondition)
    else:
        work = store.restore_occurrence(event_id, user.user_id, occurrence, **precondition)
    return await answer(work, ("restored", "event"))
