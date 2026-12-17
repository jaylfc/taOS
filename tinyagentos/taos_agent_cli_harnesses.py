"""Readiness checks for the taOS Agent harnesses that need a secret.

Kept out of :mod:`tinyagentos.routes.taos_agent` (at its size budget): each
helper returns ``(value, problem)`` where ``problem`` is the 503 response the
chat route sends back as is, or None when the harness is ready.
"""
from __future__ import annotations

import logging

from fastapi.responses import JSONResponse

from tinyagentos.hermes_runtime import HERMES_API_KEY_SECRET

logger = logging.getLogger("tinyagentos.routes.taos_agent")

_HERMES_NOT_READY = (
    "Hermes is not ready: add a hermes_api_key secret (the api_server's "
    "API_SERVER_KEY) in Secrets, or switch the taOS Agent to opencode."
)


async def hermes_key_or_problem(app_state) -> tuple[str, JSONResponse | None]:
    """Read the hermes_api_key secret (same lookup hermes_key_present uses)."""
    store = getattr(app_state, "secrets", None)
    if store is None:
        return "", JSONResponse({"error": _HERMES_NOT_READY}, status_code=503)
    try:
        row = await store.get(HERMES_API_KEY_SECRET)
    except Exception:
        logger.warning("taos-agent: could not read the secrets store")
        return "", JSONResponse({"error": _HERMES_NOT_READY}, status_code=503)
    key = (row or {}).get("value") or ""
    if not key:
        return "", JSONResponse({"error": _HERMES_NOT_READY}, status_code=503)
    return key, None
