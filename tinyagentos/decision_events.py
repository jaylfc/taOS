"""Best-effort live notification/SSE helpers for Decision answers.

Kept in a small module so the large decisions route and the expiry/project-create
guards can share them without growing routes/decisions.py past its size baseline.
"""
from __future__ import annotations

import logging

from fastapi import Request

from tinyagentos.events.bus import SystemEvent

logger = logging.getLogger(__name__)


async def _close_decision_notification(request: Request, decision: dict) -> bool:
    """On answer or withdrawal, archive the Decision's notification (found by
    its Decision reference) and tell the owner's live channel so the bell, feed
    and bar dot drop it at once. Idempotent and best-effort. False when the
    notification could not be archived, for a caller that tries again.

    NOT withdrawn here: a web push already delivered to a device and a desktop
    toast already on screen. Neither has a server-to-device recall path today
    (the push payload carries a collapse tag, the service worker has no close
    handler)."""
    notifs = getattr(request.app.state, "notifications", None)
    if notifs is None:
        return True
    try:
        hit = await notifs.archive_by_data_ref("decisions", "decision_id", decision.get("id"))
    except Exception:
        logger.warning("could not archive notification for decision %s", decision.get("id"), exc_info=True)
        return False
    bus = getattr(request.app.state, "event_bus", None)
    if bus is None or not hit:
        return True
    for uid in sorted({h["user_id"] for h in hit if h.get("user_id")}):
        try:
            await bus.publish_to(f"user:{uid}", SystemEvent(
                kind="notification.archived",
                source="decisions",
                targets=["user"],
                payload={
                    "decision_id": decision.get("id"),
                    "source": "decisions",
                    "ids": [h["id"] for h in hit if h.get("user_id") == uid],
                },
            ))
        except Exception:
            logger.warning("notification.archived broadcast failed for %s", decision.get("id"), exc_info=True)
    return True


async def _publish_answer_event(request: Request, decision: dict) -> None:
    """Best-effort: push a ``decision.answered`` event to SSE clients so every open
    surface (the chat thread that rendered the block, plus the Decisions app)
    updates live without a refresh.

    Published to the owner's ``user:<id>`` channel, NOT broadcast: the payload is
    the full decision record and the list/get routes scope decisions per user, so
    a broadcast would hand every connected user (and, via the replay buffer,
    every late connector) other users' decision content. An ownerless decision
    is skipped -- live update is best-effort and the apps refetch on focus.
    It never runs consent side effects and never breaks the answer if the
    emitter is absent (e.g. on hosts where the event bus has not been started)
    or fails.
    """
    bus = getattr(request.app.state, "event_bus", None)
    if bus is None:
        return
    payload = dict(decision) if isinstance(decision, dict) else {"id": decision.get("id")}
    payload["decision_id"] = payload.get("id")
    owner = str(payload.get("user_id") or "").strip()
    if not owner:
        return
    try:
        await bus.publish_to(f"user:{owner}", SystemEvent(
            kind="decision.answered",
            source="decisions",
            targets=["user"],
            payload=payload,
        ))
    except Exception:
        logger.warning(
            "decision.answered SSE broadcast failed for %s",
            decision.get("id"),
            exc_info=True,
        )


