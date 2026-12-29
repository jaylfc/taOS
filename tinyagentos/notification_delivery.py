"""Delivery decisions for NotificationStore.add() (#206).

add() reads Do Not Disturb twice: once before the row is committed (the
fallback answer) and once more after the awaited webhook, just before the
live fan-out. Both reads live here so the store file keeps its size
baseline and the "why" of each read sits with the code that needs it.
"""

from __future__ import annotations

import logging
from typing import Protocol

logger = logging.getLogger(__name__)


class _DndReader(Protocol):
    """The slice of NotificationStore this module needs."""

    async def dnd_active(self, user_id: str) -> bool: ...


async def initial_delivery_decision(
    store: _DndReader, pref: dict, user_id: str | None
) -> bool:
    """Whether live fan-out may run for a row about to be inserted.

    Style "none" and an active Do Not Disturb window both mean: stored
    (the row still lands in the Notification Centre) but no live fan-out
    -- no toast, no web-push (#206). This first read is the fallback
    answer used when the post-webhook re-read fails.
    """
    return pref["style"] != "none" and not (
        user_id and await store.dnd_active(user_id)
    )


async def refresh_delivery_decision(
    store: _DndReader,
    pref: dict,
    user_id: str | None,
    deliver_initial: bool,
) -> bool:
    """Re-read Do Not Disturb after the awaited webhook, before the fan-out.

    A window that opened during the webhook round-trip must still suppress
    the toast and web-push. The row is already committed at this point, so
    this read must never raise out of add(); on failure it is logged and
    the first (pre-insert) answer stands.
    """
    if not user_id:
        return deliver_initial
    try:
        return pref["style"] != "none" and not await store.dnd_active(user_id)
    except Exception:
        logger.warning(
            "NotificationStore: post-commit DND re-read failed; "
            "using the pre-insert delivery decision",
            exc_info=True,
        )
        return deliver_initial