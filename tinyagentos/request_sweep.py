"""Requests that run out unanswered take their card and notification with them,
whether or not any page is open. Also what an answer is refused with once its
request has ended."""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

from tinyagentos.coding_live import store as live_store
from tinyagentos.decision_events import _close_decision_notification, _publish_answer_event
from tinyagentos.device_removal import CHANGED, announce, finish_removed_people, user_delete_lock
from tinyagentos.session_orders.places import settle_all

logger = logging.getLogger(__name__)
_EVERY = 10  # seconds


async def end_card(app_state, decision_id: str, *, resume: bool = True) -> bool:
    """Take a pending Decision off every surface. Safe to repeat: with
    ``resume``, a card ended before but not cleared everywhere is cleared now.
    An answered card is left as it is. False when something of it could not be
    cleared and this has to run again."""
    store = getattr(app_state, "decision_store", None)
    if store is None or not decision_id:
        return True
    ended_now = await store.supersede_if_pending(decision_id)
    if not ended_now and not resume:
        return True
    card = await store.get(decision_id)
    if not ended_now and (card is None or card.get("status") != "superseded"):
        return True
    from tinyagentos.routes.decisions import _fanout_decision_state  # imports this module

    request = SimpleNamespace(app=SimpleNamespace(state=app_state))
    closed = await _close_decision_notification(request, card)
    await _publish_answer_event(request, card)
    sent = await _fanout_decision_state(request, card, "answered")
    return closed and sent


async def end_replaced_card(app_state, decision_id: str) -> None:
    """End the card of a replaced request; the sweep retries what fails."""
    try:
        if await end_card(app_state, decision_id):
            await app_state.coding_live_store.card_ended(decision_id)
    except Exception:
        logger.warning("could not end a replaced card, trying again later", exc_info=True)


async def apply_request_answer(app_state, decision: dict, value) -> None:
    """Give the request the answer its card got. Safe to repeat."""
    store = app_state.coding_live_store
    meta = decision.get("metadata") or {}
    owner = decision.get("user_id") or ""
    allow = value == "approve"
    machine, replaced = await store.answer_request(
        meta.get("collector_request_id", ""), owner, allow, live_store._clock())
    if machine and allow:
        for old in replaced:
            await end_replaced_card(app_state, old)
        await announce(app_state, owner, CHANGED, "")


_NOT_APPLIED = "Allow could not be applied in time. Run the command on the machine again."


async def _apply_stored_answers(app_state, collectors, now: float) -> set[str]:
    """A card can be answered while its request could not be told. Returns the
    requests that ran out and still need their note: they are not expired yet."""
    hold: set[str] = set()
    decisions = getattr(app_state, "decision_store", None)
    if decisions is None:
        return hold
    for request_id, _, decision_id, expires_at in await collectors.unanswered_requests():
        try:
            card = await decisions.get(decision_id) if decision_id else None
            if card is None or card.get("status") != "answered":
                continue
            value = (card.get("answer") or {}).get("value")
            if expires_at > now:
                await apply_request_answer(app_state, card, value)
            elif value == "approve" and all(
                    n.get("text") != _NOT_APPLIED for n in card.get("notes") or []):
                await decisions.add_note(decision_id, _NOT_APPLIED, "taOS")
        except Exception:
            if expires_at <= now:
                hold.add(request_id)
            logger.warning("could not apply a collector answer", exc_info=True)
    return hold


async def answered_requests(app_state, owner: str) -> list[str]:
    """*owner*'s requests whose card is answered and that have not been told.
    A card that cannot be read counts as answered: Remove takes it back too."""
    decisions = getattr(app_state, "decision_store", None)
    found = []
    for request_id, user, decision_id, _ in (
            await app_state.coding_live_store.unanswered_requests()):
        if user == owner and decision_id and decisions is not None:
            try:
                card = await decisions.get(decision_id)
            except Exception:
                logger.warning("could not read a collector card", exc_info=True)
                found.append(request_id)
                continue
            if card is not None and card.get("status") == "answered":
                found.append(request_id)
    return found


async def collector_refusal(app_state, decision: dict, value) -> str | None:
    """Why an Allow cannot be recorded, or None."""
    if value != "approve" or decision.get("status") == "answered":
        return None  # an answered card says so itself
    request_id = (decision.get("metadata") or {}).get("collector_request_id") or ""
    state = await app_state.coding_live_store.request_state(request_id, live_store._clock())
    if state not in ("expired", "replaced"):
        return None
    await end_card(app_state, decision.get("id"))
    return ("this request was replaced by a newer one or removed" if state == "replaced" else
            "this request has expired; run the command on the machine again")


