"""Controller drain routes: refuse new work politely ahead of a restart.

Moved out of ``routes/system.py`` (tsk-vkgwys, #4593 size split) so the system
router stays under its file-size baseline.  ``POST /api/system/drain`` switches
the controller into draining; ``GET /api/system/drain`` reports
``{draining, in_flight, oldest_s}``.  While draining, ``DrainMiddleware``
(``tinyagentos/middleware/drain.py``) refuses new non-exempt requests with 503 +
``Retry-After: 2``.  The admin/loopback gate lives in ``routes/system.py``
(``prepare-shutdown`` shares it), so it is imported from there.
"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request

from tinyagentos.routes.system import _require_admin_or_loopback

router = APIRouter()


@router.post("/api/system/drain", dependencies=[Depends(_require_admin_or_loopback)])
async def drain_controller(request: Request):
    """Switch the controller into draining ahead of a restart.

    Admin or host local token (the same gate as prepare-shutdown), plus the
    loopback systemd stop hook.  While draining, new non-exempt requests are
    refused with 503 + Retry-After: 2 and ``{"reason": "draining"}``; the drain
    and health routes keep answering.  In-flight requests finish normally.
    Persists until the process restarts; there is no un-drain because the
    controller is expected to be bounced right after draining.
    """
    state = request.app.state
    state._draining = True
    state._drain_since = time.monotonic()
    return {"status": "draining"}


@router.get("/api/system/drain", dependencies=[Depends(_require_admin_or_loopback)])
async def drain_status(request: Request):
    """Report drain state: {draining, in_flight, oldest_s}."""
    state = request.app.state
    starts = getattr(state, "_drain_starts", None) or []
    now = time.monotonic()
    oldest_s = max(0.0, now - min(starts)) if starts else 0.0
    return {
        "draining": bool(getattr(state, "_draining", False)),
        "in_flight": int(getattr(state, "_drain_in_flight", 0)),
        "oldest_s": oldest_s,
    }
