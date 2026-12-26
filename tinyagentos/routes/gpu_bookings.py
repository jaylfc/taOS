"""GPU bookings API endpoints.

CRUD for GPU resource bookings (see tinyagentos/gpu_broker/queue_store for the store).
"""

from __future__ import annotations

import json
import time

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from tinyagentos.auth_context import current_user, require_owner_or_admin
from tinyagentos.gpu_broker.queue_store import QueueStore

router = APIRouter()


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

class BookingCreate(BaseModel):
    title: str = Field(..., description="Booking title / description")
    start: datetime = Field(..., description="Booking start (ISO-8601 or unix timestamp)")
    end: datetime = Field(..., description="Booking end (ISO-8601 or unix timestamp)")
    priority: int = Field(0, ge=0, le=10, description="Booking priority (0=normal)")
    device: str | None = Field(None, description="Device identifier (e.g. gpu0, gpu1, whole-machine)")


class BookingResponse(BaseModel):
    id: str
    start: float
    end: float
    title: str
    priority: int
    owner: str
    status: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_ts(value) -> float:
    """Convert a datetime or numeric value to a unix timestamp float."""
    if isinstance(value, datetime):
        return value.timestamp()
    return float(value)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/api/gpu/bookings", status_code=201)
async def create_booking_route(request: Request, body: BookingCreate,
                               user=Depends(current_user)):
    """Create a new GPU resource booking.

    The booking reserves specific GPU(s)/device(s) for a time window.
    Agent-booked slots above a configurable size/length require owner approval
    (enforced by the broker when admitting jobs).
    """
    broker = request.app.state.gpu_broker
    if broker is None:
        raise HTTPException(503, "GPU queue is off or not configured")
    start = _parse_ts(body.start)
    end = _parse_ts(body.end)
    if end <= start:
        raise HTTPException(400, "Booking end must be after start")
    qs: QueueStore = request.app.state.gpu_queue_store
    if qs is None:
        raise HTTPException(503, "Queue store not available")
    booking_id = await qs.create_booking(
        start=start, end=end, title=body.title,
        priority=body.priority, owner=user.user_id,
        device=body.device or "whole-machine",
    )
    return {"id": booking_id, "start": start, "end": end,
            "title": body.title, "priority": body.priority,
            "owner": user.user_id, "status": "active", "device": body.device or "whole-machine"}


@router.get("/api/gpu/bookings")
async def list_bookings_route(request: Request,
                              user=Depends(current_user)):
    """List bookings, optionally filtered by the authenticated user or status."""
    qs: QueueStore = request.app.state.gpu_queue_store
    if qs is None:
        raise HTTPException(503, "Queue store not available")
    filter_user = user.user_id
    filter_status = None  # could be extended from query params
    # Support optional owner and status query parameters
    owner = request.query_params.get("owner")
    status = request.query_params.get("status")
    if owner:
        filter_user = owner
    if status:
        filter_status = status
    bookings = await qs.list_bookings(user_id=filter_user, status=filter_status)
    return {"bookings": bookings}


@router.delete("/api/gpu/bookings/{booking_id}")
async def cancel_booking_route(request: Request, booking_id: str,
                               user=Depends(current_user)):
    """Cancel a booking. Owner or admin may cancel."""
    broker = request.app.state.gpu_broker
    qs: QueueStore = request.app.state.gpu_queue_store
    if qs is None:
        raise HTTPException(503, "Queue store not available")
    # Owner check: the booking's owner must match the authenticated user,
    # or the caller must be admin.
    booking = await qs.get_booking(booking_id)
    if booking is None:
        raise HTTPException(404, "no such booking")
    is_admin = user.is_admin
    booking_owner = booking["owner"]
    if not is_admin and booking_owner != user.user_id:
        raise HTTPException(403, "only the booking owner or an admin may cancel")
    ok = await qs.cancel_booking(booking_id)
    if not ok:
        raise HTTPException(404, "no such booking")
    from fastapi.responses import Response
    return Response(status_code=204)