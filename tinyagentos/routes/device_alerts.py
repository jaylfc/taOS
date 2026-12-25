"""``GET /api/device/v1/alerts``: cluster alerts (a machine went offline or came
back) for the person this device is paired to. Only alerts of the last 24
hours that this person has not read, archived or muted, newest first.
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request

from tinyagentos.device_alert_rows import list_device_alerts
from tinyagentos.device_auth import device_scope
from tinyagentos.device_scopes import ACTIVITY_READ
from tinyagentos.routes.device_state import _iso

router = APIRouter()

# Fixed: no other source is ever handed to a device.
ALERT_KINDS = ("worker.leave", "worker.online")
ALERT_LIMIT = 5
ALERT_MAX_AGE_S = 24 * 3600
TITLE_CAP = 80
MESSAGE_CAP = 200


@router.get("/api/device/v1/alerts")
async def device_alerts(request: Request, device: dict = Depends(device_scope(ACTIVITY_READ))):
    since = int(time.time()) - ALERT_MAX_AGE_S
    rows = await list_device_alerts(
        request.app.state.notifications, device["user_id"], ALERT_KINDS, since, ALERT_LIMIT
    )
    return {"alerts": [
        {
            "id": row["id"],
            "kind": row["source"],
            "level": row["level"],
            "title": row["title"][:TITLE_CAP],
            "message": row["message"][:MESSAGE_CAP],
            "time": _iso(row["timestamp"]),
        }
        for row in rows
    ]}
