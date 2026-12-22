"""Agent-token route log (moved out of auth_middleware.py).

JSON lines of the routes a bound agent's local token called, written to
{data_dir}/logs/agent-token-routes.jsonl. Logging never raises into a request.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
from datetime import UTC, datetime
from pathlib import Path

from starlette.requests import Request

logger = logging.getLogger(__name__)


class _RaisingRotatingFileHandler(logging.handlers.RotatingFileHandler):
    def handleError(self, record):
        raise


def _get_agent_token_routes_logger(data_dir: Path) -> logging.Logger:
    """Return the module-level logger for agent token route recording.

    The logger writes JSON lines to {data_dir}/logs/agent-token-routes.jsonl
    with a RotatingFileHandler (maxBytes=5MB, backupCount=3). The handler is
    attached once, propagate=False so logs don't bubble to root.
    """
    log_logger = logging.getLogger("taos.agent_token_routes")
    log_logger.propagate = False
    log_logger.setLevel(logging.INFO)

    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "agent-token-routes.jsonl"

    # Attach handler only once if not already attached to this path
    for handler in log_logger.handlers:
        if isinstance(handler, logging.handlers.RotatingFileHandler):
            if handler.baseFilename == str(log_path):
                return log_logger
    # Remove any existing handlers before attaching new one
    for handler in log_logger.handlers[:]:
        log_logger.removeHandler(handler)
        handler.close()

    handler = _RaisingRotatingFileHandler(
        log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    # JSON line formatter: just the message (we format as JSON in the caller)
    handler.setFormatter(logging.Formatter("%(message)s"))
    log_logger.addHandler(handler)

    return log_logger


async def call_and_record_bound_agent(
    request: Request, call_next, auth_mgr, bound_agent: str
):
    """Call the next handler and record the bound-agent local-token route.

    Sets request.state.agent_name, calls call_next, writes the same JSON log
    line as the non-exempt local-token path (inside the same try/except), and
    returns the response.
    """
    request.state.agent_name = bound_agent
    response = await call_next(request)
    # Record the bound-agent local-token request (LOG ONLY)
    try:
        route_obj = request.scope.get("route")
        route_template = getattr(route_obj, "path", None) or "<unmatched>"
        log_entry = {
            "ts": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "method": request.method,
            "route": route_template,
            "agent": bound_agent,
            "status": response.status_code,
        }
        log_logger = _get_agent_token_routes_logger(auth_mgr.data_dir)
        log_logger.info(json.dumps(log_entry, separators=(",", ":")))
    except Exception:
        # Warning must never raise into the request either
        try:
            logger.warning("Failed to record agent token route", exc_info=True)
        except Exception:
            pass
    return response
