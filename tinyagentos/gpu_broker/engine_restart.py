"""Restart an engine through its engine-ctl: it reloads where it already runs (no card is passed).

Only the engine's own ctl does it (never a service manager, never around the ctl),
and every call carries a holder (a holder-less call is an override on comfy-ctl).
The engine's cards are held for the restart (their queue locks), so the queue
waits behind it and no job runs on a half-restarted engine; a job that already
holds a card or the engine makes the restart a refusal with a plain reason, and so
does a holder this controller has no record of (it is never overridden).

- An engine whose url is its ctl (a resident engine): unload, then load, then
  wait for ready. A load that fails after the unload is reported loudly.
- An engine whose server a ctl starts per job (``ctl_url``): it only exists
  inside a job's swap window, so a restart stops a server left running and never
  starts one; the next job starts it on a card its placement allows.

A 409 from the ctl while it reads ``loading`` or ``unloading`` means "busy, wait":
the call is retried until ``ready_timeout_s``. Any other 409 is the caller's 409.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid

from tinyagentos.gpu_broker.adapters import EngineError
from tinyagentos.gpu_broker.card_source import read_cards
from tinyagentos.gpu_broker.comfy_ctl_client import CtlError
from tinyagentos.gpu_broker.registry import lifecycle_ctl, restart_support

logger = logging.getLogger(__name__)

BUSY_STATES = ("loading", "unloading")
_FINISHED = ("done", "failed", "cancelled")


class RestartRefused(RuntimeError):
    """The restart cannot happen now (or ever, for this engine); the message says why."""


class RestartFailed(RuntimeError):
    """The ctl failed part-way; the message says what state the engine was left in."""


def _on_card(dev, token: str) -> bool:
    return dev.uuid == token or str(dev.index) == token


async def _holder(broker, holder: str | None) -> str:
    """Who holds the engine: "none", "active" (a job of this queue still running), "finished" (a job
    of this queue that ended and left its hold) or "foreign" (a holder this controller has no record
    of: another controller or a hand call). Only "none" and "finished" may be taken over."""
    if not holder:
        return "none"
    job = await broker.store.get_job(holder)
    if job is None:
        return "foreign"
    return "finished" if job["status"] in _FINISHED else "active"


async def _refuse_held(broker, holder: str | None, label: str) -> str:
    who = await _holder(broker, holder)
    if who == "active":
        raise RestartRefused(f"{label} is in use by job {holder}; restart it when that job finishes")
    if who == "foreign":
        raise RestartRefused(f"{label} is held by {holder}, which this controller did not start; "
                             "restart it where that hold was taken, or wait for it to end")
    return who


async def _call(op, status, label: str, timeout_s: float, poll_s: float):
    """One ctl call. A 409 while the ctl is loading or unloading waits and retries; any other 409 refuses."""
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            return await op()
        except (EngineError, CtlError) as exc:
            if exc.status != 409:
                raise
            state = (await status()).get("state")
            if state not in BUSY_STATES:
                raise RestartRefused(f"{label} refused the restart: {exc}") from exc
            if time.monotonic() >= deadline:
                raise RestartRefused(f"{label} was still {state} after {timeout_s:.0f} s; try again later") from exc
            await asyncio.sleep(poll_s)


async def restart_engine(broker, name: str) -> dict:
    """Restart engine *name*. KeyError for an unknown engine; RestartRefused / RestartFailed otherwise."""
    adapter = broker.adapters[name]
    supported, why = restart_support(adapter.spec)
    if not supported:
        raise RestartRefused(why)
    label = broker.label_for(name)
    reading = await read_cards(broker)
    if reading.devices is None:
        raise RestartRefused(f"cannot restart {label} now: {reading.reason}")
    resident = lifecycle_ctl(adapter.spec) == "self"
    # a resident engine lives on its own card; a per-job server may start on any card placement allows
    cards = [d for d in reading.devices if _on_card(d, adapter.spec.gpu)] if resident else list(reading.devices)
    if not cards and resident:
        raise RestartRefused(f"{label} runs on card {adapter.spec.gpu}, which is not present")
    if not cards:
        raise RestartRefused(f"no graphics card is present for {label}")
    _state, job = broker.ledger.engines.get(name, (None, None))
    if await _holder(broker, job) == "active":  # read before the lock check: nothing is awaited after it
        raise RestartRefused(f"{label} is in use by job {job}; restart it when that job finishes")
    busy = [d.name for d in cards if broker.lock_for(d.uuid).locked()]
    if busy:
        raise RestartRefused(f"a job is using {', '.join(busy)}; restart {label} when it finishes")
    # No await between the check and the acquires, so no lock was taken since; each card is checked
    # again before its acquire (an acquire of a free lock returns without yielding) and only the
    # locks actually taken are given back, so a refusal or a cancellation never leaves one held.
    acquired = []
    try:
        for d in cards:
            lock = broker.lock_for(d.uuid)
            if lock.locked():
                raise RestartRefused(f"a job is using {d.name}; restart {label} when it finishes")
            await lock.acquire()
            acquired.append(lock)
        holder = f"restart-{uuid.uuid4().hex[:12]}"
        if resident:
            return await _restart_resident(broker, adapter, name, label, holder)
        return await _restart_managed(broker, adapter, name, label, holder)
    except (EngineError, CtlError) as exc:  # a status read the ctl did not answer
        raise RestartFailed(f"{label}'s engine-ctl did not answer: {exc}") from exc
    finally:
        for lock in acquired:
            lock.release()
        broker.notify_placement_changed()  # jobs that waited behind the restart try again


async def _restart_resident(broker, adapter, name: str, label: str, holder: str) -> dict:
    t = broker.t
    st = await adapter.status()
    stored = st.get("holder") if st.get("held") else None
    if st.get("held") and not stored:
        raise RestartRefused(f"{label} is held by a holder it does not name, which this controller did "
                             "not start; restart it where that hold was taken, or wait for it to end")
    await _refuse_held(broker, stored, label)  # only a finished job of this queue is taken over
    use = stored or holder  # strata-ctl refuses an unload or load by any holder but the one it holds for
    max_hold_s = int(t.ready_timeout_s + t.hold_margin_s)
    try:
        await _call(lambda: adapter.unload(holder=use, reason="restart", max_hold_s=max_hold_s),
                    adapter.status, label, t.ready_timeout_s, t.poll_s)
    except EngineError as exc:
        raise RestartFailed(f"{label} did not stop: {exc}") from exc
    except RestartRefused:
        raise  # refused before anything changed: the engine is as it was
    logger.info("gpu engine %s unloaded for a restart (holder %s)", name, use)
    broker.ledger.engine(name, "loading")
    try:
        await _call(lambda: adapter.load(holder=use), adapter.status, label, t.ready_timeout_s, t.poll_s)
        ready = await adapter.wait_ready(t.ready_timeout_s)
    except (EngineError, RestartRefused) as exc:
        broker.ledger.engine(name, "failed")
        logger.error("gpu engine %s stopped for a restart but did not start again: %s", name, exc)
        raise RestartFailed(f"{label} was stopped but did not start again: {exc}") from exc
    broker.ledger.engine(name, "ready" if ready else "loading")
    out = {"kind": "engine", "id": name, "label": label, "restarted": True, "ready": ready,
           "state": "ready" if ready else "loading", "note": None}
    if not ready:
        out["note"] = f"{label} was started again but was not ready after {t.ready_timeout_s:.0f} s"
    return out


async def _restart_managed(broker, adapter, name: str, label: str, holder: str) -> dict:
    t, ctl = broker.t, adapter.ctl
    base = {"kind": "engine", "id": name, "label": label, "ready": False, "state": "unloaded"}
    later = "it starts with its next job, on a card its placement allows"
    st = await ctl.status()
    if st.get("state") == "unloaded":
        return {**base, "restarted": False, "note": f"{label} is not running; {later}"}
    stored = st.get("holder")
    await _refuse_held(broker, stored, label)  # only a finished job of this queue is taken over
    try:  # a server left running holds the holder that started it; the ctl refuses any other
        await _call(lambda: ctl.unload(stored or holder), ctl.status, label, t.ready_timeout_s, t.poll_s)
    except CtlError as exc:
        broker.ledger.engine(name, "unknown")
        raise RestartFailed(f"{label} did not stop: {exc}") from exc
    broker.ledger.engine(name, None)
    logger.info("gpu engine %s stopped for a restart", name)
    return {**base, "restarted": True, "note": f"{label} was stopped; {later}"}
