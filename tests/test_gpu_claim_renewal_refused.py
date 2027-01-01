"""tsk-nu7htk: a renewal the engine did not confirm is refused, and the lease lives on.

The harness is the one of the claim swap tests: the real strata-ctl adapter
against a fake engine that keeps the real rules.
"""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from test_gpu_claim_swap_round5 import FakeEngine, _drain, _mgr
from tinyagentos.scheduler.lease_renewal import renew_lease_loop

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(30)]
R = "local:gpu-cuda-0"


async def _held(monkeypatch, renew=None):
    """A lease whose room came from an engine; ``renew`` replaces the engine's answer."""
    mgr = _mgr(FakeEngine(loaded=True, holder=None), monkeypatch)
    lease = await mgr.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000)
    assert lease is not None
    if renew is not None:
        (await mgr._broker_provider()).adapters["strata-default"].renew = renew
    return mgr, lease


async def _no(**_kw):
    raise RuntimeError("engine does not answer")


async def test_the_hold_is_counted_from_before_the_engine_was_asked(monkeypatch):
    async def slow(**_kw):
        await asyncio.sleep(0.5)

    mgr, lease = await _held(monkeypatch, slow)
    asked_at = time.time()
    assert await mgr.renew_lease(lease.lease_id, ttl_seconds=400, epoch=lease.epoch)
    # The engine may have started its 400 + 300 s at once: never write down more.
    assert mgr._claim_leases[lease.lease_id].hold_until <= asked_at + 700 + 0.2


async def test_a_lease_that_ran_out_during_the_engine_call_stays_dead(monkeypatch):
    async def slow(**_kw):
        lease.expires_at = time.time() - 0.01

    mgr, lease = await _held(monkeypatch, slow)
    assert await mgr.renew_lease(lease.lease_id, ttl_seconds=400, epoch=lease.epoch) is None
    assert mgr.find_existing_lease(R) is None
    assert lease.lease_id not in mgr._claim_leases, "its engine goes back"
    await _drain(mgr)


async def test_the_route_says_refused_and_not_expired(monkeypatch):
    from tinyagentos.routes import cluster as route

    mgr, lease = await _held(monkeypatch, _no)

    async def nothing(_request):
        return None

    async def admin(_request):
        return "admin"

    monkeypatch.setattr(route, "_require_lease_access", nothing)
    monkeypatch.setattr(route, "_identify_principal", admin)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(cluster_manager=mgr)), state=SimpleNamespace())
    body = route.LeaseRenewRequest(lease_id=lease.lease_id, ttl_seconds=400, epoch=lease.epoch)
    refused = await route.renew_lease(request, body)
    assert refused.status_code == 503
    assert b"keeps its old expiry" in refused.body
    lease.expires_at = time.time() - 1
    gone = await route.renew_lease(request, body)
    assert (gone.status_code, b"not found or expired" in gone.body) == (409, True)


async def test_a_running_job_survives_a_refusal_and_ends_with_the_lease(monkeypatch):
    answers = []

    async def once_no(**_kw):
        answers.append(1)
        if len(answers) == 1:
            raise RuntimeError("engine does not answer")

    mgr, lease = await _held(monkeypatch, once_no)
    mgr._claim_leases[lease.lease_id].hold_until = 0.0  # every renewal asks the engine
    lease.expires_at = time.time() + 3
    job = asyncio.create_task(asyncio.sleep(60))
    stop = asyncio.Event()
    loop = asyncio.create_task(renew_lease_loop(
        mgr, lease.lease_id, stop, task_to_cancel=job, epoch=lease.epoch, renew_interval_s=0.05))
    for _ in range(60):
        if len(answers) >= 2:
            break
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.05)
    assert not job.done(), "one missed answer must not end a job whose lease still runs"
    assert lease.expires_at > time.time() + 200, "the next try renewed it"

    (await mgr._broker_provider()).adapters["strata-default"].renew = _no
    mgr._claim_leases[lease.lease_id].hold_until = 0.0
    lease.expires_at = time.time() + 0.3
    await asyncio.wait_for(loop, 5)
    await asyncio.sleep(0)
    assert job.cancelled(), "without any confirmation the job ends with the lease"
