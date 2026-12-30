"""Screensaver settings for the signed-in person.

``GET /api/desktop/screensaver`` and ``PUT /api/desktop/screensaver``.
A member can read and write their own rows. The body has no account id,
so one session cannot address another person. Agents, devices and the
host token are refused. Nothing here is recorded as activity, and nothing
here starts a picture.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict

from tinyagentos.middleware.csrf import verify_csrf
from tinyagentos.screensaver_store import (
    SettingsRefusal,
    SettingsUnreadable,
    store_for,
)

logger = logging.getLogger(__name__)

# The same CSRF check the other session writes use. It is on this router so a
# member's save is still checked when the router is mounted from lock settings.
router = APIRouter(dependencies=[Depends(verify_csrf)])


class SaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    value: Any


def _person(request: Request) -> str:
    """Session cookie only. A member counts. An admin is not a bypass."""
    via = getattr(request.state, "via", None)
    user_id = getattr(request.state, "user_id", None)
    if via != "session":
        if via:
            raise HTTPException(status_code=403, detail="a signed-in person is required")
        raise HTTPException(status_code=401, detail="authentication required")
    if not user_id:
        raise HTTPException(status_code=401, detail="authentication required")
    return user_id


def _store(request: Request):
    return store_for(request.app.state.data_dir)


def _unreadable(exc: SettingsUnreadable) -> JSONResponse:
    logger.warning("screensaver settings unreadable (%s)", exc.which)
    if exc.which == "list":
        message = "screensaver settings list could not be read"
    else:
        message = "saved screensaver settings could not be read"
    return JSONResponse({"error": message}, status_code=500)


@router.get("/api/desktop/screensaver")
async def get_screensaver(request: Request, user_id: str = Depends(_person)):
    """Every screensaver row, with this person's saved values filled in."""
    try:
        return await asyncio.to_thread(_store(request).view, user_id)
    except SettingsUnreadable as exc:
        return _unreadable(exc)


@router.put("/api/desktop/screensaver")
async def put_screensaver(body: SaveIn, request: Request, user_id: str = Depends(_person)):
    """Save one row that is kept for the person. Other rows are refused."""
    try:
        return await asyncio.to_thread(_store(request).save, user_id, body.key, body.value)
    except SettingsRefusal as exc:
        return JSONResponse({"error": exc.error}, status_code=422)
    except SettingsUnreadable as exc:
        return _unreadable(exc)
