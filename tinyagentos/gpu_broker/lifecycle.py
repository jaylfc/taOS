"""Image engine server lifecycle inside the swap window, through its engine-ctl sidecar.

Measured on our test card: the image server cannot start while a large chat
engine is loaded, and its /free leaves a few hundred MiB (the CUDA context) on
the card; only stopping the server returns it. So the broker starts the server
after the exclusive engine is unloaded and stops it, then checks the card is
back at the pre-job baseline, before the exclusive engine reloads.

Events are generic: ``engine_starting``, ``engine_ready``, ``engine_stopping``,
``engine_stopped``, ``engine_stop_failed``, each with ``detail.engine`` and
``detail.label`` (the registry's display label). They replace the earlier
``comfy_*`` names, which the taOStask app still accepts as aliases.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass

from tinyagentos.gpu_broker.card_source import read_card, unknown_reason
from tinyagentos.gpu_broker.comfy_ctl_client import CtlError

logger = logging.getLogger(__name__)


@dataclass
class SwapState:
    comfy_started: bool = False
    baseline_mb: int | None = None
    dev_uuid: str | None = None
    after: float | None = None  # when the card was cleared for the job: the baseline is read after it


async def _used_mb(broker, dev_uuid: str, since: float | None = None) -> int | None:
    """The card's used MiB; None when unknown or (with *since*) sampled before that time."""
    d = await read_card(broker, dev_uuid, since)
    return d.used_mb if d is not None else None


async def start_comfy(broker, job_id: str, comfy, dev, sw: SwapState, timings=None) -> None:
    """Record the baseline, start the server, wait until it answers. Raises JobError-compatible RuntimeError."""
    from tinyagentos.gpu_broker.broker import JobError

    sw.dev_uuid, sw.baseline_mb = dev.uuid, await _used_mb(broker, dev.uuid, sw.after)
    label = broker.label_for(comfy.name)
    broker.ledger.engine(comfy.name, "loading", job_id)
    await broker._event(job_id, "engine_starting", {"engine": comfy.name, "baseline_mb": sw.baseline_mb,
                                                    "reserved_mb": broker.ledger.reserved.get(dev.uuid, 0)})
    sw.comfy_started = True  # stop it in the give-back even if the start half-failed
    try:
        t0 = time.monotonic()
        await comfy.ctl.load(job_id)
        if timings is not None:
            timings.load_ms = (time.monotonic() - t0) * 1000.0
        t0 = time.monotonic()
        ready = await comfy.ctl.wait_ready(broker.t.ready_timeout_s)
        if timings is not None:
            timings.ready_ms = (time.monotonic() - t0) * 1000.0
    except CtlError as exc:
        raise JobError(f"{label} start failed: {exc}") from exc
    if not ready:
        raise JobError(f"{label} not ready {broker.t.ready_timeout_s:.0f}s after it was started")
    broker.ledger.engine(comfy.name, "ready", job_id)
    await broker._event(job_id, "engine_ready", {"engine": comfy.name})


async def stop_comfy(broker, job_id: str, comfy, sw: SwapState, timings=None) -> str | None:
    """Optional /free, stop the server, confirm the card is back at baseline. Returns an error note or None."""
    if not sw.comfy_started:
        return None
    try:  # cheap and optional: the stop below is what returns the card
        t0 = time.monotonic()
        fr = await comfy.free(broker.t.free_timeout_s)
        if timings is not None:
            timings.free_start = t0
            timings.free_end = time.monotonic()
        await broker._event(job_id, "freeing", {"confirmed": fr.confirmed})
    except Exception as exc:  # noqa: BLE001 - recorded; the server is stopped next regardless
        await broker._event(job_id, "free_skipped", {"error": str(exc)})
    label = broker.label_for(comfy.name)
    await broker._event(job_id, "engine_stopping", {"engine": comfy.name})
    try:
        await comfy.ctl.unload(job_id)
    except CtlError as exc:
        broker.ledger.engine(comfy.name, "unknown")
        await broker._event(job_id, "engine_stop_failed", {"engine": comfy.name, "error": str(exc)})
        return f"{label} stop failed: {exc}; reloading the resident engine anyway"
    broker.ledger.engine(comfy.name, None)
    await broker._event(job_id, "engine_stopped", {"engine": comfy.name})
    return await _check_baseline(broker, job_id, sw, label)


async def _check_baseline(broker, job_id: str, sw: SwapState, label: str) -> str | None:
    if sw.baseline_mb is None:
        await broker._event(job_id, "vram_baseline_unknown", {})
        return None
    limit = sw.baseline_mb + broker.t.baseline_margin_mb
    loop = asyncio.get_running_loop()
    end, used = loop.time() + broker.t.vram_timeout_s, None
    since = time.time()  # the server is stopped: only a later sample can show the card returned
    while True:
        used = await _used_mb(broker, sw.dev_uuid, since)
        if used is not None and used <= limit:
            await broker._event(job_id, "vram_returned", {"used_mb": used, "baseline_mb": sw.baseline_mb})
            return None
        if loop.time() >= end:
            break
        await asyncio.sleep(broker.t.poll_s)
    await broker._event(job_id, "vram_not_returned", {"used_mb": used, "baseline_mb": sw.baseline_mb})
    why = await unknown_reason(broker, since) if used is None else None
    if why:  # no reading after the stop: say whose, never "None MiB used"
        return (f"card not confirmed back at baseline after {label} stopped: {why}; "
                "reloading the resident engine anyway")
    return (f"card did not return to baseline after {label} stopped "
            f"({used} MiB used, baseline {sw.baseline_mb} MiB); reloading the resident engine anyway")
