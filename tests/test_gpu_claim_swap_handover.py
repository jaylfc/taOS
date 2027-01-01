"""The card between two claims (tsk-nu7htk): a cancelled request, the way back of the
engine, a late renewal, an engine nobody can unload."""

from __future__ import annotations

import asyncio

import pytest
from test_gpu_claim_swap_round5 import (
    CARD_ROWS,
    GPU_UUID,
    FakeBroker,
    FakeEngine,
    _drain,
    _engine_spec,
    _mgr,
)

from tinyagentos.cluster.gpu_devices import apply_device_report

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(25)]
R = "local:gpu-cuda-0"


async def test_cancelled_while_waiting_for_the_lease_lock_frees_card_and_engine(monkeypatch):
    e = FakeEngine(unload_delay_s=0.2)
    m = _mgr(e, monkeypatch)
    b = await m._broker_provider()
    t = asyncio.create_task(m.claim_lease(R, caller="b", ttl_seconds=60, required_vram_mb=6000))
    await asyncio.sleep(0.1)
    async with m._lease_lock:
        for _ in range(100):
            await asyncio.sleep(0.02)
            if e.state == "unloaded" and m._lease_lock._waiters:
                break
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
    await asyncio.sleep(0.3)
    assert not b.lock_for(GPU_UUID).locked(), "the card stays locked for ever"
    assert e.load_calls, "the engine was not given back"
    await _drain(m)  # the give-back's settle wait ends inside the bound
    assert not m._returning_engines, "the marker ends: the engine never reported ready in time"


async def test_a_claim_right_after_a_release_is_not_run_over_by_the_give_back(monkeypatch):
    # Decision 1 (lead 17730): the test accepts ONE outcome - demand n is None
    # AND the give-back happened (the engine was loaded back under the claim's
    # holder). The old shape accepted either branch, which let a stale-memory
    # grant through.
    e = FakeEngine()
    m = _mgr(e, monkeypatch)
    a = await m.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000)
    assert a
    holder = e.unload_calls[0].get("holder", "")
    apply_device_report(m._workers["local"], [{**CARD_ROWS[0], "used_mb": 431, "free_mb": 24145}], age_ms=0)
    await m.release_lease(a.lease_id, a.epoch)
    n = await m.claim_lease(R, caller="n", ttl_seconds=60, required_vram_mb=6000)
    await asyncio.sleep(0.4)
    await _drain(m)
    assert n is None, "the give-back is still loading the engine: the card is not free yet"
    assert e.load_calls, "the engine was given back"
    assert e.load_calls[0].get("holder") == holder


async def test_a_renewal_that_comes_late_does_not_hold_the_engine_again(monkeypatch):
    e = FakeEngine()
    m = _mgr(e, monkeypatch)
    a = await m.claim_lease(R, caller="a", ttl_seconds=60, required_vram_mb=6000)
    await m.renew_lease(a.lease_id, ttl_seconds=60, epoch=a.epoch)
    await m.release_lease(a.lease_id, a.epoch)
    await _drain(m)
    assert e.load_calls and not e.renew_calls
    assert not m._returning_engines


async def test_an_engine_taos_cannot_unload_is_not_a_way_to_a_lease(monkeypatch):
    class HandRun:
        name = "hand-run"
        spec = _engine_spec(name="hand-run", kind="comfyui")
        asked = 0

        async def status(self):
            self.asked += 1
            return {"state": "ready", "held": False, "holder": None}

    e, a = FakeEngine(), HandRun()
    m = _mgr(e, monkeypatch, broker=FakeBroker(e, adapters={"hand-run": a}))
    assert await m.claim_lease(R, caller="b", ttl_seconds=60, required_vram_mb=6000) is None
    assert a.asked == 0, "it is not even a candidate"
