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


async def reopen_asked_list_items(
    request: Request, decision: dict, item_id: str | None = None
) -> None:
    """Set an agent's asked list items back to open when their question is
    answered (tsk-2g3oow care item 3).

    Best-effort: the answer is already persisted, so a store hiccup is logged
    and never fails the answer. Only items still in ``asks`` carrying this
    decision's id are reopened; an item the agent moved on meanwhile keeps its
    state and text (the version rule). No-op when the store is not wired.
    A reopened item tells its owner and taOSmd like any other change.
    With ``item_id`` only that item is looked at.
    """
    store = getattr(request.app.state, "agent_list_store", None)
    if store is None:
        return
    decision_id = decision.get("id")
    if not decision_id:
        return
    try:
        reopened = await store.reopen_asked_for_question(decision_id, item_id=item_id)
        from tinyagentos.routes.agent_list_support import announce_agent_changes

        for item in reopened:
            await announce_agent_changes(request, item["agent_id"], [item], "changed")
    except Exception:
        logger.warning(
            "could not reopen asked list items for decision %s",
            decision_id,
            exc_info=True,
        )


async def publish_request_decided(
    request: Request,
    *,
    kind: str,
    request_id: str,
    outcome: str,
    user_ids: list[str],
) -> None:
    """Best-effort live SSE event when an access request (scope or auth) is decided."""
    bus = getattr(request.app.state, "event_bus", None)
    if bus is None:
        return
    for uid in sorted({str(u or "").strip() for u in user_ids if str(u or "").strip()}):
        try:
            await bus.publish_to(
                f"user:{uid}",
                SystemEvent(
                    kind="request.decided",
                    source="decisions",
                    targets=["user"],
                    payload={
                        "kind": kind,
                        "request_id": request_id,
                        "outcome": outcome,
                    },
                ),
            )
        except Exception:
            logger.warning(
                "request.decided SSE broadcast failed for %s %s",
                kind,
                request_id,
                exc_info=True,
            )


async def retire_request_and_notify(
    request: Request,
    *,
    source: str,
    kind: str,
    request_id: str,
    outcome: str,
) -> None:
    """Archive a request's bell notification and publish a live ``request.decided`` SSE event.

    Delivers to the deciding user (an expiry has none), any archived-notification recipients, and
    the same visibility set as GET /api/decisions/earlier (admins for auth and
    scope requests, plus the agent's owner for scope requests) even when no
    bell notification row was stored.
    """
    from tinyagentos.notification_labels import admin_user_ids

    app_state = request.app.state
    notifs = getattr(app_state, "notifications", None)
    hit = []
    if notifs is not None:
        try:
            hit = await notifs.archive_by_data_ref(source, "request_id", request_id) or []
        except Exception:
            pass
    uids: list[str] = [h.get("user_id") for h in hit if isinstance(h, dict) and h.get("user_id")]
    # An expiry is swept inside whoever's GET came by: that caller decided nothing and may not see the request.
    if outcome != "expired" and getattr(request.state, "user_id", None):
        uids.append(request.state.user_id)
    uids.extend(admin_user_ids(app_state))
    if kind == "scope_request":
        sstore = getattr(app_state, "agent_scope_requests", None)
        reg = getattr(app_state, "agent_registry", None)
        if sstore is not None and reg is not None:
            try:
                rec = await sstore.get(request_id)
                cid = rec.get("canonical_id") if isinstance(rec, dict) else None
                agent = await reg.get(cid) if cid else None
                owner = agent.get("user_id") if isinstance(agent, dict) else None
                if owner:
                    uids.append(str(owner))
            except Exception:
                pass
    await publish_request_decided(
        request, kind=kind, request_id=request_id, outcome=outcome, user_ids=uids
    )


