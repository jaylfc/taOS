"""Expiry sweep for pending agent auth and scope requests.

Runs from public consent routes, so it is failure-isolated per store and takes
the same per-request approval lock the approve/deny/use-existing routes hold.
"""
from __future__ import annotations

import logging

from fastapi import Request

from tinyagentos.decision_events import (
    _close_decision_notification,
    _publish_answer_event,
)

logger = logging.getLogger(__name__)


async def _retire_linked_project_create_decisions(
    request: Request, auth_request_id: str
) -> None:
    """Close a pending project_create Decision whose auth request just expired.

    Otherwise the owner could still answer the card after the linked access
    request expired, record an approval that performs no project creation, and
    send the asking agent a misleading reply. Superseding it keeps the UI and
    the reply truthful.
    """
    decision_store = getattr(request.app.state, "decision_store", None)
    if decision_store is None:
        return
    try:
        rows = await decision_store.find_by_metadata("auth_request_id", auth_request_id)
    except Exception:
        logger.warning(
            "agent-request sweep: could not find linked decisions for %s",
            auth_request_id,
            exc_info=True,
        )
        return
    for row in rows:
        meta = row.get("metadata") or {}
        if meta.get("kind") != "project_create" or row.get("status") != "pending":
            continue
        try:
            if not await decision_store.supersede(row["id"]):
                continue
            updated = await decision_store.get(row["id"]) or row
            await _close_decision_notification(request, updated)
            await _publish_answer_event(request, updated)
        except Exception:
            logger.warning(
                "agent-request sweep: could not retire project_create decision for %s",
                auth_request_id,
                exc_info=True,
            )


async def _sweep_store(
    request: Request,
    *,
    store_name: str,
    table: str,
    retire,
    retire_linked_decisions: bool = False,
) -> None:
    """Expire stale rows in one request store, one locked row at a time.

    Each flip takes the same per-request approve lock the approve/deny/use-
    existing routes hold, so an expiry cannot race an approval that is midway
    through writing grants. A failure in this store is logged and isolated:
    it must never stop the caller (e.g. a scope-store failure must not block
    auth-request intake or token pickup).
    """
    from tinyagentos.agent_request_expiry import expire_ids, stale_pending_ids
    from tinyagentos.routes.agent_auth_requests import _get_approve_lock

    store = getattr(request.app.state, store_name, None)
    db = getattr(store, "_db", None)
    if store is None or db is None:
        return

    try:
        stale_ids = await stale_pending_ids(db, table)
    except Exception:
        logger.warning("agent-request sweep: could not scan %s", table, exc_info=True)
        return

    for request_id in stale_ids:
        lock = _get_approve_lock(request, request_id)
        try:
            async with lock:
                flipped = await expire_ids(db, table, [request_id])
                if request_id not in flipped:
                    continue
                try:
                    await retire(request, request_id)
                except Exception:
                    logger.warning(
                        "agent-request sweep: could not archive bell for %s",
                        request_id,
                        exc_info=True,
                    )
                if retire_linked_decisions:
                    await _retire_linked_project_create_decisions(request, request_id)
        except Exception:
            logger.warning(
                "agent-request sweep: could not expire %s in %s",
                request_id,
                table,
                exc_info=True,
            )
        finally:
            locks = getattr(request.app.state, "_approve_locks", None)
            if locks is not None and locks.get(request_id) is lock:
                locks.pop(request_id, None)


async def sweep_auth_requests(request: Request) -> None:
    """Expire stale pending auth requests and archive their bells (best effort)."""
    from tinyagentos.routes.agent_auth_requests import _retire_request_notification

    await _sweep_store(
        request,
        store_name="auth_requests",
        table="auth_requests",
        retire=_retire_request_notification,
        retire_linked_decisions=True,
    )


async def sweep_scope_requests(request: Request) -> None:
    """Expire stale pending scope requests and archive their bells (best effort)."""
    from tinyagentos.routes.agent_auth_requests import _retire_scope_request_notification

    await _sweep_store(
        request,
        store_name="agent_scope_requests",
        table="agent_scope_requests",
        retire=_retire_scope_request_notification,
    )


async def sweep_agent_requests(request: Request) -> None:
    """Expire stale pending auth and scope requests and archive their bells.

    Safe to call when a store is missing or not yet opened. Each store is
    swept independently so a failure in one cannot block the other. Route
    handlers should prefer the store-specific sweep (sweep_auth_requests or
    sweep_scope_requests) unless they genuinely need both.
    """
    await sweep_auth_requests(request)
    await sweep_scope_requests(request)
