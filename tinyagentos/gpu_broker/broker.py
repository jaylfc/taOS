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
import time
from dataclasses import dataclass
from pathlib import Path

from tinyagentos.gpu_broker.adapters import EngineError
from tinyagentos.cluster.worker_protocol import WORKER_HEARTBEAT_INTERVAL_S
from tinyagentos.gpu_broker.admission import Cancelled, admit, choose_checkpoint
from tinyagentos.gpu_broker.bands import default_band
from tinyagentos.gpu_broker.card_source import read_card, read_cards, unknown_reason
from tinyagentos.gpu_broker.hub import EventHub
from tinyagentos.gpu_broker.ledger import DeviceLedger
from tinyagentos.gpu_broker.lifecycle import SwapState, start_comfy, stop_comfy
from tinyagentos.gpu_broker.placement_resolve import PlacementRefused
from tinyagentos.gpu_broker.timings import JobTimings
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


# Prometheus-style histograms/counters per engine, for the Observatory.
# Buckets are milliseconds; +Inf is the final bucket so every observation lands somewhere.
_MS_BUCKETS = (1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, float("inf"))


class _Histogram:
    def __init__(self, buckets=tuple(_MS_BUCKETS)):
        self.buckets = list(buckets)
        self.counts = [0] * len(buckets)
        self.sum = 0.0
        self.count = 0

    def observe(self, value: float) -> None:
        self.sum += value
        self.count += 1
        for i, b in enumerate(self.buckets):
            if value <= b:
                self.counts[i] += 1
                return


