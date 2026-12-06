from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from tinyagentos.auth import get_current_user
from tinyagentos.contacts_store import ContactsStore
from tinyagentos.notifications import NotificationStore
from tinyagentos.routes.auth import _require_admin

router = APIRouter()


@router.post("/api/device-link/v1/notifications")
async def receive_mirrored_notification(request: Request):
    """Receive a mirrored notification from a peer device.

    The notification is stored under the linked person with source
    ``mirror:<origin_did>``, deduped by (origin_did, origin_id).
    Webhook is off; the row is never re-mirrored.

    Requires authentication; the caller must have a valid peer token.
    """
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required")

    try:
        body = await request.json()
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    origin_did = body.get("origin_did")
    origin_id = body.get("origin_id")
    title = body.get("title")
    message = body.get("message")
    level = body.get("level", "info")
    source = body.get("source", "system")
    data = body.get("data", {})

    if not origin_did or not origin_id or not title:
        raise HTTPException(status_code=400, detail="origin_did, origin_id and title are required")

    notif_store = request.app.state.notifications
    # Attempt to store the mirrored notification.
    row_id = await notif_store.add_mirrored(
        origin_did=origin_did,
        origin_id=origin_id,
        title=title,
        message=message,
        level=level,
        source=source,
        data=data,
        user_id=user_id,
    )

    if row_id is None:
        # User has not opted into mirroring.
        raise HTTPException(status_code=403, detail="not_opted_in")

    return {"ok": True, "row_id": row_id}


@router.post("/api/device-link/v1/notifications/state")
async def mirror_notification_state(request: Request):
    """State sync: dismiss/read on any device clears all mirrored copies.

    When a notification is dismissed or read on any device, all mirrored
    copies across all linked devices are cleared.  A pinned pending consent
    row is only marked read on the origin device.

    Requires authentication.
    """
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required")

    try:
        body = await request.json()
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    action = body.get("action")  # "dismiss" or "read"
    notif_id = body.get("notif_id")

    notif_store = request.app.state.notifications

    if action == "dismiss":
        # Dismiss on any device clears ALL mirrored rows for this person.
        # Find all mirrored rows for this user and archive them.
        async with notif_store._db.execute(
            "SELECT id FROM notifications WHERE user_id = ? AND source LIKE 'mirror:%' AND archived = 0",
            (user_id,),
        ) as cur:
            mirrored_rows = await cur.fetchall()
        for r in mirrored_rows:
            await notif_store.archive(r[0], user_id=user_id)
        return {"ok": True, "cleared": len(mirrored_rows)}

    elif action == "read":
        # Read on any device: mark the specific notification read,
        # and clear all other mirrored copies.
        # First, mark this specific notification as read.
        await notif_store.mark_read(notif_id, user_id=user_id)
        # Then clear all other mirrored rows (same source pattern).
        async with notif_store._db.execute(
            "SELECT id FROM notifications WHERE user_id = ? AND source LIKE 'mirror:%' AND archived = 0 AND id != ?",
            (user_id, notif_id),
        ) as cur:
            other_rows = await cur.fetchall()
        for r in other_rows:
            await notif_store.archive(r[0], user_id=user_id)
        return {"ok": True, "cleared": len(other_rows)}

    raise HTTPException(status_code=400, detail="invalid action, expected 'dismiss' or 'read'")