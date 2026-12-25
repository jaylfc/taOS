"""Answers that a model gave in a coding session, as its collector reports them:
the model's name and the time, nothing of what was asked or written."""
from __future__ import annotations

import logging
import time
from collections import Counter, OrderedDict

from tinyagentos.activity.feed import EXCHANGE
from tinyagentos.activity.models import PREFIX
from tinyagentos.activity.model_switches import note_use
from tinyagentos.coding_live.agent_sessions import sessions_with_agents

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
    seen: OrderedDict[str, Counter] | None = getattr(state, "activity_answers", None)
    if seen is None:
        seen = state.activity_answers = OrderedDict()
    ids = await state.coding_live_store.session_ids(who["collector_id"])
    now = time.time()
    # The link is read once per call and only when there is something new.
    linked: dict[str, list[str]] = {}
    for row in rows:
        session = ids.get(row.key)
        if session is None:
            continue
        window = Counter(row.answers)
        before = seen.get(session)
        fresh = window - before if before is not None else Counter(
            {one: n for one, n in window.items() if one[1] > now - _NEWS})
        if fresh:
            if not linked:
                linked = {r["id"]: list(r["agents"]) for r in
                          await sessions_with_agents(state, who["user_id"])}
            for (model, at), times in sorted(fresh.items(), key=lambda a: a[0][1]):
                agents = linked.get(session) or []
                for _ in range(times):
                    # The clock of another machine: never later than now, never long ago.
                    feed.record(EXCHANGE, f"session:{session}", PREFIX + model,
                                at=min(max(at, now - 10), now), owner=who["user_id"])
                # Every agent this session belongs to is told the model; a session
                # with none of them still notes it, with no canonical id, so its
                # orb can be switched off too.
                for agent in agents or [""]:
                    # Never a clock from another machine: a stale or future
                    # answer must not defeat the one-write-per-minute cap or
                    # park the use outside the 30-day window.
                    at = min(max(at, now - _NEWS), now)
                    await note_use(state, who["user_id"], agent, model, at)
        seen[session] = window
        seen.move_to_end(session)
    while len(seen) > _MOST:
        seen.popitem(last=False)