class _Counter:
    def __init__(self):
        self.value = 0

    def inc(self, n: int = 1) -> None:
        self.value += n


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
        self.engine_metrics: dict[str, dict] = {}  # engine -> {load_ms, unload_ms, wait_ms histograms + counters}

    def label_for(self, engine: str | None) -> str:
        """The engine's display name from the registry (falls back to its name)."""
        a = self.adapters.get(engine or "")
        return a.spec.display_label if a is not None else (engine or "")

    # -- per-engine Prometheus metrics --------------------------------------
    def _metrics_for(self, engine: str) -> dict:
        return self.engine_metrics.setdefault(engine, {
            "load_ms": _Histogram(), "unload_ms": _Histogram(), "wait_ms": _Histogram(),
            "loads": _Counter(), "unloads": _Counter(), "waits": _Counter(),
        })

    def record_timings(self, timings: dict, image_engine: str) -> None:
        """Fold one finished job's timings into the per-engine histograms."""
        image = self._metrics_for(image_engine)
        if timings.get("load_ms") is not None:
            image["load_ms"].observe(timings["load_ms"]); image["loads"].inc()
        if timings.get("wait_engine_held_ms") is not None:
            image["wait_ms"].observe(timings["wait_engine_held_ms"]); image["waits"].inc()
        for name, value in (timings.get("unload_ms") or {}).items():
            m = self._metrics_for(name)
            m["unload_ms"].observe(value); m["unloads"].inc()
        for name, value in (timings.get("reload_ms") or {}).items():
            m = self._metrics_for(name)
            m["load_ms"].observe(value); m["loads"].inc()

    def prometheus_text(self) -> str:
        """Prometheus text exposition of per-engine load/unload/wait histograms."""
        lines: list[str] = []
        for engine in sorted(self.engine_metrics):
            m = self.engine_metrics[engine]
            for hist_name, key in (("load_ms", "load_ms"), ("unload_ms", "unload_ms"), ("wait_ms", "wait_ms")):
                h = m[key]
                lines.append(f"# HELP gpu_engine_{hist_name} Engine {hist_name} time in milliseconds ({engine})")
                lines.append(f"# TYPE gpu_engine_{hist_name} histogram")
                cumulative = 0
                for i, b in enumerate(h.buckets):
                    cumulative += h.counts[i]
                    le = "Inf" if b == float("inf") else str(b)
                    lines.append(f'gpu_engine_{hist_name}_bucket{{engine="{engine}",le="{le}"}} {cumulative}')
                lines.append(f'gpu_engine_{hist_name}_sum{{engine="{engine}"}} {h.sum}')
                lines.append(f'gpu_engine_{hist_name}_count{{engine="{engine}"}} {h.count}')
            for counter_name, key in (("loads_total", "loads"), ("unloads_total", "unloads"), ("waits_total", "waits")):
                lines.append(f"# HELP gpu_engine_{counter_name} Engine {key} count ({engine})")
                lines.append(f"# TYPE gpu_engine_{counter_name} counter")
                lines.append(f'gpu_engine_{counter_name}{{engine="{engine}"}} {m[key].value}')
        return "\n".join(lines) + "\n"

    # -- intake ---------------------------------------------------------
    async def submit(self, *, prompt: str, size: str, chat_ref: str | None, agent: str | None = None,
                     user_id: str | None = None, app: str | None = None, band: int | None = None) -> str:
        """Queue an image job. ``band`` is already checked by the caller (band 0 only for a live person)."""
        if band is None:
            band = default_band(live_person=False, agent=agent, chat_ref=chat_ref)
        job_id = await self.store.create_job(prompt=prompt, size=size, chat_ref=chat_ref, agent=agent,
                                             user_id=user_id, engine=self.image_engine, app=app, band=band)
        await self._event(job_id, "queued", {"engine": self.image_engine, "band": band})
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
    async def run_job(self, job_id: str) -> None:
        job = await self.store.get_job(job_id)
        if job["status"] == "cancelled":
            return
        # the engine the job was queued for, even if the default changed while it waited
        comfy = self.adapters.get(job.get("engine") or "") or self.adapters[self.image_engine]
        unloaded: list = []
        renewers: dict = {}
        sw = SwapState()
        image = None
        error: str | None = None
        dev = None
        timings = JobTimings(submitted=job.get("submitted_at"))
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
                timings.admitted = time.monotonic()  # admitted off the queue onto a card
                # engine identity at job start, from the engine's status endpoint via its adapter
                try:
                    ident = await comfy.identity()
                except Exception:  # an adapter that cannot report still yields a name
                    ident = {"name": comfy.name, "version": "unknown", "config_hash": "unknown"}
                timings.engine_name = ident.get("name") or comfy.name
                timings.engine_version = ident.get("version") or "unknown"
                timings.engine_config_hash = ident.get("config_hash") or "unknown"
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
                image = await self._run_on_card(job, comfy, dev, blockers, checkpoints, unloaded, renewers, sw,
                                                timings)
            finally:
                try:
                    error = await self._give_back(job_id, comfy, unloaded, renewers, sw, timings)
                finally:
                    self.ledger.release(dev.uuid, job_id)
                    self.lock_for(dev.uuid).release()
                    self.notify_placement_changed()
            timings.commit()
            data = timings.to_dict()
            await self.store.save_timings(job_id, data)
            self.record_timings(data, comfy.name)
        except Cancelled:
            return
        except (JobError, EngineError, PlacementRefused) as exc:
            error = f"{error}; {exc}" if error else str(exc)
            timings.commit()
            data = timings.to_dict()
            await self.store.save_timings(job_id, data)
            self.record_timings(data, comfy.name)
            await self._fail(job_id, error)
            return
        except Exception as exc:  # noqa: BLE001 - recorded on the job, never swallowed
            logger.exception("job %s failed", job_id)
            timings.commit()
            data = timings.to_dict()
            await self.store.save_timings(job_id, data)
            self.record_timings(data, comfy.name)
            await self._fail(job_id, f"{type(exc).__name__}: {exc}")
            return
        await self._finish(job, image, error)

    async def _run_on_card(self, job, comfy, dev, blockers, checkpoints, unloaded, renewers, sw, timings):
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
            timings.unload_start[b.name] = time.monotonic()
            await b.unload(holder=job_id, reason=f"image job {job_id}", max_hold_s=hold_s,
                           eta_s=est.load_s + est.run_s)
            timings.unload_end[b.name] = time.monotonic()
            unloaded.append(b)
            renewers[b.name] = asyncio.get_running_loop().create_task(
                self._renew_loop(b, job_id, hold_s, est.load_s + est.run_s))
        sw.after = time.time()  # after the unloads: the baseline must not predate them
        held = time.monotonic()
        if not await self._wait_vram(dev.uuid, need_mb):
            why = await unknown_reason(self, sw.after)  # a silent worker, named with its age
            timings.wait_engine_held_ms = (time.monotonic() - held) * 1000.0
            raise JobError(f"card {dev.index} did not free {need_mb} MiB in time" + (f": {why}" if why else ""))
        timings.wait_engine_held_ms = (time.monotonic() - held) * 1000.0
        await self._event(job_id, "vram_free", {"need_mb": need_mb, "device": dev.uuid})
        if comfy.ctl is not None:
            await start_comfy(self, job_id, comfy, dev, sw, timings)
            checkpoints = await comfy.checkpoints()
            if not checkpoints:
                raise JobError(f"no image model installed in {self.label_for(comfy.name)}")
        else:
            # an unmanaged server: a readiness check is its load + warm-up
            t0 = time.monotonic()
            await comfy.ready()
            timings.load_ms = 0.0
            timings.ready_ms = (time.monotonic() - t0) * 1000.0
        checkpoint = await choose_checkpoint(self, job, comfy, dev, checkpoints)
        self.ledger.unreserve(dev.uuid)
        await self.store.update_job(job_id, status="running", model=checkpoint)
        await self._event(job_id, "running", {"engine": comfy.name, "checkpoint": checkpoint})
        timings.run_start = time.monotonic()
        result = await comfy.run(default_txt2img(job["prompt"], checkpoint, job["size"]))
        timings.run_end = time.monotonic()
        if result is None:
            raise JobError(f"{self.label_for(comfy.name)} did not return an image (see controller log)")
        if not sw.comfy_started:
            # an unmanaged server: free it directly; the managed server is freed in stop_comfy
            timings.free_start = time.monotonic()
            fr = await comfy.free(self.t.free_timeout_s)
            timings.free_end = time.monotonic()
            await self._event(job_id, "freeing", {"confirmed": fr.confirmed})
            if not fr.confirmed:
                raise JobError(f"{self.label_for(comfy.name)} free was not confirmed")
        return result.image_bytes

    async def _give_back(self, job_id, comfy, unloaded, renewers, sw, timings) -> str | None:
        """Free ComfyUI, reload what was unloaded, wait for ready. Returns an error note or None."""
        note = None
        if sw.comfy_started:
            await self._status(job_id, "freeing")
            note = await stop_comfy(self, job_id, comfy, sw, timings)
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
            timings.reload_start[b.name] = time.monotonic()
            try:
                await b.load(holder=job_id)
                ok = await b.wait_ready(self.t.ready_timeout_s)
            except EngineError as exc:
                ok, note = False, f"{self.label_for(b.name)} reload failed: {exc}"
            timings.reload_end[b.name] = time.monotonic()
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
