"""The GPU queue reads the cards of the cluster worker that hosts its engines (tsk-57ooag).

A controller with no graphics card (an ARM board) cannot measure the cards its
engines run on: they sit on a paired cluster worker, which reports them per
card in its heartbeat (tsk-3whzhd). Engines configured with ``worker: <name>``
make the broker read that worker's report instead of this host's nvidia-smi.

Everything here goes through the real build path (``service.get_broker``) with
a fake cluster manager, mock engine servers (``helpers.gpu_queue_fakes``), no
network, and no nvidia-smi on this host (``shutil.which`` patched), so the
local probe answers None throughout.
"""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from helpers.gpu_queue_fakes import COMFY, GPU0, STRATA, World, install
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineConfigError
from tinyagentos.gpu_broker.service import get_broker
from tinyagentos.gpu_placement_store import GpuPlacementStore

WORKER = "gpu-box"
TIMINGS = {"poll_s": 0.01, "ready_timeout_s": 5, "free_timeout_s": 2, "vram_timeout_s": 1.5,
           "hold_margin_s": 60, "renew_every_s": 5, "blocked_poll_s": 0.05}
# worker_sample_max_age_s keeps its default, three heartbeats (15 s), except where a test sets it.


class FakeWorker:
    """A cluster worker whose per-card report follows the shared World."""

    def __init__(self, world: World, name: str = WORKER):
        self.name, self.world = name, world
        self.lag_s = 0.0          # how old the last heartbeat sample is
        self.frozen_at = None     # a sample taken at this instant, not refreshed
        self.frozen_used = None
        self.resources = []
        self.unmeasured = False
        self.freeze_on_unload = False  # the worker goes silent the moment the engine unloads

    @property
    def gpu_devices(self):
        used = self.frozen_used if self.frozen_at is not None else self.world.used_mb()
        if self.unmeasured:
            return [{"id": "gpu-cuda-0", "uuid": GPU0, "vendor": "nvidia", "index": 0, "name": "card 0",
                     "total_mb": 24576, "used_mb": None, "free_mb": None, "measured": False}]
        return [{"id": "gpu-cuda-0", "uuid": GPU0, "vendor": "nvidia", "index": 0, "name": "card 0",
                 "total_mb": 24576, "used_mb": used, "free_mb": 24576 - used, "measured": True}]

    @property
    def gpu_devices_sampled_at(self):
        if self.freeze_on_unload and self.frozen_at is None and self.world.strata == "unloaded":
            self.frozen_at, self.frozen_used = time.time() - 0.5, 21431  # last sample: before the unload
        return self.frozen_at if self.frozen_at is not None else time.time() - self.lag_s


class FakeCluster:
    def __init__(self, *workers):
        self.workers = {w.name: w for w in workers}

    def get_worker(self, name):
        return self.workers.get(name)  # case-sensitive, as ClusterManager.get_worker is

    def get_workers(self):
        return list(self.workers.values())

    def lease_for_card_uuid(self, uuid):
        # ``service._bind_lease_awareness`` wires ``broker.card_lease`` to this
        # (tsk-4orsmy). These probe tests have no VRAM lease on any card, so the
        # card is never reserved; None keeps the old admission behaviour.
        return None


class Secrets:
    async def get(self, name, **_kwargs):
        return {"value": "tok-strata"} if name == "STRATA_TOK" else None


def _engines(strata_worker=WORKER, comfy_worker=WORKER):
    strata = {"name": "strata", "kind": "strata-ctl", "url": STRATA, "token_secret": "STRATA_TOK",
              "gpu": "0", "exclusive": True, "default": True}
    comfy = {"name": "comfyui", "kind": "comfyui", "url": COMFY, "gpu": "0"}
    if strata_worker:
        strata["worker"] = strata_worker
    if comfy_worker:
        comfy["worker"] = comfy_worker
    return [strata, comfy]


async def _app(tmp_path, monkeypatch, world, cluster, engines, timings=None):
    install(monkeypatch, world)
    monkeypatch.setattr("tinyagentos.gpu_probe.shutil.which", lambda _name: None)
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    await ps.set("engine", "comfyui", ["0"])
    state = SimpleNamespace(
        config=SimpleNamespace(server={"gpu_engines": engines, "gpu_image_engine": "comfyui",
                                       "gpu_queue_timings": timings or TIMINGS}),
        secrets=Secrets(), gpu_queue_store=qs, gpu_placement_store=ps, data_dir=tmp_path,
        chat_messages=None, chat_channels=None, chat_hub=None, cluster_manager=cluster,
    )
    return SimpleNamespace(state=state), qs


