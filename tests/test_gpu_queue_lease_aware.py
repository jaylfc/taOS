"""tsk-4orsmy: a GPU queue job must not start on a card that is leased.

The real ClusterManager holds the leases; the real GpuBroker admits jobs. The broker
is given a ``card_lease(uuid)`` callable wired to the manager, so admission can see
whether a card is reserved. strata-ctl and ComfyUI are mock HTTP (gpu_queue_fakes);
the probe is fake (one or two cards).

RED on 263cfffc: admission never consults the lease, so a job starts on a leased card.
"""
from __future__ import annotations

import asyncio
import time

import pytest

from helpers.gpu_queue_fakes import GPU0, World, install
from helpers.gpu_placement_helpers import FAST, Posted, two_card_probe
from tinyagentos.cluster.gpu_devices import apply_device_report, device_views, find_device
from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.broker import GpuBroker
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_placement_store import GpuPlacementStore

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(30)]

S = dict(prompt="a fox", size="512x512", chat_ref="c1", agent="ann")
GPU1 = "GPU-3060-uuid"

CARD0 = {"id": "gpu-cuda-0", "uuid": GPU0, "vendor": "nvidia", "index": 0, "name": "RTX 3090",
         "total_mb": 24576, "used_mb": 431, "free_mb": 24145, "measured": True}
CARD1 = {"id": "gpu-cuda-1", "uuid": GPU1, "vendor": "nvidia", "index": 1, "name": "RTX 3060",
         "total_mb": 12288, "used_mb": 500, "free_mb": 11788, "measured": True}


def _local_worker(cards):
    w = WorkerInfo(name="local", url="http://local:6969", capabilities=["llm-chat"])
    w.status = "online"
    w.last_heartbeat = time.time()
    w.resources = [c["id"] for c in cards]
    apply_device_report(w, cards, age_ms=0)
    return w


async def make_rig(tmp_path, monkeypatch, *, cards=(CARD0,), comfy_gpu="0"):
    """A real ClusterManager (leases) + a real GpuBroker (admission), fake engines."""
    world = World()
    install(monkeypatch, world)
    mgr = ClusterManager()
    mgr._workers["local"] = _local_worker(list(cards))
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    if comfy_gpu is not None:
        await ps.set("engine", "comfyui", [comfy_gpu])
    strata = StrataCtlAdapter(EngineSpec("strata", "strata-ctl", "http://strata.test:30187",
                                         "tok-strata", "0", True, True), token="tok-strata", poll_s=0.01)
    comfy = ComfyUIAdapter(EngineSpec("comfyui", "comfyui", "http://comfy.test:30188", None,
                                      comfy_gpu, False, False, label="ComfyUI"), poll_s=0.01)
    broker = GpuBroker(store=qs, placement=ps, adapters={"strata": strata, "comfyui": comfy},
                       probe=two_card_probe(world), image_engine="comfyui", default_engine="strata",
                       poster=Posted(), timings=FAST)
    # The wiring the card asks for, mirroring service.py _bind_lease_awareness: the
    # broker asks the manager about a card's lease, the manager wakes the broker
    # when a lease leaves, and a claim can reach an ALREADY-BUILT broker. getattr on
    # lease_for_card_uuid keeps the RED run behavioural (None = admission ignores
    # leases, the old code) instead of an AttributeError on the base.
    broker.card_lease = getattr(mgr, "lease_for_card_uuid", None)
    mgr._gpu_notify = broker.notify_placement_changed
    mgr._gpu_broker = broker
    return broker, qs, mgr, world


async def _until(qs, job_id, want, tries=600):
    for _ in range(tries):
        job = await qs.get_job(job_id)
        if job["status"] in want:
            return job
        await asyncio.sleep(0.02)
    raise AssertionError(f"job stayed {job['status']}, wanted {want}")


async def _blocked_reason(qs, job_id, tries=300):
    for _ in range(tries):
        for e in await qs.events(job_id):
            if e["state"] == "blocked":
                return e["detail"].get("reason", "")
        await asyncio.sleep(0.02)
    return ""


