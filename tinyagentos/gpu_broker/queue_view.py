"""The waiting line as people and the broker see it: run order, positions, aging.

``placed`` sorts the waiting jobs with ``bands.order`` using the live queue
config and the cards each job waits for. ``standing`` is the admission gate's
question: which cards are wanted by live jobs ranked ahead of this one. It also
writes the aging decisions as events, once per change.
"""
from __future__ import annotations

import time

from tinyagentos.gpu_broker import queue_config
from tinyagentos.gpu_broker.bands import Placed, order, stored_band


async def config(broker):
    if broker.qcfg is None:
        await queue_config.load(broker)
    return broker.qcfg


async def placed(broker) -> list[tuple[dict, Placed]]:
    cfg = await config(broker)
    lanes = {jid: cards[0] for jid, cards in broker.ledger.wanting.items() if cards}
    return order(await broker.store.waiting_jobs(), time.time(), cfg, lanes)


async def standing(broker, job_id: str) -> tuple[set[str] | None, Placed | None]:
    """(cards wanted by live jobs ranked ahead, this job's place). None for the cards means a job
    ranked ahead has not looked at the cards yet, so this one waits for it to look first."""
    ahead: set[str] | None = set()
    me = None
    for job, p in await placed(broker):
        if job["id"] == job_id:
            me = p
            break
        if job["id"] not in broker.live:
            continue  # a row no worker is admitting (left from before a restart) holds nobody back
        cards = broker.ledger.wanting.get(job["id"])
        if cards is None:
            ahead = None
        elif ahead is not None:
            ahead.update(cards)
    if me is not None:
        await _note_aging(broker, job, me)
    return ahead, me


async def _note_aging(broker, job: dict, me: Placed) -> None:
    """One ``aged`` event per band step (the first measured from the job's own band), one for max wait."""
    job_id = job["id"]
    seen = broker.ledger.aging.get(job_id, (stored_band(job), False))
    if me.band < seen[0]:
        await broker._event(job_id, "aged", {"from_band": seen[0], "band": me.band})
    if me.overdue and not seen[1]:
        await broker._event(job_id, "max_wait_passed", {"band": me.band})
    broker.ledger.aging[job_id] = (me.band, me.overdue)
