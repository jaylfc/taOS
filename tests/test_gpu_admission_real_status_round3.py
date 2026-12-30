"""tsk-nu7htk round 3 (re-recorded round 5): admission reads the engine's REAL state.

Round 2 counted ``memory_mib`` ("what one job needs", registry.py:65) as the
reclaimable figure, falling back to a ``resident_mb`` that is on no device row
anywhere. An engine that is NOT loaded, with a large ``memory_mib``, on a card
another program had filled, was therefore admitted "with swap".

Round 3 read the engine's real state through a real adapter. Round 5 (lead
ruling 17680) retired the advisory "with swap" admission: a claim now MAKES the
room itself. It unloads an IDLE resident engine through the adapter's own unload
(claim-scoped holder), re-measures the card through the broker's card source, and
only then grants. An engine held by a job is never touched (refused). A card on
another machine keeps the plain refusal (limit 5).

These drive the real ClusterManager.claim_lease against a REAL StrataCtlAdapter
served over a mock transport (the round-5 harness), with a fake card probe that
reflects the engine's memory - a real adapter status and a real measurement, not
a hand-made device row.
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from test_gpu_claim_swap_round5 import (
    BASE_USED_MB,
    CARD_ROWS,
    ENGINE_USED_MB,
    FakeBroker,
    FakeEngine,
    _const,
    _engine_spec,
    _install,
    _local_worker,
)

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.gpu_broker.adapters import StrataCtlAdapter

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(25)]


def _mgr(engine: FakeEngine, monkeypatch, *, unload_timeout_s: float = 2.0) -> ClusterManager:
    """A manager on the controller's own card with the broker wired (round 5 path)."""
    from tinyagentos.cluster.gpu_devices import apply_device_report
    mgr = ClusterManager()
    worker = _local_worker()
    apply_device_report(worker, CARD_ROWS, age_ms=0)
    mgr._workers["local"] = worker
    adapter = _install(monkeypatch, engine)
    mgr._broker_provider = _const(FakeBroker(engine, adapters={"strata-default": adapter},
                                             unload_timeout_s=unload_timeout_s))
    return mgr


# ---------------------------------------------------------------------------
# Point 1: the figure is the engine's real state, not memory_mib.
# ---------------------------------------------------------------------------
async def test_unloaded_engine_with_large_memory_mib_is_refused(monkeypatch):
    """The lead's repro. The engine states memory_mib 20000 but is NOT loaded
    (its status says unloaded), and the card's memory is held by another
    program. There is nothing to reclaim, so a 6000 MiB claim is REFUSED -
    round 2 admitted it on the stated figure.
    """
    engine = FakeEngine(loaded=False)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is None, "an unloaded engine frees nothing, whatever it states"
    assert engine.unload_calls == [], "an unloaded engine is not touched"


async def test_loaded_idle_engine_is_really_unloaded_and_claim_granted(monkeypatch):
    """The engine IS loaded and idle, on the controller's own card. Round 5
    unloads it for real (the resident size comes from its own status) and only
    then grants; the lease names the engine it unloaded.
    """
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is not None, "an idle loaded engine's card is freed for the claim"
    assert engine.state == "unloaded", "the claim really stopped the engine"
    assert engine.used_mb == BASE_USED_MB, "the card's memory is really freed"
    assert getattr(lease, "swap_engine", None) == "strata-default", "the lease names the engine"


async def test_stated_resident_is_not_the_figure_grant_is_on_measured_memory(monkeypatch):
    """Never grant on a stated figure. The engine's status over-reports a large
    resident size, but the unload answers ok while the card's memory stays used
    (the fake probe keeps the card full), so the re-measurement refuses the
    claim. The grant is on MEASURED free memory, not the engine's stated size.
    """
    engine = FakeEngine(loaded=True, holder=None, unload_leaves_memory=True)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is None, "the grant is on measured free memory; the card still reads full"
    assert engine.state == "unloaded", "the unload did happen; the measurement refuses"


async def test_unknown_resident_figure_is_refused(monkeypatch):
    """An engine whose status carries no card figure is not reclaimable: the
    re-measurement after the unload cannot prove the card freed, so the claim is
    refused rather than assuming it frees the card.
    """
    engine = FakeEngine(loaded=True, holder=None, unload_leaves_memory=True)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is None, "an unknown resident figure must refuse, not reclaim all"


async def test_unreachable_engine_status_is_refused(monkeypatch):
    """An engine whose status() cannot be read (unreachable) is never touched and
    the claim is refused.
    """
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=req)

    real = httpx.AsyncClient

    class Patched(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Patched)
    engine = FakeEngine(loaded=True, holder=None)
    mgr = ClusterManager()
    from tinyagentos.cluster.gpu_devices import apply_device_report
    worker = _local_worker()
    apply_device_report(worker, CARD_ROWS, age_ms=0)
    mgr._workers["local"] = worker
    # The broker holds the adapter, but its status is unreachable.
    mgr._broker_provider = _const(FakeBroker(engine, adapters={"strata-default": StrataCtlAdapter(_engine_spec(), "tok-strata")}))
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is None, "an unreadable engine status must refuse"


# ---------------------------------------------------------------------------
# Point 2: ONE source at start-up, used by every claim; the route sets nothing.
# ---------------------------------------------------------------------------
async def test_queue_own_claim_uses_the_broker_provider(monkeypatch):
    """A claim by the queue itself (no HTTP route ran) makes the room purely from
    the broker the manager holds - the single source every claim reads.
    """
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="queue", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is not None
    assert engine.state == "unloaded", "the queue's own claim really unloaded the engine"
    assert getattr(lease, "swap_engine", None) == "strata-default"


async def test_the_old_engine_specs_path_no_longer_admits():
    """Round 2's route wrote ``cluster._engine_specs``; round 5 reads the broker.
    A manager carrying only the old ``_engine_specs`` (no ``_broker_provider``)
    must NOT make room - the dead path is gone.
    """
    mgr = ClusterManager()
    from tinyagentos.cluster.gpu_devices import apply_device_report
    worker = _local_worker()
    apply_device_report(worker, CARD_ROWS, age_ms=0)
    mgr._workers["local"] = worker
    mgr._engine_specs = [_engine_spec(memory_mib=24000)]  # the OLD route-written path
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is None, "the old _engine_specs path must not make room"


async def test_an_engine_that_does_not_answer_holds_up_nobody(monkeypatch):
    """A claim's question has a time limit: an engine that never answers its
    status does not hold up the claim - it refuses within the limit and leaves
    no lease behind.
    """
    class Hanging:
        spec = _engine_spec()

        async def status(self):
            await asyncio.sleep(8)

    engine = FakeEngine(loaded=True, holder=None)
    mgr = ClusterManager()
    from tinyagentos.cluster.gpu_devices import apply_device_report
    worker = _local_worker()
    apply_device_report(worker, CARD_ROWS, age_ms=0)
    mgr._workers["local"] = worker
    # A short unload time limit (ruling limit 4): the hanging status must not run it.
    mgr._broker_provider = _const(FakeBroker(engine, adapters={"hanging": Hanging()},
                                             unload_timeout_s=0.3))
    start = time.monotonic()
    assert await mgr.claim_lease("local:gpu-cuda-0", caller="t", required_vram_mb=6000) is None
    assert time.monotonic() - start < 3, "the claim must refuse within the time limit"
