"""Guard project_create Decisions against a closed linked auth request.

A project_create Decision is paired with one pending auth request. Once that
request expires or is decided, the card must not stay answerable: answering it
would record an approval that performs no project creation and would route a
misleading approval reply to the asking agent. Keeping this check out of the
large decisions route module avoids growing that file past its size baseline.
"""
from __future__ import annotations

import logging

from fastapi import Request

from tinyagentos.decision_events import (
    _close_decision_notification,
    _publish_answer_event,
)
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)


async def closed_project_create_reason(
    request: Request, decision: dict
) -> tuple[str, str] | None:
    """Return ``(linked_status, message)`` if the linked auth request is closed.

    Sweeps first so an expired row is noticed before the Decision is answered.
    When the Decision is still pending it is superseded (and its bell closed) so
    the UI cannot present an approval that performs no assignment.
    """
    meta = decision.get("metadata") or {}
    if meta.get("kind") != "project_create":
        return None
    auth_request_id = meta.get("auth_request_id")
    if not auth_request_id:
        return None
    from tinyagentos.agent_request_lifecycle import sweep_auth_requests

    await sweep_auth_requests(request)
    auth_store = getattr(request.app.state, "auth_requests", None)
    if auth_store is None:
        return None
    record = await auth_store.get(auth_request_id)
    if record is not None and record.get("status") == "pending":
        return None
    status = record.get("status") if record else "missing"
    store = request.app.state.decision_store
    try:
        if decision.get("status") == "pending" and await store.supersede_if_pending(decision["id"]):
            refreshed = await store.get(decision["id"]) or decision
            await _close_decision_notification(request, refreshed)
            await _publish_answer_event(request, refreshed)
            from tinyagentos.routes.decisions import _fanout_decision_state

            await _fanout_decision_state(request, refreshed, "answered")
    except Exception:
        logger.warning(
            "project_create: could not retire decision %s after linked request closed",
            decision.get("id"),
            exc_info=True,
        )
    return status, f"the linked access request is {status}; this decision can no longer be answered"


def closed_project_create_response(reason: tuple[str, str]) -> JSONResponse:
    """Response for a human/agent Decision answer refused by the guard."""
    status, message = reason
    return JSONResponse(
        {"error": message, "linked_request_status": status}, status_code=409
    )
