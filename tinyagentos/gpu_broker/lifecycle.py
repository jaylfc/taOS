"""ComfyUI server lifecycle inside the swap window, through comfy-ctl.

Measured on the RTX 3090: ComfyUI cannot start while Strata is loaded, and its
/free leaves ~386 MiB (the CUDA context) on the card; only stopping the server
returns it. So the broker starts the server after Strata is unloaded and stops
it, then checks the card is back at the pre-job baseline, before Strata reloads.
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


async def start_comfy(broker, job_id: str, comfy, dev, sw: SwapState) -> None:
    """Record the baseline, start the server, wait until it answers. Raises JobError-compatible RuntimeError."""
    from tinyagentos.gpu_broker.broker import JobError

    sw.dev_uuid, sw.baseline_mb = dev.uuid, await _used_mb(broker, dev.uuid, sw.after)
    await broker._event(job_id, "comfy_starting", {"baseline_mb": sw.baseline_mb})
    sw.comfy_started = True  # stop it in the give-back even if the start half-failed
    try:
        await comfy.ctl.load(job_id)
        ready = await comfy.ctl.wait_ready(broker.t.ready_timeout_s)
    except CtlError as exc:
        raise JobError(f"comfy-ctl load failed: {exc}") from exc
    if not ready:
        raise JobError(f"ComfyUI not ready {broker.t.ready_timeout_s:.0f}s after comfy-ctl load")
    await broker._event(job_id, "comfy_ready", {})


async def stop_comfy(broker, job_id: str, comfy, sw: SwapState) -> str | None:
    """Optional /free, stop the server, confirm the card is back at baseline. Returns an error note or None."""
    if not sw.comfy_started:
        return None
    try:  # cheap and optional: the stop below is what returns the card
        fr = await comfy.free(broker.t.free_timeout_s)
        await broker._event(job_id, "freeing", {"confirmed": fr.confirmed})
    except Exception as exc:  # noqa: BLE001 - recorded; the server is stopped next regardless
        await broker._event(job_id, "free_skipped", {"error": str(exc)})
    await broker._event(job_id, "comfy_stopping", {})
    try:
        await comfy.ctl.unload(job_id)
    except CtlError as exc:
        await broker._event(job_id, "comfy_stop_failed", {"error": str(exc)})
        return f"comfy-ctl unload failed: {exc}; reloading Strata anyway"
    await broker._event(job_id, "comfy_stopped", {})
    return await _check_baseline(broker, job_id, sw)


async def _check_baseline(broker, job_id: str, sw: SwapState) -> str | None:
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
        return f"card not confirmed back at baseline after ComfyUI stopped: {why}; reloading Strata anyway"
    return (f"card did not return to baseline after ComfyUI stopped "
            f"({used} MiB used, baseline {sw.baseline_mb} MiB); reloading Strata anyway")
