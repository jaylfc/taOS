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
from tinyagentos.gpu_broker.placement_resolve import PlacementRefused, engine_label, resolve


class Cancelled(Exception):
    """The job was cancelled while it waited."""


def _fixed_card(comfy) -> str | None:
    """The card an engine without a lifecycle controller is stuck on."""
    return comfy.spec.gpu if comfy.ctl is None else None


def _job_app(b, job) -> str:
    """The app subject for placement resolution (explicit job app, else the engine id)."""
    return job.get("app") or b.image_engine


async def _candidates(b, comfy, job, devs, checkpoints, fetch_checkpoints=None):
    """(devices, model, checkpoints) for the first model placement lets run, else the refusal."""
    need = await comfy.memory_needed(job)
    kw = dict(engine=b.image_engine, app=_job_app(b, job), fixed_card=_fixed_card(comfy), need_mb=need)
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
        res = await resolve(b.placement, [dev], engine=b.image_engine, app=_job_app(b, job),
                            model=ck, need_mb=need, fixed_card=_fixed_card(comfy))
        if res.devices:
            return ck
        why = why or res.reason
    raise PlacementRefused(why or "no image model installed in ComfyUI")


async def _wait_blocked(b, job_id: str, reading, said: str | None, woke) -> str:
    """Mark the job blocked with the reading's reason (once per cause) and wait for a wake or the poll."""
    if reading.wait_key != said:
        await b._status(job_id, "blocked")
        await b._event(job_id, "blocked", {"reason": reading.reason, "fatal": False,
                                           "engine": engine_label(b.image_engine), "source": reading.source})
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
        free = [d for d in res.devices if not b.lock_for(d.uuid).locked()]
        if free:
            blockers = {d.uuid: b.blockers_for(d, comfy) for d in free}
            dev = ([d for d in free if not blockers[d.uuid]] or free)[0]
            await b.lock_for(dev.uuid).acquire()
            if not await b.store.claim_job(job_id):  # cancelled between the check and the claim
                b.lock_for(dev.uuid).release()
                raise Cancelled
            return dev, blockers[dev.uuid], model
        reason = f"waiting for {', '.join(d.name for d in res.devices)}, in use by another job"
        if reason != said:
            said = reason
            await b._status(job_id, "blocked")
            await b._event(job_id, "blocked", {"reason": reason, "fatal": False,
                                               "engine": engine_label(b.image_engine)})
        try:
            await asyncio.wait_for(woke.wait(), timeout=b.t.blocked_poll_s)
        except asyncio.TimeoutError:
            pass