async def _cards_of(app_state, request_id: str, decision_id: str) -> list[str]:
    """The request's card, also when it was never noted on the request."""
    store = getattr(app_state, "decision_store", None)
    if decision_id or store is None:
        return [decision_id]
    return [c["id"] for c in await store.find_by_metadata("collector_request_id", request_id)]


async def _note_lost_cards(app_state, collectors, now: float) -> None:
    """A replaced request can have a card that was never noted on it. Note it, so
    that it is ended like any other. One card per request: once it is there and
    not waiting, or cannot appear any more, the request is not looked at again."""
    decisions = getattr(app_state, "decision_store", None)
    if decisions is None:
        return
    if (settled := getattr(app_state, "collector_cards_settled", None)) is None:
        settled = app_state.collector_cards_settled = set()
    for request_id, expires_at in await collectors.replaced_without_card():
        if request_id in settled:
            continue
        try:
            cards = [await decisions.get(c)
                     for c in await _cards_of(app_state, request_id, "")]
            waiting = [c["id"] for c in cards if c and c.get("status") == "pending"]
            if waiting:
                await collectors.set_request_decision(request_id, waiting[0])
            elif cards or expires_at <= now:
                settled.add(request_id)
        except Exception:
            logger.warning("could not look for a collector card", exc_info=True)


async def _sweep_sessions(state) -> None:
    """Finish the removal of a person, and bring each place in step."""
    orders = getattr(state, "session_order_store", None)
    if orders is None or orders._db is None:
        return
    try:
        if await orders.people_leaving():
            async with user_delete_lock(state):
                await finish_removed_people(state.auth, orders)
    except Exception:
        logger.warning("could not finish removing a person", exc_info=True)
    try:
        await settle_all(state)
    except Exception:
        logger.warning("could not settle the places", exc_info=True)


async def sweep_requests(app) -> None:
    state = app.state
    await _sweep_sessions(state)
    collectors = getattr(state, "coding_live_store", None)
    if collectors is not None and collectors._db is not None:
        now = live_store._clock()
        hold = await _apply_stored_answers(state, collectors, now)
        await _note_lost_cards(state, collectors, now)
        for _, decision_id in await collectors.replaced_requests():
            await end_replaced_card(state, decision_id)
        for request_id, owner, decision_id in await collectors.due_requests(now):
            if request_id in hold:
                continue
            try:  # marked only once its card has ended, else it is tried again
                cards = await _cards_of(state, request_id, decision_id)
                if not all([await end_card(state, card_id) for card_id in cards]):
                    continue
                await collectors.expire_request(request_id, now)
                await announce(state, owner, CHANGED, "")
            except Exception:
                logger.warning("could not end a collector request", exc_info=True)
    pairs = getattr(state, "device_pair_requests", None)
    if pairs is None or pairs._db is None:
        return
    if (ended := getattr(state, "pair_cards_ended", None)) is None:
        ended = state.pair_cards_ended = set()  # so that each is ended once
    if (half := getattr(state, "pair_cards_half_ended", None)) is None:
        half = state.pair_cards_half_ended = set()  # failed, to be finished
    ran_out = [d for d in await pairs.ran_out() if d not in ended]
    for decision_id in ran_out:
        try:
            # Every old request is listed again after a restart: only what
            # failed here is taken up again once its card has ended.
            if await end_card(state, decision_id, resume=decision_id in half):
                ended.add(decision_id)
            else:
                half.add(decision_id)
        except Exception:
            half.add(decision_id)
            logger.warning("could not end a pairing card", exc_info=True)
    open_now = await pairs.count_pending() > 0
    if ran_out or open_now or getattr(state, "pair_sweep_open", True):
        from tinyagentos.device_pairing_qr import retire_notifications  # imports this module

        retired = [await retire_notifications(state, o) for o in await pairs.dialog_users()]
        state.pair_sweep_open = open_now or not all(retired)
    else:
        state.pair_sweep_open = open_now


async def request_sweep_loop(app) -> None:
    while True:
        await asyncio.sleep(_EVERY)
        try:
            await sweep_requests(app)
        except Exception:
            logger.warning("request sweep failed", exc_info=True)
