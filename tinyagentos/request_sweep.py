"""Requests that run out unanswered take their card and notification with them,
whether or not any page is open. Also what an answer is refused with once its
request has ended."""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

from tinyagentos.coding_live import store as live_store
from tinyagentos.decision_events import _close_decision_notification, _publish_answer_event
from tinyagentos.device_removal import CHANGED, announce

logger = logging.getLogger(__name__)
_EVERY = 10  # seconds


async def end_card(app_state, decision_id: str) -> None:
    """Take a pending Decision off every surface."""
    store = getattr(app_state, "decision_store", None)
    if store is None or not decision_id or not await store.supersede_if_pending(decision_id):
        return
    from tinyagentos.routes.decisions import _fanout_decision_state  # imports this module

    request = SimpleNamespace(app=SimpleNamespace(state=app_state))
    card = await store.get(decision_id)
    await _close_decision_notification(request, card)
    await _publish_answer_event(request, card)
    await _fanout_decision_state(request, card, "answered")


async def collector_refusal(app_state, decision: dict, value) -> str | None:
    """Why an Allow cannot be recorded, or None."""
    if value != "approve":
        return None
    request_id = (decision.get("metadata") or {}).get("collector_request_id") or ""
    state = await app_state.coding_live_store.request_state(request_id, live_store._clock())
    if state == "pending":
        return None
    await end_card(app_state, decision.get("id"))
    return ("this request was replaced by a newer one" if state == "replaced" else
            "this request has expired; run the command on the machine again")


async def sweep_requests(app) -> None:
    state = app.state
    collectors = getattr(state, "coding_live_store", None)
    if collectors is not None and collectors._db is not None:
        for owner, decision_id in await collectors.expire_requests(live_store._clock()):
            await end_card(state, decision_id)
            await announce(state, owner, CHANGED, "")
    pairs = getattr(state, "device_pair_requests", None)
    if pairs is None or pairs._db is None:
        return
    for decision_id in await pairs.ran_out():
        await end_card(state, decision_id)
    open_now = await pairs.count_pending() > 0
    if open_now or getattr(state, "pair_sweep_open", True):
        from tinyagentos.device_pairing_qr import retire_notifications  # imports this module

        for owner in await pairs.dialog_users():
            await retire_notifications(state, owner)
    state.pair_sweep_open = open_now


async def request_sweep_loop(app) -> None:
    while True:
        await asyncio.sleep(_EVERY)
        try:
            await sweep_requests(app)
        except Exception:
            logger.warning("request sweep failed", exc_info=True)