async def _until(qs, job_id, statuses, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        job = await qs.get_job(job_id)
        if job["status"] in statuses:
            return job
        await asyncio.sleep(0.02)
    raise AssertionError(f"job {job_id} never reached {statuses}: {await qs.get_job(job_id)}")


@pytest.mark.asyncio
async def test_image_job_runs_on_the_workers_card_with_no_local_probe(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world)), _engines())
    broker = await get_broker(app)
    try:
        job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None)
        job = await _until(qs, job_id, {"done", "failed"})
    finally:
        await broker.stop()
    assert job["status"] == "done", job
    assert ("strata", "unload") in world.names() and ("comfy", "prompt") in world.names()
    samples = [e["vram"] for e in await qs.events(job_id) if e["vram"]]
    assert samples, "no event carried a VRAM sample"
    assert all(card["source"] == WORKER and card["uuid"] == GPU0 for s in samples for card in s)
    assert not [c for c in world.calls if c[0] == "probe"], "the local probe was read"


@pytest.mark.asyncio
async def test_worker_name_matches_the_registered_worker_whatever_its_case(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    # Configured as "GPU-Box"; the cluster registered the worker as "gpu-box".
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world)),
                         _engines(strata_worker="GPU-Box", comfy_worker="GPU-Box"))
    broker = await get_broker(app)
    try:
        job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None)
        job = await _until(qs, job_id, {"done", "failed"})
    finally:
        await broker.stop()
    assert job["status"] == "done", job.get("error")
    assert ("comfy", "prompt") in world.names()


@pytest.mark.asyncio
async def test_a_configured_sample_age_bound_is_honoured(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    worker = FakeWorker(world)
    worker.lag_s = 5.0  # fresh under the 15 s default, stale under a 2 s bound
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(worker), _engines(),
                         timings={**TIMINGS, "worker_sample_max_age_s": 2.0})
    broker = await get_broker(app)
    try:
        job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None)
        job = await _until(qs, job_id, {"blocked", "failed", "done"})
        assert job["status"] == "blocked", job
        reasons = [e["detail"].get("reason", "") for e in await qs.events(job_id) if e["state"] == "blocked"]
        assert any(f"worker {WORKER} has not reported its cards for 5 s" in r for r in reasons), reasons
        assert ("strata", "unload") not in world.names()
    finally:
        await broker.stop()


@pytest.mark.asyncio
async def test_stale_worker_sample_blocks_naming_the_worker_never_reads_zero(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    worker = FakeWorker(world)
    # The last heartbeat sample was taken 95.7 s ago and is not refreshed: its
    # age crosses a whole second during the polls below.
    worker.frozen_at, worker.frozen_used = time.time() - 95.7, world.used_mb()
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(worker), _engines())
    broker = await get_broker(app)
    try:
        job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None)
        job = await _until(qs, job_id, {"blocked", "failed", "done"})
        assert job["status"] == "blocked", job
        reasons = [e["detail"].get("reason", "") for e in await qs.events(job_id) if e["state"] == "blocked"]
        assert any(f"worker {WORKER} has not reported its cards for 95 s" in r for r in reasons), reasons
        # nothing was unloaded or started on a reading nobody has
        assert ("strata", "unload") not in world.names()
        assert all(e["vram"] is None for e in await qs.events(job_id))
        # the age in the reason changes every poll; the job records the cause once
        await asyncio.sleep(0.4)  # several blocked polls
        blocked = [e for e in await qs.events(job_id) if e["state"] == "blocked"]
        assert len(blocked) == 1, [e["detail"] for e in blocked]
        # the next heartbeat brings a fresh sample: the job runs
        worker.frozen_at = None
        job = await _until(qs, job_id, {"done", "failed"})
        assert job["status"] == "done", job
    finally:
        await broker.stop()


@pytest.mark.asyncio
async def test_worker_silent_after_admission_fails_naming_the_worker(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    worker = FakeWorker(world)
    worker.freeze_on_unload = True
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(worker), _engines())
    broker = await get_broker(app)
    try:
        job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None)
        job = await _until(qs, job_id, {"failed", "done"})
    finally:
        await broker.stop()
    assert job["status"] == "failed", job
    assert f"worker {WORKER} has not reported its cards" in job["error"], job["error"]
    assert ("comfy", "prompt") not in world.names()


@pytest.mark.asyncio
async def test_unregistered_worker_fails_the_job_at_once(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(), _engines())
    broker = await get_broker(app)
    try:
        job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None)
        job = await _until(qs, job_id, {"failed", "done"})
    finally:
        await broker.stop()
    assert job["status"] == "failed"
    assert f"worker {WORKER} is not a registered cluster worker" in job["error"]


