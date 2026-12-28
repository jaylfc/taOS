"""How often one person may send and read the live list.

Counted per person, not per machine or device, and per process.
"""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from tinyagentos.rate_limit import MovingWindowLimiter, rate_limited_response

SYNCS_PER_MINUTE = 600  # ten collectors at their fastest
LISTS_PER_MINUTE = 120
PAGES_PER_MINUTE = 240  # pages a person's devices ask for
PAGE_WORK_PER_MINUTE = 1200  # two calls of a collector for each, and its waiting


def _check(request: Request, attr: str, limit: int, user_id: str) -> JSONResponse | None:
    limiter = getattr(request.app.state, attr, None)
    if limiter is None:
        limiter = MovingWindowLimiter(limit, 60.0)
        setattr(request.app.state, attr, limiter)
    if limiter.check(user_id):
        return None
    return rate_limited_response("rate_limited", limiter.retry_after(user_id))


def sync_limited(request: Request, user_id: str) -> JSONResponse | None:
    return _check(request, "coding_sync_limiter", SYNCS_PER_MINUTE, user_id)


def list_limited(request: Request, user_id: str) -> JSONResponse | None:
    return _check(request, "coding_list_limiter", LISTS_PER_MINUTE, user_id)


def page_limited(request: Request, user_id: str) -> JSONResponse | None:
    return _check(request, "coding_page_limiter", PAGES_PER_MINUTE, user_id)


def page_work_limited(request: Request, user_id: str) -> JSONResponse | None:
    return _check(request, "coding_page_work_limiter", PAGE_WORK_PER_MINUTE, user_id)