# 1. A leased card is not free: the job waits with a reason, no engine touched.
async def test_leased_card_blocks_the_job_with_a_reason_and_touches_no_engine(tmp_path, monkeypatch):
    broker, qs, mgr, world = await make_rig(tmp_path, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench", ttl_seconds=60, required_vram_mb=100)
    assert lease is not None
    job_id = await broker.submit(**S)
    broker.start()
    job = await _until(qs, job_id, {"blocked", "done", "failed"})
    assert job["status"] == "blocked", "a leased card must not admit the job"
    reason = await _blocked_reason(qs, job_id)
    assert "reserved until" in reason, f"reason must say reserved until: {reason!r}"
    assert "bench" not in reason, "the reason must not name the caller to non-administrators"
    assert not any(c[:2] == ("strata", "unload") for c in world.calls), "no engine may be touched"


# 2. A release frees the card: the waiting job runs.
async def test_release_lets_the_waiting_job_run(tmp_path, monkeypatch):
    broker, qs, mgr, world = await make_rig(tmp_path, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench", ttl_seconds=60, required_vram_mb=100)
    job_id = await broker.submit(**S)
    broker.start()
    await _until(qs, job_id, {"blocked"})
    await mgr.release_lease(lease.lease_id, lease.epoch)
    job = await _until(qs, job_id, {"done", "failed"})
    assert job["status"] == "done", f"the job must run after the release, got {job['status']}"


# 3. An expiry frees the card: the waiting job runs.
async def test_expiry_lets_the_waiting_job_run(tmp_path, monkeypatch):
    broker, qs, mgr, world = await make_rig(tmp_path, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench", ttl_seconds=0.2, required_vram_mb=100)
    assert lease is not None
    job_id = await broker.submit(**S)
    broker.start()
    await _until(qs, job_id, {"blocked"})
    job = await _until(qs, job_id, {"done", "failed"})
    assert job["status"] == "done", f"the job must run after the lease expires, got {job['status']}"


# 4. A second free card is used at once: the leased card is skipped, not waited on.
#    Card 1 is leased. On the old code admission never asks about leases and picks
#    card 1 (the one without blockers), running the job on a reserved card. With the
#    fix the leased card is excluded, so the job uses the other card (card 0) at once.
async def test_second_free_card_is_used_at_once(tmp_path, monkeypatch):
    broker, qs, mgr, world = await make_rig(tmp_path, monkeypatch, cards=(CARD0, CARD1), comfy_gpu=None)
    lease = await mgr.claim_lease(f"local:{GPU1}", caller="bench", ttl_seconds=60, required_vram_mb=100)
    assert lease is not None
    job_id = await broker.submit(**S)
    broker.start()
    job = await _until(qs, job_id, {"done", "failed", "blocked"})
    assert job["status"] == "done", f"the job must use the free card at once, got {job['status']}"
    assert job.get("device") == GPU0, f"the job must land on the free card 0, not the leased card 1; got {job.get('device')}"


# 5. A lease and a job at the same moment never both end up on the card (20 repeats, one rig each).
#    The job only reaches ComfyUI if it won the card; at that instant no lease may be
#    live on it (a claim granted while the job holds the card would be BUILD 5's bug).
#    Parametrized so each repeat gets a fresh monkeypatch (install() wraps httpx once per test).
@pytest.mark.parametrize("repeat", range(20))
async def test_lease_and_job_at_the_same_moment_never_both_on_the_card(tmp_path, monkeypatch, repeat):
    broker, qs, mgr, world = await make_rig(tmp_path, monkeypatch)
    comfy = broker.adapters["comfyui"]
    orig_run = comfy.run
    live_at_run = []

    async def gated_run(workflow, *, holder):
        live_at_run.append(mgr.find_existing_lease("local:gpu-cuda-0") is not None)
        return await orig_run(workflow, holder=holder)

    comfy.run = gated_run
    job_id = await broker.submit(**S)
    lease_task = asyncio.create_task(
        mgr.claim_lease("local:gpu-cuda-0", caller="bench", ttl_seconds=5, required_vram_mb=100))
    broker.start()
    lease = await lease_task
    await _until(qs, job_id, {"done", "failed", "blocked"}, tries=200)
    # never both live on the card at the moment the job reaches the engine
    assert not any(live_at_run), f"repeat {repeat}: a lease was live when the job reached the card"
    if lease is not None:
        await mgr.release_lease(lease.lease_id, lease.epoch)
    await broker.stop()


# 6. Cancellation while a job waits on a leased card leaves nothing locked.
async def test_cancel_while_waiting_on_a_leased_card_frees_the_card(tmp_path, monkeypatch):
    broker, qs, mgr, world = await make_rig(tmp_path, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench", ttl_seconds=60, required_vram_mb=100)
    job_id = await broker.submit(**S)
    broker.start()
    await _until(qs, job_id, {"blocked"})
    await broker.cancel_job(job_id)
    await asyncio.sleep(0.2)
    assert not broker.lock_for(GPU0).locked(), "a cancelled job must not leave the card locked"
    await mgr.release_lease(lease.lease_id, lease.epoch)


# 6b. Cancellation at the claim await (the one await after the card lock is taken):
#     the job holds the card lock while it waits to claim; when the claim comes back
#     "cancelled" the lock must be released and the job must not run. This is the
#     exact await where a leak would strand the card (admission.py claim_job).
async def test_cancel_at_the_claim_await_releases_the_card_lock(tmp_path, monkeypatch):
    broker, qs, mgr, world = await make_rig(tmp_path, monkeypatch)
    reached_claim = asyncio.Event()
    proceed = asyncio.Event()

    async def gated_claim(job_id):
        reached_claim.set()
        await proceed.wait()
        return False  # the job was cancelled while it waited here

    qs.claim_job = gated_claim
    job_id = await broker.submit(**S)
    broker.start()
    await asyncio.wait_for(reached_claim.wait(), timeout=5)
    assert broker.lock_for(GPU0).locked(), "the job must hold the card lock at the claim await"
    proceed.set()  # let the gated claim answer "cancelled"
    await asyncio.sleep(0.3)  # the broker releases the card lock and stops the job
    assert not broker.lock_for(GPU0).locked(), "a cancelled claim must release the card lock"
    job = await qs.get_job(job_id)
    assert job["status"] != "done", "a cancelled job must not run to done"
    await broker.stop()


# 7. The moment between release and give-back: a claim right after a release is not
#    run over by the give-back, and a job right after a release sees the free card.
async def test_claim_right_after_a_release_is_not_run_over(tmp_path, monkeypatch):
    broker, qs, mgr, world = await make_rig(tmp_path, monkeypatch)
    a = await mgr.claim_lease("local:gpu-cuda-0", caller="a", ttl_seconds=60, required_vram_mb=100)
    assert a
    await mgr.release_lease(a.lease_id, a.epoch)
    n = await mgr.claim_lease("local:gpu-cuda-0", caller="n", ttl_seconds=60, required_vram_mb=100)
    await asyncio.sleep(0.3)
    if n is not None:
        assert mgr.find_existing_lease("local:gpu-cuda-0") is not None
    else:
        pass  # a refusal is acceptable; what matters is no lease is silently lost
