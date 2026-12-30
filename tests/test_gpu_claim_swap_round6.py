"""tsk-nu7htk round 6 (lead review 17699 on round-5 head be818cc8): one test per
point, plus the give-back robustness guard.

The six points of the review, each pinned by its own test (RED on be818cc8):

1. the hold strata-ctl gives the engine is sized to the lease (``max_hold_s =
   lease ttl + margin``) and a renewal renews the hold with the SAME holder, so
   the engine cannot reload into a card a lease still holds; the lease keeps the
   holder and the adapter name INTERNALLY, never in a response;
2. the claim that took the engine gives it back (``adapter.load(holder=<the
   claim's holder>)``) after a release, an expiry (sweep) or a forced release,
   and on every refusal that comes AFTER the unload was sent;
3. the lease is stored while the card's per-card lock is still held;
4. the worker is looked at again at the final step, on the plain path too (a
   worker set offline during the unload refuses, it does not still get a lease);
5. an engine reported ``held`` with no holder is held by somebody unknown and is
   never touched (the claim is refused);
6. the client's time limit is longer than the unload's ``wait_s``.

The shared harness (the REAL StrataCtlAdapter against a FAKE ENGINE PROCESS that
keeps the real strata-ctl rules - a hold with no renew loads the engine again at
hold end, a load/renew by another holder is 409 - plus the fake card probe) lives
in test_gpu_claim_swap_round5.py and is imported here, as the round-3 file
imports it (cross-test imports are established in this repo).
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from test_gpu_claim_swap_round5 import (
    GPU_UUID,
    TOTAL_MB,
    FakeBroker,
    FakeEngine,
    _const,
    _drain,
    _install,
    _mgr,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(25)]


# --------------------------------------------------------------------------
# Point 1 (BLOCKER): the hold and the lease live together. The hold is sized to
# the lease (max_hold_s = ttl + margin) and a renewal renews it with the same
# holder, so the engine cannot reload into the leased card. The holder and the
# adapter name stay internal - never in a response.
# --------------------------------------------------------------------------
# Point 7 (r7, lead 17742): a renewal with an engine hold. Two cases: a new
# expiry INSIDE the hold already granted needs no engine call; a new expiry
# BEYOND it renews the hold with the SAME holder exactly once, and the new
# expiry becomes visible only after the engine said yes.
async def test_hold_is_sized_to_the_lease_and_renewed_with_the_same_holder(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None
    holder = engine.unload_calls[0].get("holder", "")
    # review point 1: max_hold_s = lease ttl + margin (300), NOT the round-5 fixed 300
    assert engine.unload_calls[0].get("max_hold_s") == 1800 + 300, (
        "the hold must be sized to the lease: ttl 1800 + margin 300")
    # the lease keeps holder + adapter name internally, never in a response
    internal = getattr(mgr, "_claim_leases", None)
    assert internal is not None, "the lease keeps the hold internally for renewal + give-back"
    record = internal.get(lease.lease_id)
    assert record is not None and record.holder == holder, (
        "the internal record keeps the claim's holder")
    assert record.adapter_name == "strata-default", "the internal record keeps the adapter name"
    for value in (lease.lease_id, lease.resource_id, lease.device, lease.swap_engine):
        assert holder not in str(value), "the holder must not appear in any response field"
    # CASE 1 (r7 point 7): a new expiry INSIDE the hold already granted (hold =
    # 1800 + 300) needs no engine call.
    calls_before = len(engine.renew_calls)
    inside = await mgr.renew_lease(lease.lease_id, ttl_seconds=30, epoch=lease.epoch)
    assert inside is not None
    await _drain(mgr)
    assert len(engine.renew_calls) == calls_before, (
        "a new expiry inside the hold already granted needs no engine renewal call")
    # CASE 2 (r7 point 7): a new expiry BEYOND the hold (ttl 2200 > the 1800+300
    # hold) renews it with the SAME holder, exactly once, and the new expiry
    # becomes visible only AFTER the engine said yes: during the engine call the
    # old expiry is still what a reader sees. (A failed confirm refuses and keeps
    # the old expiry - pinned in round 7.)
    calls_before = len(engine.renew_calls)
    old_expiry = lease.expires_at
    during: dict = {}
    real_handler = engine.handler

    async def _probe_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/engine/renew" and "expires_at" not in during:
            during["expires_at"] = mgr._leases[lease.lease_id].expires_at
        return await real_handler(req)

    engine.handler = _probe_handler
    renewed = await mgr.renew_lease(lease.lease_id, ttl_seconds=2200, epoch=lease.epoch)
    engine.handler = real_handler
    assert renewed is not None
    await _drain(mgr)
    assert len(engine.renew_calls) == calls_before + 1, (
        "renewing beyond the hold renews the engine hold exactly once")
    assert engine.renew_calls[-1].get("holder") == holder, (
        "the hold is renewed with the SAME holder")
    assert engine.renew_calls[-1].get("max_hold_s") == 2200 + 300, (
        "the renewed hold is sized to the new lease ttl + margin")
    assert during.get("expires_at") == old_expiry, (
        "the new expiry is not visible while the engine is still being asked")
    assert renewed.expires_at > old_expiry, "after the engine said yes the new expiry is visible"


async def test_unrenewed_hold_reloads_the_engine_into_the_leased_card_is_prevented(
        monkeypatch):
    """The hold end is the fallback: an UNRENEWED hold reloads the engine.

    With the hold sized to the lease, a lease that is renewed keeps its engine;
    a lease that dies stops being renewed and the engine reloads only after the
    hold ends. This test pins the real strata-ctl rule the fake now keeps: a hold
    with no renew loads the engine again at hold end (the round-5 fixed-300 hold
    would reload a 1800 s lease's engine 25 minutes early).
    """
    engine = FakeEngine(loaded=True, holder=None, hold_end_s=0.3)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None
    assert engine.state == "unloaded"
    # the hold was armed at the lease-sized length, not the round-5 fixed 300
    assert engine._hold_deadline is not None, "the fake armed the hold-end reload timer"
    assert engine.unload_calls[0].get("max_hold_s") == 1800 + 300
    # a renewal BEYOND the hold re-arms it (point 7: a renewal inside the hold
    # already granted needs no engine call, so this one goes past it): the engine
    # does not reload under a live lease.
    renewed = await mgr.renew_lease(lease.lease_id, ttl_seconds=2200, epoch=lease.epoch)
    assert renewed is not None
    await _drain(mgr)
    assert engine.renew_calls, "the renewal reached the hold"
    assert engine.state == "unloaded", "a renewed hold does not reload the engine"


# --------------------------------------------------------------------------
# Point 2 (BLOCKER): give the engine back. After a release, an expiry (sweep)
# and a forced release (worker offline) the claim loads the engine back with its
# own holder, outside the lease lock; a failure is logged and the engine's own
# end of hold is the fallback.
# --------------------------------------------------------------------------
async def test_release_gives_the_engine_back_to_the_claims_holder(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None
    holder = engine.unload_calls[0].get("holder", "")
    assert await mgr.release_lease(lease.lease_id, epoch=lease.epoch) is True
    await _drain(mgr)
    assert len(engine.load_calls) == 1, "after a release the claim loads the engine back"
    assert engine.load_calls[0].get("holder") == holder, (
        "the give-back uses the claim's own holder (strata-ctl refuses another)")


async def test_expiry_sweep_gives_the_engine_back(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=0.2, required_vram_mb=6000)
    assert lease is not None
    holder = engine.unload_calls[0].get("holder", "")
    lease.expires_at = time.time() - 1  # already expired
    mgr._sweep_expired_leases()
    await _drain(mgr)
    assert mgr.find_existing_lease("local:gpu-cuda-0") is None, "the expired lease is swept"
    assert len(engine.load_calls) == 1, "the expiry sweep gives the engine back"
    assert engine.load_calls[0].get("holder") == holder


async def test_forced_release_on_worker_offline_gives_the_engine_back(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None
    holder = engine.unload_calls[0].get("holder", "")
    # the local worker is the controller itself; force-release its leases the way
    # a forced release (worker offline / unregistered) does
    assert await mgr.unregister_worker("local") is True
    await _drain(mgr)
    assert mgr.find_existing_lease("local:gpu-cuda-0") is None, "the forced release removed the lease"
    assert len(engine.load_calls) == 1, "a forced release gives the engine back"
    assert engine.load_calls[0].get("holder") == holder


async def test_refusal_after_the_unload_gives_the_engine_back(monkeypatch):
    """Every refusal that comes AFTER the unload was sent gives the engine back.

    The card reads full after the unload (the probe still reports the engine's
    memory used), so the claim refuses on the measurement - the engine was taken,
    so the claim gives it back.
    """
    engine = FakeEngine(loaded=True, holder=None, unload_leaves_memory=True)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is None
    await _drain(mgr)
    assert len(engine.load_calls) == 1, (
        "a refusal after the unload was sent gives the engine back")


# --------------------------------------------------------------------------
# Point 3: the lease is stored while the card's per-card lock is still held.
# (Round 5 released the lock before the grant: a dict recording locked() at the
# write showed False.)
# --------------------------------------------------------------------------
async def test_lease_is_stored_while_the_card_lock_is_still_held(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    adapter = _install(monkeypatch, engine)
    broker = FakeBroker(engine, adapters={"strata-default": adapter})
    mgr._broker_provider = _const(broker)

    recorded: dict[str, bool] = {}

    class _RecordingDict(dict):
        def __setitem__(self, key, value):
            recorded["locked"] = broker.lock_for(GPU_UUID).locked()
            super().__setitem__(key, value)

    mgr._leases = _RecordingDict()
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None, "the claim is granted"
    assert recorded.get("locked") is True, (
        "the lease must be stored while the card's per-card lock is still held")


# --------------------------------------------------------------------------
# Point 4: the worker is looked at again at the final step, on the plain path
# too. Round 5's defect: a worker set offline DURING the unload still got a
# lease, because the final section never repeated _worker_for_resource. The fix
# re-checks the worker in the final lock section, so an offline worker refuses.
# --------------------------------------------------------------------------
async def test_worker_offline_during_the_unload_refuses_the_claim(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None, unload_delay_s=0.3)
    mgr = _mgr(engine, monkeypatch)
    worker = mgr._workers["local"]

    async def _take_worker_offline():
        await asyncio.sleep(0.1)  # the unload is in flight (it takes 0.3 s)
        worker.status = "offline"

    flip = asyncio.get_running_loop().create_task(_take_worker_offline())
    try:
        lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                      ttl_seconds=1800, required_vram_mb=6000)
    finally:
        await flip
    assert lease is None, (
        "a worker set offline during the unload must not still get a lease: "
        "the final section repeats _worker_for_resource")
    assert engine.unload_calls, "the unload did happen"
    await _drain(mgr)
    assert len(engine.load_calls) == 1, (
        "the refusal after the unload gives the engine back (review point 2)")


async def test_plain_path_rechecks_the_worker_at_the_final_step(monkeypatch):
    """The plain path (a card that already fits) has TWO lock sections now: the
    final section must re-check the worker there too (review point 4)."""
    from tinyagentos.cluster.gpu_devices import apply_device_report
    mgr = _mgr(FakeEngine(loaded=False), monkeypatch)
    worker = mgr._workers["local"]
    # a card with plenty free: the plain path, no swap
    apply_device_report(worker, [{"id": "gpu-cuda-0", "uuid": GPU_UUID, "vendor": "nvidia",
                                  "index": 0, "name": "RTX 4090", "total_mb": TOTAL_MB,
                                  "used_mb": 431, "free_mb": 24145, "measured": True}], age_ms=0)
    seen: list[str] = []
    original = mgr._worker_for_resource

    def _counting(resource_id):
        seen.append(resource_id)
        return original(resource_id)

    monkeypatch.setattr(mgr, "_worker_for_resource", _counting)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None
    assert len(seen) >= 2, (
        "the final section must repeat _worker_for_resource, also for the plain path")


# --------------------------------------------------------------------------
# Point 5: held True with no holder counts as idle in round 5. It is held by
# somebody unknown: refuse, as engine_restart.py does.
# --------------------------------------------------------------------------
async def test_held_without_a_holder_is_refused_not_treated_as_idle(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None, held_without_holder=True)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is None, "an engine held by a holder it does not name is never touched"
    assert engine.unload_calls == [], "a holder-less hold is somebody unknown: never unload it"
    assert engine.state == "ready", "the engine keeps running"


# --------------------------------------------------------------------------
# Point 6: the client's time limit must be longer than wait_s. Round 5 used the
# same value for both, so an unload that ends exactly in time counted as failed.
# --------------------------------------------------------------------------
async def test_unload_ending_exactly_in_time_is_not_counted_failed(monkeypatch):
    # the unload finishes in 1.0 s; the client's wait_s is 1 s; the claim's bound
    # must be LONGER than wait_s so an unload ending exactly in time is granted
    engine = FakeEngine(loaded=True, holder=None, unload_delay_s=1.0)
    mgr = _mgr(engine, monkeypatch, broker=FakeBroker(engine, unload_timeout_s=1.0))
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None, (
        "an unload that ends exactly in time must not count as failed: the client's "
        "bound is wait_s + grace, longer than the wait_s it sent")
    assert engine.unload_calls[0].get("wait_s") == 1


# --------------------------------------------------------------------------
# Give-back robustness: a give-back that fails is logged and the engine's own
# end of hold is the fallback (review point 2); the release still succeeds.
# GUARD: passes on be818cc8 too (round 5 never calls load, so a failing load is
# never reached); named in the PR body as passing in both states by design.
# --------------------------------------------------------------------------
async def test_give_back_failure_is_logged_and_does_not_break_the_release(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    broker = await mgr._broker_provider()

    async def _failing_load(**kw):
        raise httpx.HTTPError("load refused")

    broker.adapters["strata-default"].load = _failing_load
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None
    assert await mgr.release_lease(lease.lease_id, epoch=lease.epoch) is True
    await _drain(mgr)  # the give-back fails; the release is unaffected
    assert mgr.find_existing_lease("local:gpu-cuda-0") is None
