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
    used: dict[tuple[str, str], float] = {}  # (session, model): its newest answer
    for row in rows:
        session = ids.get(row.key)
        if session is None:
            continue
        # What the last window did not hold is new, whatever its time says: a
        # helper reports late, and a machine's clock can be behind.
        window = Counter(row.answers)
        before = seen.get(session)
        fresh = window - before if before is not None else Counter(
            {one: n for one, n in window.items() if one[1] > now - _NEWS})
        # An answer from before the first report is no news, but it is a use. Its
        # stored time keeps the order of the answers: the clamp to now-_NEWS would
        # tie every old answer to the same moment and uses() would pick by chance,
        # so each use is walked newest to oldest and given a time at least 0.001 s
        # before the one before it, never later than now. A model answered several
        # times keeps its FIRST (newest) time, so an older answer of the same model
        # never overwrites a newer one (16881).
        previous = now + 0.001
        for model, at in sorted(window if before is None else fresh,
                                key=lambda a: a[1], reverse=True):
            floor = now - _NEWS if before is None else at
            stored = min(max(at, floor), previous - 0.001, now)
            used.setdefault((session, model), stored)
            previous = used[(session, model)]
        for (model, at), times in sorted(fresh.items(), key=lambda a: a[0][1]):
            for _ in range(times):
                # The clock of another machine: never later than now, never long ago.
                feed.record(EXCHANGE, f"session:{session}", PREFIX + model,
                            at=min(max(at, now - 10), now), owner=who["user_id"])
        seen[session] = window
        seen.move_to_end(session)
    while len(seen) > _MOST:
        seen.popitem(last=False)
    if not used:
        return
    linked = {s["id"]: s["agents"] for s in await sessions_with_agents(state, who["user_id"])}
    for (session, model), at in used.items():
        # Under every agent of the session; one without any is still noted, so
        # that its model can be switched off too.
        for agent in linked.get(session) or [""]:
            await note_use(state, who["user_id"], agent, model, at, route="session")