@pytest.mark.asyncio
async def test_a_leasable_card_the_worker_cannot_measure_waits_not_refused(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    worker = FakeWorker(world)
    worker.resources = ["gpu-cuda-0"]
    worker.unmeasured = True
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(worker), _engines())
    broker = await get_broker(app)
    try:
        job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None)
        job = await _until(qs, job_id, {"blocked", "failed", "done"})
        assert job["status"] == "blocked", job
        reasons = [e["detail"]["reason"] for e in await qs.events(job_id) if e["state"] == "blocked"]
        assert reasons == [f"worker {WORKER} cannot measure card gpu-cuda-0"], reasons
        assert await broker.cancel_job(job_id)
    finally:
        await broker.stop()


@pytest.mark.asyncio
async def test_baseline_check_ignores_a_sample_older_than_the_stop(tmp_path, monkeypatch):
    from tinyagentos.gpu_broker.lifecycle import SwapState, _check_baseline

    world = World(loads_to_ready=1)
    worker = FakeWorker(world)
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(worker), _engines())
    broker = await get_broker(app)
    try:
        job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None)
        await broker.cancel_job(job_id)
        # A reading at the baseline, but taken before the engine stopped.
        worker.frozen_at, worker.frozen_used = time.time() - 1.0, 431
        sw = SwapState(comfy_started=True, baseline_mb=431, dev_uuid=GPU0)
        note = await _check_baseline(broker, job_id, sw, "Image engine")
        assert note is not None and f"worker {WORKER} has not reported its cards" in note, note
        assert "None MiB" not in note
        worker.frozen_at = None
        world.strata = "unloaded"
        assert await _check_baseline(broker, job_id, sw, "Image engine") is None
    finally:
        await broker.stop()


@pytest.mark.asyncio
async def test_wait_vram_ignores_a_sample_older_than_the_unload(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    worker = FakeWorker(world)
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(worker), _engines())
    broker = await get_broker(app)
    try:
        # A sample that shows plenty of room, but taken one second before the
        # wait starts (well inside the freshness bound): it predates the unload
        # the wait follows, so it must not end the wait.
        worker.frozen_at, worker.frozen_used = time.time() - 1.0, 400
        assert await broker._wait_vram(GPU0, 6000) is False
        # The next heartbeat (taken after the wait began) ends it.
        worker.frozen_at = None
        world.strata = "unloaded"
        assert await broker._wait_vram(GPU0, 6000) is True
    finally:
        await broker.stop()


@pytest.mark.asyncio
async def test_engines_without_a_worker_keep_the_local_probe(tmp_path, monkeypatch):
    world = World(loads_to_ready=1)
    app, qs = await _app(tmp_path, monkeypatch, world, FakeCluster(), _engines(None, None))
    monkeypatch.setattr("tinyagentos.gpu_probe.probe_gpus", world.probe)
    broker = await get_broker(app)
    try:
        job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None)
        job = await _until(qs, job_id, {"done", "failed"})
    finally:
        await broker.stop()
    assert job["status"] == "done", job
    samples = [e["vram"] for e in await qs.events(job_id) if e["vram"]]
    assert samples and all(card["source"] == "local" for s in samples for card in s)


@pytest.mark.asyncio
@pytest.mark.parametrize("strata_worker,comfy_worker,named", [
    ("box-a", "box-b", ("box-a", "box-b")),
    ("box-a", None, ("box-a", "this controller")),
])
async def test_engines_on_two_hosts_refuse_at_build(tmp_path, monkeypatch, strata_worker, comfy_worker, named):
    world = World()
    app, _qs = await _app(tmp_path, monkeypatch, world, FakeCluster(), _engines(strata_worker, comfy_worker))
    with pytest.raises(EngineConfigError) as err:
        await get_broker(app)
    assert all(name in str(err.value) for name in named), str(err.value)
    assert getattr(app.state, "gpu_broker", None) is None


def test_worker_must_be_a_non_empty_string():
    from tinyagentos.gpu_broker.registry import parse_engine_specs

    spec = parse_engine_specs({"gpu_engines": [{"name": "c", "kind": "comfyui", "url": COMFY, "worker": WORKER}]})
    assert spec[0].worker == WORKER
    for bad in ("", "  ", 7):
        with pytest.raises(EngineConfigError):
            parse_engine_specs({"gpu_engines": [{"name": "c", "kind": "comfyui", "url": COMFY, "worker": bad}]})
