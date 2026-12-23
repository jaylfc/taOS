"""Answers that a model gave in a coding session, as its collector reports them:
the model's name and the time, nothing of what was asked or written."""
from __future__ import annotations

import logging
import time
from collections import OrderedDict

from tinyagentos.activity.feed import EXCHANGE
from tinyagentos.activity.models import PREFIX

logger = logging.getLogger(__name__)

_NEWS = 20.0  # seconds: in the first list of a session, older ones are no news
_MOST = 1000


async def record_answers(state, who: dict, message) -> None:
    """After the list was accepted: a fault here must not have it sent again."""
    try:
        await _record(state, who, message)
    except Exception as exc:  # noqa: BLE001
        logger.warning("activity: the answers of a session were not recorded (%s)", type(exc).__name__)


async def _record(state, who: dict, message) -> None:
    rows = [r for r in message.sessions if r.answers]
    feed = getattr(state, "activity_feed", None)
    if not rows or feed is None:
        return
    seen: OrderedDict[str, float] | None = getattr(state, "activity_answers", None)
    if seen is None:
        seen = state.activity_answers = OrderedDict()
    ids = await state.coding_live_store.session_ids(who["collector_id"])
    now = time.time()
    for row in rows:
        session = ids.get(row.key)
        if session is None:
            continue
        last = seen.get(session, now - _NEWS)
        for model, at in row.answers:
            if at > last:
                # The clock of another machine: never later than now, never long ago.
                feed.record(EXCHANGE, f"session:{session}", PREFIX + model,
                            at=min(max(at, now - 10), now), owner=who["user_id"])
        seen[session] = max(last, row.answers[-1][1])
        seen.move_to_end(session)
    while len(seen) > _MOST:
        seen.popitem(last=False)
