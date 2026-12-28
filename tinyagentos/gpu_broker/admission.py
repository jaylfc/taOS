"""Admission: pick the card a queued job runs on, or say why it cannot.

Placement (model -> engine -> app) is intersected with the cards present. An
empty answer is final: the job gets a 'blocked' event with the reason and fails
at once. A non-empty answer whose cards are all in use makes the job wait in
status 'blocked' (with the reason) until a card frees up, the placement changes
or the job is cancelled. A waiting job holds no worker, so it never blocks the
jobs behind it.
"""
from __future__ import annotations

import asyncio

from tinyagentos.gpu_broker.card_source import read_cards
from tinyagentos.gpu_broker.placement_resolve import PlacementRefused, resolve
from tinyagentos.gpu_broker.queue_view import standing


class Cancelled(Exception):
    """The job was cancelled while it waited."""


def _fixed_card(comfy) -> str | None:
    """The card an engine's server starts on: its configured gpu, a hard constraint.

    Applies to resident engines (no ctl) and comfy-ctl managed engines alike: the
    server only ever starts on the card the engine was configured for, so placement
    is intersected with it and a placement that excludes it fails with a plain reason.
    """
    return comfy.spec.gpu


def _job_app(b, job) -> str:
    """The app subject for placement resolution (explicit job app, else the engine id)."""
    return job.get("app") or job.get("engine") or b.image_engine


async def _candidates(b, comfy, job, devs, checkpoints, fetch_checkpoints=None):
    """(devices, model, checkpoints) for the first model placement lets run, else the refusal."""
    need = await comfy.memory_needed(job)
    kw = dict(engine=comfy.name, app=_job_app(b, job), fixed_card=_fixed_card(comfy), need_mb=need,
              label=b.label_for(comfy.name))
    base = await resolve(b.placement, devs, **kw)
    if not base.devices:
        return base, None, checkpoints
    if checkpoints is None and fetch_checkpoints is not None:
        checkpoints = await fetch_checkpoints()
    if checkpoints is None:  # managed server not started yet: models are filtered once it lists them
        return base, None, None
    first = None
    for ck in checkpoints:
        res = await resolve(b.placement, devs, model=ck, **kw)
        if res.devices:
            return res, ck, checkpoints
        first = first or res
    return first, None, checkpoints


async def choose_checkpoint(b, job, comfy, dev, checkpoints) -> str:
    """After a managed server lists its models: the first one placement allows on *dev*."""
    need, why = await comfy.memory_needed(job), None
    for ck in checkpoints:
        res = await resolve(b.placement, [dev], engine=comfy.name, app=_job_app(b, job),
                            model=ck, need_mb=need, fixed_card=_fixed_card(comfy),
                            label=b.label_for(comfy.name))
        if res.devices:
            return ck
        why = why or res.reason
    raise PlacementRefused(why or f"no image model installed in {b.label_for(comfy.name)}")


async def _wait_blocked(b, job_id: str, reading, said: str | None, woke) -> str:
    """Mark the job blocked with the reading's reason (once per cause) and wait for a wake or the poll."""
    if reading.wait_key != said:
        await b._status(job_id, "blocked")
        await b._event(job_id, "blocked", {"reason": reading.reason, "fatal": False,
                                           "engine": b.image_engine, "source": reading.source})
    try:
        await asyncio.wait_for(woke.wait(), timeout=b.t.blocked_poll_s)
    except asyncio.TimeoutError:
        pass
    return reading.wait_key


async def admit(b, job, comfy, checkpoints, fetch_checkpoints=None):
    """Block until a card is free for the job; returns (device, blockers, model) with the card locked."""
    job_id, said = job["id"], None
    while True:
        woke = b.wake_event()  # taken before reading placement, so a change during the read is not lost
        if (await b.store.get_job(job_id))["status"] == "cancelled":
            raise Cancelled
        reading = await read_cards(b)
        if reading.devices is None and reading.fatal:
            raise PlacementRefused(reading.reason)
        if reading.devices is None:  # a worker's cards are unknown right now: wait, naming it and the age
            said = await _wait_blocked(b, job_id, reading, said, woke)
            continue
        devs = reading.devices
        res, model, checkpoints = await _candidates(b, comfy, job, devs, checkpoints, fetch_checkpoints)
        if not res.devices:
            await b._event(job_id, "blocked", {"reason": res.reason, "fatal": True})
            raise PlacementRefused(res.reason)
        # -- booking-aware device filtering --
        # Check each candidate device for overlapping bookings
        from tinyagentos.gpu_broker.queue_store import QueueStore
        now = time.time()
        device_bookings = {}
        for d in res.devices:
            dev_bookings = await b.store.list_bookings(status="active", device=d.uuid)
            device_bookings[d.uuid] = dev_bookings
        # Estimate job hold time from its size; fall back to a default
        job_size = job.get("size", "").lower()
        if "512x512" in job_size or "1024x1024" in job_size:
            hold_s = 300.0  # ~5 minute estimate for typical image jobs
        else:
            hold_s = 600.0  # default 10 minute estimate
        # Filter devices with overlapping bookings
        available_devs = []
        for d in res.devices:
            dev_has_overlap = False
            for bk in device_bookings.get(d.uuid, []):
                bk_start, bk_end = bk["start"], bk["end"]
                # Job overlaps if its estimated window [now, now+hold_s) overlaps booking
                if now < bk_end and now + hold_s > bk_start:
                    dev_has_overlap = True
                    break
            if not dev_has_overlap:
                available_devs.append(d)
        if not available_devs:
            await b._event(job_id, "blocked", {"reason": "all candidate devices have overlapping bookings",
                                                 "fatal": True})
            raise PlacementRefused("all candidate devices have overlapping bookings")
        res.devices = available_devs
        # ---------------------------------------
        first_look = job_id not in b.ledger.wanting
        b.ledger.wanting[job_id] = [d.uuid for d in res.devices]
        if first_look:
            b.notify_placement_changed()  # jobs ranked below this one re-check what it now waits for
        ahead, me = await standing(b, job_id)
        # a card is ours only if it is free AND no job ranked ahead of us is waiting for it
        free = [d for d in res.devices if not b.lock_for(d.uuid).locked()]
        mine = [d for d in free if ahead is not None and d.uuid not in ahead]
        if mine:
            blockers = {d.uuid: b.blockers_for(d, comfy) for d in mine}
            dev = ([d for d in mine if not blockers[d.uuid]] or mine)[0]
            await b.lock_for(dev.uuid).acquire()
            if not await b.store.claim_job(job_id):  # cancelled between the check and the claim
                b.lock_for(dev.uuid).release()
                raise Cancelled
            return dev, blockers[dev.uuid], model
        if free:
            reason = "waiting for a task ahead of it in the line"
        else:
            reason = f"waiting for {', '.join(d.name for d in res.devices)}, in use by another job"
        if reason != said:
            said = reason
            await b._status(job_id, "blocked")
            order_in = {"band": me.band, "aged": me.aged, "position": me.position} if me else {}
            await b._event(job_id, "blocked", {"reason": reason, "fatal": False, "engine": comfy.name,
                                                **order_in})
        try:
            await asyncio.wait_for(woke.wait(), timeout=b.t.blocked_poll_s)
        except asyncio.TimeoutError:
            pass
