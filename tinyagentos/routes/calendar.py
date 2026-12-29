"""Calendars and the changes feed under /api/calendar/ (events: calendar_events.py).

Every route works on the signed-in person's own rows; anyone else's answers
404. Agents have no calendar permission yet and get 403. Live changes go to the
person's /api/events/stream.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request

from tinyagentos.auth_context import CurrentUser, current_user
from tinyagentos.calendar_http import VERSION_QUERY, answer, get_store, people_only
from tinyagentos.calendar_models import CalendarCreate, CalendarPatch

router = APIRouter(dependencies=[Depends(people_only)])


@router.get("/api/calendar/calendars")
async def list_calendars(
    request: Request, include_deleted: bool = False, user: CurrentUser = Depends(current_user)
):
    return await get_store(request).list_calendars(user.user_id, include_deleted=include_deleted)


@router.post("/api/calendar/calendars")
async def create_calendar(
    body: CalendarCreate, request: Request, user: CurrentUser = Depends(current_user)
):
    return await get_store(request).create_calendar(user_id=user.user_id, **body.model_dump())


@router.get("/api/calendar/calendars/{calendar_id}")
async def get_calendar(calendar_id: str, request: Request, user: CurrentUser = Depends(current_user)):
    return await answer(get_store(request).get_calendar(calendar_id, user.user_id))


@router.patch("/api/calendar/calendars/{calendar_id}")
async def patch_calendar(
    calendar_id: str,
    body: CalendarPatch,
    request: Request,
    user: CurrentUser = Depends(current_user),
):
    store = get_store(request)
    return await answer(store.update_calendar(calendar_id, user.user_id, **body.model_dump()))


@router.delete("/api/calendar/calendars/{calendar_id}")
async def delete_calendar(
    calendar_id: str,
    request: Request,
    version: Optional[int] = VERSION_QUERY,
    user: CurrentUser = Depends(current_user),
):
    store = get_store(request)
    return await answer(
        store.delete_calendar(calendar_id, user.user_id, version=version), ("deleted", "calendar")
    )


@router.post("/api/calendar/calendars/{calendar_id}/restore")
async def restore_calendar(
    calendar_id: str,
    request: Request,
    version: Optional[int] = VERSION_QUERY,
    user: CurrentUser = Depends(current_user),
):
    store = get_store(request)
    return await answer(
        store.restore_calendar(calendar_id, user.user_id, version=version), ("restored", "calendar")
    )


@router.get("/api/calendar/changes")
async def changes(
    request: Request,
    calendar_id: str = Query(...),
    since: int = Query(0, ge=0, le=2**62, description="The change_seq you have already seen"),
    user: CurrentUser = Depends(current_user),
):
    return await answer(get_store(request).changes(calendar_id, user.user_id, since))
