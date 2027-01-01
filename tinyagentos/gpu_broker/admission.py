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
import time

from tinyagentos.gpu_broker.card_source import read_cards
from tinyagentos.gpu_broker.placement_resolve import PlacementRefused, resolve
from tinyagentos.gpu_broker.queue_view import standing


class Cancelled(Exception):
    """The job was cancelled while it waited."""


def _card_lease(b, d):
    """The lease on a card, or None (``b.card_lease`` is None when no manager is wired)."""
    if b.card_lease is None:
        return None
    try:
        return b.card_lease(d.uuid)
    except Exception:  # noqa: BLE001 - a broken lease lookup never admits or refuses
        return None


def _reserved_until(lease) -> str:
    """When a lease ends, for the blocked reason (no caller name is shown)."""
    if lease is None or not getattr(lease, "expires_at", None):
        return ""
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(lease.expires_at))


def _busy(b, res):
    """(free devices, reason). A card is busy if a job holds its lock or a lease reserves it."""
    leased = {d.uuid: _card_lease(b, d) for d in res.devices}
    free = [d for d in res.devices
            if not b.lock_for(d.uuid).locked() and leased[d.uuid] is None]
    if free:
        return free, None
    for d in res.devices:
        lease = leased[d.uuid]
        if lease is not None:
            return free, f"waiting for {d.name}, reserved until {_reserved_until(lease)}"
    return free, f"waiting for {', '.join(d.name for d in res.devices)}, in use by another job"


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
        first_look = job_id not in b.ledger.wanting
        b.ledger.wanting[job_id] = [d.uuid for d in res.devices]
        if first_look:
            b.notify_placement_changed()  # jobs ranked below this one re-check what it now waits for
        ahead, me = await standing(b, job_id)
        # a card is ours only if it is free AND no job ranked ahead of us is waiting for it
        free, lease_reason = _busy(b, res)
        mine = [d for d in free if ahead is not None and d.uuid not in ahead]
        if mine:
            blockers = {d.uuid: b.blockers_for(d, comfy) for d in mine}
            dev = ([d for d in mine if not blockers[d.uuid]] or mine)[0]
            await b.lock_for(dev.uuid).acquire()
            # Re-check the lease UNDER the card lock: a claim stores its lease
            # under this same lock, so a lease that appeared since the free-check
            # means a claim beat us to the card. Release and re-loop; the next
            # pass re-reads the cards and either takes another free card or waits
            # (tsk-4orsmy). Never fall through to the grant with the lock released.
            if _card_lease(b, dev) is not None:
                b.lock_for(dev.uuid).release()
                continue
            if not await b.store.claim_job(job_id):  # cancelled between the check and the claim
                b.lock_for(dev.uuid).release()
                raise Cancelled
            return dev, blockers[dev.uuid], model
        if free:
            reason = "waiting for a task ahead of it in the line"
        elif lease_reason:
            reason = lease_reason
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
