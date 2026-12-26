"""The GPU broker: queue image jobs, make room on the card, run, give the card back.

For an image job the broker asks placement which cards are allowed, picks one,
unloads any exclusive engine on it through its adapter (holder = the job id,
renewed while the job runs), confirms the card has room, runs the job on the
image engine, frees it (confirmed), reloads what it unloaded and waits for
ready before releasing the card. Each step is an event row with per-GPU samples.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path

from tinyagentos.gpu_broker.adapters import EngineError
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.cluster.worker_protocol import WORKER_HEARTBEAT_INTERVAL_S
from tinyagentos.gpu_broker.admission import Cancelled, admit, choose_checkpoint
from tinyagentos.gpu_broker.bands import default_band
from tinyagentos.gpu_broker.card_source import read_card, read_cards, unknown_reason
from tinyagentos.gpu_broker.generic_engine import (GENERIC_ENGINES, GenericServerError,
                                                   GenericServerEngine, launch_default)
from tinyagentos.gpu_broker.hub import EventHub
from tinyagentos.gpu_broker.ledger import DeviceLedger
from tinyagentos.gpu_broker.lifecycle import SwapState, start_comfy, stop_comfy
from tinyagentos.gpu_broker.placement_resolve import PlacementRefused
from tinyagentos.gpu_broker.workflow import default_txt2img

logger = logging.getLogger(__name__)


class JobError(RuntimeError):
    pass


@dataclass
class BrokerTimings:
    poll_s: float = 2.0
    ready_timeout_s: float = 180.0
    free_timeout_s: float = 30.0
    vram_timeout_s: float = 60.0
    hold_margin_s: float = 300.0
    renew_every_s: float = 60.0
    blocked_poll_s: float = 5.0  # how often a waiting job re-reads placement and the cards when nothing woke it
    baseline_margin_mb: int = 256  # how far above the pre-job reading the card may sit once the image engine stopped
    # engines on a cluster worker: a card sample older than this reads as unknown
    worker_sample_max_age_s: float = 3 * WORKER_HEARTBEAT_INTERVAL_S


def _matches(dev, token: str) -> bool:
    return dev.uuid == token or str(dev.index) == token


class GpuBroker:
    def __init__(self, *, store, placement, adapters: dict, probe, image_engine: str, default_engine: str | None,
                 poster, timings: BrokerTimings | None = None, results_dir: Path | None = None):
        self.store, self.placement, self.adapters, self._probe = store, placement, adapters, probe
        self.image_engine, self.default_engine, self.poster = image_engine, default_engine, poster
        self.t = timings or BrokerTimings()
        self.results_dir = Path(results_dir) if results_dir else store.db_path.parent / "gpu-queue-results"
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._locks: dict[str, asyncio.Lock] = {}
        self._worker: asyncio.Task | None = None
        self._jobs: set[asyncio.Task] = set()
        self._wake = asyncio.Event()
        self.ledger = DeviceLedger()  # holders, reserved MiB and engine states per card
        self.hub = EventHub()  # live fan-out to /api/gpu/stream
        self.live: set[str] = set()  # jobs whose admission is running in this process
        self.qcfg = None  # QueueConfig, loaded from the store on first use (queue_config.load)
        # Generic model servers run the job payload in a server the broker starts and stops per job.
        # None means the default subprocess launcher; the container/Incus recipe (read-only model
        # mount + host port proxy, like cu_serve.sh) plugs in via launch_generic_server.
        self.generic_launch = launch_default
        self.staging_root = Path(os.environ.get("TAOS_GENERIC_MODELS", "/tmp/taos-generic-models"))
        self.generic_ready_timeout_s = 180.0

    def label_for(self, engine: str | None) -> str:
        """The engine's display name from the registry (falls back to its name)."""
        a = self.adapters.get(engine or "")
        return a.spec.display_label if a is not None else (engine or "")

    # -- intake ---------------------------------------------------------
    async def submit(self, *, prompt: str, size: str, chat_ref: str | None, agent: str | None = None,
                     user_id: str | None = None, app: str | None = None, band: int | None = None,
                     payload: dict | None = None) -> str:
        """Queue an image job, or a generic model-server job when ``payload`` declares one.

        ``band`` is already checked by the caller (band 0 only for a live person). A
        payload with an ``engine`` outside the registered engines (llama-server,
        dexter, tts, python-server) makes the job a generic server job; its
        ``model_files`` are SHA-verified before the card is leased.
        """
        if band is None:
            band = default_band(live_person=False, agent=agent, chat_ref=chat_ref)
        engine = self.image_engine
        if payload and payload.get("engine") and payload["engine"] not in self.adapters:
            engine = str(payload["engine"])
        job_id = await self.store.create_job(prompt=prompt, size=size, chat_ref=chat_ref, agent=agent,
                                             user_id=user_id, engine=engine, app=app, band=band,
                                             payload=payload)
        await self._event(job_id, "queued", {"engine": engine, "band": band})
        self.live.add(job_id)  # only once a worker will pick it up: a live job holds the line
        self._queue.put_nowait(job_id)
        return job_id

    def start(self) -> None:
        if self._worker is None or self._worker.done():
            self._worker = asyncio.get_running_loop().create_task(self._work())

    async def stop(self) -> None:
        for t in (self._worker, *self._jobs):
            if t:
                t.cancel()

    async def _work(self) -> None:
        """Hand each queued job its own task: a job waiting for a card never holds up the ones behind it.
        The per-card lock still runs jobs on one card one at a time, in arrival order."""
        while True:
            job_id = await self._queue.get()
            task = asyncio.get_running_loop().create_task(self._guarded(job_id))
            self._jobs.add(task)
            task.add_done_callback(self._jobs.discard)

    async def _guarded(self, job_id: str) -> None:
        try:
            await self.run_job(job_id)
        except Exception:  # noqa: BLE001 - run_job records its own failures; keep the broker alive
            logger.exception("gpu queue job %s crashed", job_id)

    # -- waiting jobs ---------------------------------------------------
    def wake_event(self) -> asyncio.Event:
        return self._wake

    def notify_placement_changed(self) -> None:
        """Placement, a card or a job changed: every waiting job re-reads placement and tries again."""
        old, self._wake = self._wake, asyncio.Event()
        old.set()

    def lock_for(self, dev_uuid: str) -> asyncio.Lock:
        return self._locks.setdefault(dev_uuid, asyncio.Lock())

    async def cancel_job(self, job_id: str) -> bool:
        """Cancel a queued or blocked job. False when it already started (or is finished)."""
        if not await self.store.cancel_job(job_id):
            return False
        await self.store.update_job(job_id, finished_at=time.time())
        await self._event(job_id, "cancelled", {})
        self.ledger.wanting.pop(job_id, None)  # it no longer holds anyone back
        self.ledger.aging.pop(job_id, None)
        self.notify_placement_changed()
        self.hub.publish("reordered")  # open streams get the new positions at once
        return True

    # -- helpers --------------------------------------------------------
    async def _sample(self) -> list | None:
        r = await read_cards(self)
        if not r.devices:
            return None
        return [{"uuid": d.uuid, "index": d.index, "total_mb": d.total_mb, "used_mb": d.used_mb,
                 "free_mb": d.free_mb, "reserved_mb": self.ledger.reserved.get(d.uuid, 0),
                 "source": r.source} for d in r.devices]

    async def _event(self, job_id: str, state: str, detail: dict | None = None) -> dict:
        """Record one decision or step (with per-card samples) and send it to open streams.
        The card the job holds or waits for and the engine's display label are added to the detail."""
        detail = dict(detail or {})
        card = self.ledger.card_of(job_id) if job_id else None
        if card and "device" not in detail:
            detail["device"] = card
        if detail.get("engine") and "label" not in detail:
            detail["label"] = self.label_for(detail["engine"])
        try:
            vram = await self._sample()
        except Exception:  # noqa: BLE001 - an unreadable probe is recorded as unknown (null), not zero
            vram = None
        row = await self.store.add_event(job_id, state, detail, vram)
        self.hub.publish("event", row)
        return row

    async def _status(self, job_id: str, status: str, **kw) -> None:
        await self.store.update_job(job_id, status=status, **kw)

    def blockers_for(self, dev, comfy) -> list:
        """Exclusive engines on *dev* that must be unloaded before ComfyUI can use it."""
        return [a for a in self.adapters.values() if a is not comfy and a.spec.exclusive and _matches(dev, a.spec.gpu)]

    async def _wait_vram(self, dev_uuid: str, need_mb: int) -> bool:
        """Wait for *need_mb* free on the card, read only from samples taken after the call
        (it follows the unloads): a worker's older heartbeat must not end the wait."""
        loop, end = asyncio.get_running_loop(), asyncio.get_running_loop().time() + self.t.vram_timeout_s
        since = time.time()
        while True:
            d = await read_card(self, dev_uuid, since)
            if d is not None and d.free_mb >= need_mb:
                return True
            if loop.time() >= end:
                return False
            await asyncio.sleep(self.t.poll_s)

    async def _renew_loop(self, adapter, job_id: str, max_hold_s: int, eta_s: float) -> None:
        while True:
            await asyncio.sleep(self.t.renew_every_s)
            try:
                await adapter.renew(holder=job_id, max_hold_s=max_hold_s, eta_s=eta_s)
                await self._event(job_id, "hold_renewed", {"engine": adapter.name})
            except EngineError as exc:
                await self._event(job_id, "hold_renew_failed", {"engine": adapter.name, "error": str(exc)})

    # -- the job --------------------------------------------------------
    def _generic_engine(self, job: dict) -> "GenericServerEngine | None":
        """The generic server engine for a job that declared one, or None."""
        payload = job.get("payload")
        if not payload or not isinstance(payload, dict):
            return None
        name = payload.get("engine")
        if not name or name in self.adapters:
            return None
        if name not in GENERIC_ENGINES:
            return None
        spec = EngineSpec(name=name, kind="generic", url="", gpu=str(payload.get("gpu_id", "0")))
        return GenericServerEngine(name, payload, spec=spec, launch=self.generic_launch,
                                   staging_root=self.staging_root,
                                   ready_timeout_s=self.generic_ready_timeout_s)

    async def run_job(self, job_id: str) -> None:
        job = await self.store.get_job(job_id)
        if job["status"] == "cancelled":
            return
        # a job that declared a generic model server runs outside the image engine path
        generic = self._generic_engine(job)
        if generic is not None:
            try:
                await self._run_generic(job, generic)
            except Cancelled:
                return
            except (JobError, EngineError, GenericServerError) as exc:
                await self._fail(job_id, str(exc))
                return
            except Exception as exc:  # noqa: BLE001 - recorded on the job, never swallowed
                logger.exception("generic job %s failed", job_id)
                await self._fail(job_id, f"{type(exc).__name__}: {exc}")
                return
            return
        # the engine the job was queued for, even if the default changed while it waited
        comfy = self.adapters.get(job.get("engine") or "") or self.adapters[self.image_engine]
        unloaded: list = []
        renewers: dict = {}
        sw = SwapState()
        image = None
        error: str | None = None
        dev = None
        try:
            async def _fetch_checkpoints():
                found = await comfy.checkpoints()
                if not found:
                    raise JobError(f"no image model installed in {self.label_for(comfy.name)}")
                return found

            # An unmanaged server's checkpoints are fetched inside admit only after engine/app placement passes.
            checkpoints = None
            fetch = _fetch_checkpoints if comfy.ctl is None else None
            try:
                dev, blockers, model = await admit(self, job, comfy, checkpoints, fetch)  # returns with the card locked
            finally:
                self.live.discard(job_id)
                self.ledger.wanting.pop(job_id, None)
                self.ledger.aging.pop(job_id, None)
                self.hub.publish("reordered")  # admitted, refused or cancelled: the line behind it moves
            self.ledger.hold(dev.uuid, job_id)
            self.notify_placement_changed()  # the jobs behind it move up a place
            await self.store.update_job(job_id, device=dev.uuid, started_at=time.time())
            if model:
                checkpoints = [model]
            try:
                image = await self._run_on_card(job, comfy, dev, blockers, checkpoints, unloaded, renewers, sw)
            finally:
                try:
                    error = await self._give_back(job_id, comfy, unloaded, renewers, sw)
                finally:
                    self.ledger.release(dev.uuid, job_id)
                    self.lock_for(dev.uuid).release()
                    self.notify_placement_changed()
        except Cancelled:
            return
        except (JobError, EngineError, PlacementRefused) as exc:
            error = f"{error}; {exc}" if error else str(exc)
            await self._fail(job_id, error)
            return
        except Exception as exc:  # noqa: BLE001 - recorded on the job, never swallowed
            logger.exception("job %s failed", job_id)
            await self._fail(job_id, f"{type(exc).__name__}: {exc}")
            return
        await self._finish(job, image, error)

    async def _run_generic(self, job: dict, engine: GenericServerEngine) -> None:
        """Lease a card for the job, start its declared server pinned to it, run, stop and free.

        The model files are staged and SHA-verified BEFORE the card is leased, so a bad
        digest never holds a GPU. The server itself runs with CUDA_VISIBLE_DEVICES set to
        the leased card and is stopped (and its mounts/proxy torn down) even when the
        workload fails or the server never becomes healthy.
        """
        job_id = job["id"]
        staged_root = self.staging_root / job_id
        blockers: list = []
        dev = None
        try:
            files = (job.get("payload") or {}).get("model_files") or []
            if files:
                await engine.stage_before_lease(files, staged_root)
            dev, blockers, _ = await admit(self, job, engine, None, None)
        except Cancelled:
            return
        try:
            self.ledger.hold(dev.uuid, job_id)
            self.notify_placement_changed()
            await self.store.update_job(job_id, device=dev.uuid, started_at=time.time())
            await self._status(job_id, "running")
            await self._event(job_id, "running", {"engine": engine.name, "gpu": dev.uuid})
            try:
                await engine.run(job, dev=dev)
            finally:
                await self._give_back_generic(job_id, engine, blockers)
        finally:
            self.ledger.release(dev.uuid, job_id)
            self.lock_for(dev.uuid).release()
            self.notify_placement_changed()

    async def _give_back_generic(self, job_id: str, engine: GenericServerEngine, blockers) -> None:
        """Free the card after a generic job: reload exclusive engines and confirm."""
        note = None
        if blockers:
            await self._status(job_id, "freeing")
            await self._event(job_id, "freeing", {"engine": engine.name})
            await engine.free(self.t.free_timeout_s)
            for b in blockers:
                self.ledger.engine(b.name, "loading", job_id)
                await self._event(job_id, "reloading", {"engine": b.name})
                try:
                    await b.load(holder=job_id)
                    ok = await b.wait_ready(self.t.ready_timeout_s)
                except EngineError as exc:
                    ok, note = False, f"{self.label_for(b.name)} reload failed: {exc}"
                if ok:
                    self.ledger.engine(b.name, "ready")
                    await self._event(job_id, "reloaded", {"engine": b.name})
                else:
                    self.ledger.engine(b.name, "failed")
                    note = note or f"{self.label_for(b.name)} not ready after reload"
                    await self._event(job_id, "reload_failed", {"engine": b.name, "error": note})
        await self._status(job_id, "done", error=note, finished_at=time.time())
        await self._event(job_id, "done", {"engine": engine.name})
        if note:
            await self._event(job_id, "failed", {"error": note})

    async def _run_on_card(self, job, comfy, dev, blockers, checkpoints, unloaded, renewers, sw):
        job_id = job["id"]
        est = await comfy.estimate(job)
        need_mb = await comfy.memory_needed(job)
        hold_s = int(est.load_s + est.run_s + self.t.hold_margin_s)
        self.ledger.reserve(dev.uuid, need_mb)
        for b in blockers:
            st = await b.status()
            if st.get("state") in ("unloaded", "failed"):
                continue
            await self._status(job_id, "unloading")
            self.ledger.engine(b.name, "held", job_id)
            await self._event(job_id, "unloading", {"engine": b.name, "holder": job_id, "reserved_mb": need_mb,
                                                     "eta_s": round(est.load_s + est.run_s)})
            await b.unload(holder=job_id, reason=f"image job {job_id}", max_hold_s=hold_s,
                           eta_s=est.load_s + est.run_s)
            unloaded.append(b)
            renewers[b.name] = asyncio.get_running_loop().create_task(
                self._renew_loop(b, job_id, hold_s, est.load_s + est.run_s))
        sw.after = time.time()  # after the unloads: the baseline must not predate them
        if not await self._wait_vram(dev.uuid, need_mb):
            why = await unknown_reason(self, sw.after)  # a silent worker, named with its age
            raise JobError(f"card {dev.index} did not free {need_mb} MiB in time" + (f": {why}" if why else ""))
        await self._event(job_id, "vram_free", {"need_mb": need_mb, "device": dev.uuid})
        if comfy.ctl is not None:
            await start_comfy(self, job_id, comfy, dev, sw)
            checkpoints = await comfy.checkpoints()
            if not checkpoints:
                raise JobError(f"no image model installed in {self.label_for(comfy.name)}")
        checkpoint = await choose_checkpoint(self, job, comfy, dev, checkpoints)
        self.ledger.unreserve(dev.uuid)
        await self.store.update_job(job_id, status="running", model=checkpoint)
        await self._event(job_id, "running", {"engine": comfy.name, "checkpoint": checkpoint})
        result = await comfy.run(default_txt2img(job["prompt"], checkpoint, job["size"]))
        if result is None:
            raise JobError(f"{self.label_for(comfy.name)} did not return an image (see controller log)")
        return result.image_bytes

    async def _give_back(self, job_id, comfy, unloaded, renewers, sw) -> str | None:
        """Free ComfyUI, reload what was unloaded, wait for ready. Returns an error note or None."""
        note = None
        if sw.comfy_started:
            await self._status(job_id, "freeing")
            note = await stop_comfy(self, job_id, comfy, sw)
        elif unloaded:
            await self._status(job_id, "freeing")
            fr = await comfy.free(self.t.free_timeout_s)
            await self._event(job_id, "freeing", {"confirmed": fr.confirmed})
            if not fr.confirmed:
                note = f"{self.label_for(comfy.name)} free was not confirmed; reloading anyway"
        for t in renewers.values():
            t.cancel()
        for b in unloaded:
            await self._status(job_id, "reloading")
            self.ledger.engine(b.name, "loading", job_id)
            await self._event(job_id, "reloading", {"engine": b.name})
            try:
                await b.load(holder=job_id)
                ok = await b.wait_ready(self.t.ready_timeout_s)
            except EngineError as exc:
                ok, note = False, f"{self.label_for(b.name)} reload failed: {exc}"
            if ok:
                self.ledger.engine(b.name, "ready")
                await self._event(job_id, "reloaded", {"engine": b.name})
            else:
                self.ledger.engine(b.name, "failed")
                note = note or f"{self.label_for(b.name)} not ready after reload"
                await self._event(job_id, "reload_failed", {"engine": b.name, "error": note})
        return note

    async def _fail(self, job_id: str, error: str) -> None:
        await self._status(job_id, "failed", error=error, finished_at=time.time())
        await self._event(job_id, "failed", {"error": error})

    async def _finish(self, job: dict, image: bytes | None, note: str | None) -> None:
        job_id = job["id"]
        self.results_dir.mkdir(parents=True, exist_ok=True)
        path = self.results_dir / f"{job_id}.png"
        path.write_bytes(image)
        await self.store.update_job(job_id, result_path=str(path))
        if job.get("chat_ref"):
            try:
                await self.poster(job, image)
                await self._event(job_id, "posted", {"chat_ref": job["chat_ref"]})
            except Exception as exc:  # noqa: BLE001 - recorded, image is still on disk
                logger.exception("posting job %s to chat failed", job_id)
                note = f"{note}; " if note else ""
                note += f"posting to chat failed: {exc}"
                await self._event(job_id, "post_failed", {"error": str(exc)})
        await self._status(job_id, "done", error=note, finished_at=time.time())
        await self._event(job_id, "done", {"result_path": str(path)})
