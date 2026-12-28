"""Drain middleware: count in-flight work and refuse new work while draining.

While the controller is draining (set by ``POST /api/system/drain`` ahead of a
restart), every new request that is not the drain route itself or a health
probe gets ``503`` with ``Retry-After: 2`` and ``{"reason": "draining"}``.
In-flight requests finish normally.

The drain and health routes are excluded from both the count and the refusal so
the drain status can still be read and the liveness probes still answer while
the controller is drained.
"""
from __future__ import annotations

import time

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

# Paths that keep answering and are not counted as in-flight work while the
# controller drains: the drain control plane itself, and the liveness probes
# that must answer during an update so nothing sees an error.
_DRAIN_PATH = "/api/system/drain"
_EXEMPT_PATHS = {"/api/health", "/api/version"}


class DrainMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, drain_header: str = "Retry-After", drain_after: str = "2"):
        super().__init__(app)
        self._drain_header = drain_header
        self._drain_after = drain_after

    def _exempt(self, path: str) -> bool:
        return path == _DRAIN_PATH or path in _EXEMPT_PATHS

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        state = request.app.state
        path = request.url.path
        exempt = self._exempt(path)
        draining = bool(getattr(state, "_draining", False))
        counted = False
        start: float | None = None

        if not exempt and not draining:
            in_flight = int(getattr(state, "_drain_in_flight", 0) or 0)
            starts = getattr(state, "_drain_starts", None)
            if starts is None:
                starts = []
                state._drain_starts = starts
            state._drain_in_flight = in_flight + 1
            start = time.monotonic()
            starts.append(start)
            counted = True

        try:
            if draining and not exempt:
                return JSONResponse(
                    {"reason": "draining"},
                    status_code=503,
                    headers={self._drain_header: self._drain_after},
                )
            return await call_next(request)
        finally:
            if counted:
                state._drain_in_flight = max(0, int(getattr(state, "_drain_in_flight", 1)) - 1)
                starts = getattr(state, "_drain_starts", None)
                if start is not None and starts is not None:
                    try:
                        starts.remove(start)
                    except ValueError:
                        pass


def wire_drain(app) -> None:
    """Register the drain middleware and seed the drain state on ``app``.

    Moved out of ``create_app`` (tsk-vkgwys, #4593 size split) so app.py stays
    at or under its file-size baseline; behaviour is unchanged.  Call it AFTER
    the other ``add_middleware`` calls so DrainMiddleware stays outermost and
    takes precedence over auth and body limits -- the drain and health routes
    are exempt and always answer.
    """
    # Drain middleware: refuse new work with 503 + Retry-After while the
    # controller is draining (ahead of a restart), and count in-flight requests.
    app.add_middleware(DrainMiddleware)
    # Controller drain state: flipped to True by POST /api/system/drain ahead of
    # a restart so new work is refused politely while in-flight requests finish.
    app.state._draining = False
    app.state._drain_in_flight = 0
    app.state._drain_starts: list = []
