"""tsk-nu7htk round 3: admission reads the engine's REAL state, not memory_mib.

Round 2 counted ``memory_mib`` ("what one job needs", registry.py:65) as the
reclaimable figure, falling back to a ``resident_mb`` that is on no device row
anywhere. An engine that is NOT loaded, with a large ``memory_mib``, on a card
another program has filled, was therefore admitted "with swap".

Round 3 uses the engine's real state: loaded NOW, and the resident size read
from its own ``status()`` (``adapters.py:90``: "the resident size is read from
status().card"); not loaded, unknown or stale = refuse, and never more than the
card's used memory. The engines come from ONE provider the manager holds, set
at start-up, so a claim by the queue itself behaves like one through the route.

These drive the real ClusterManager.claim_lease with a REAL StrataCtlAdapter
whose status() is served over a mock transport -- a real adapter status, not a
hand-made device row.
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.gpu_broker.adapters import StrataCtlAdapter
from tinyagentos.gpu_broker.registry import EngineSpec

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(20)]

# A 24 GB card with 484 MiB free: another program holds the rest (24092 used).
CARD_ROWS = [
    {"id": "gpu-cuda-0", "uuid": "GPU-aaaa", "vendor": "nvidia", "index": 0,
     "name": "RTX 4090", "total_mb": 24576, "used_mb": 24092, "free_mb": 484,
     "measured": True},
]


def _worker(name: str = "gpu-node") -> WorkerInfo:
    w = WorkerInfo(name=name, url=f"http://{name}:9000", capabilities=["llm-chat"])
    w.status = "online"
    w.last_heartbeat = time.time()
    w.resources = ["gpu-cuda-0"]
    return w


def _local_worker() -> WorkerInfo:
    return _worker("local")


def _engine(worker: str | None = None, memory_mib: int | None = 20000) -> EngineSpec:
    return EngineSpec(
        name="strata-default", kind="strata-ctl", url="http://strata.test:30187",
        gpu="0", exclusive=True, default=True, worker=worker, memory_mib=memory_mib,
    )


def _real_adapter(monkeypatch, spec, state, used_mib):
    """A REAL StrataCtlAdapter whose status() reports (state, card.used_mib).

    The status is served over a mock transport, exactly like the broker's own
    HTTP path, so the admission reads a real adapter status -- not a device row
    and not a hand-stubbed object.
    """
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/engine/status":
            card = {"used_mib": used_mib, "total_mib": 24576} if used_mib is not None else {}
            return httpx.Response(200, json={
                "state": state, "held": False, "holder": None, "card": card,
            })
        return httpx.Response(404)

    real = httpx.AsyncClient

    class Patched(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Patched)
    return StrataCtlAdapter(spec, "tok-strata")


def _mgr(worker: WorkerInfo) -> ClusterManager:
    from tinyagentos.cluster.gpu_devices import apply_device_report
    mgr = ClusterManager()
    apply_device_report(worker, CARD_ROWS, age_ms=0)
    mgr._workers[worker.name] = worker
    return mgr


# ---------------------------------------------------------------------------
# Point 1: the figure is the engine's real state, not memory_mib.
# ---------------------------------------------------------------------------
async def test_unloaded_engine_with_large_memory_mib_is_refused(monkeypatch):
    """The lead's repro. The engine states memory_mib 20000 but is NOT loaded
    (status says unloaded), and the card's 24092 MiB is held by another program.
    There is nothing to reclaim, so a 6000 MiB claim is REFUSED -- round 2
    admitted it on the stated figure.
    """
    mgr = _mgr(_local_worker())
    mgr._engine_provider = lambda: [_real_adapter(monkeypatch, _engine(), "unloaded", 431)]
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is None, "an unloaded engine frees nothing, whatever it states"


async def test_loaded_engine_resident_from_status_is_reclaimable(monkeypatch):
    """The engine IS loaded and its status reports a 20000 MiB resident size, so
    a 6000 MiB claim is admitted with swap (484 free + 20000 reclaimable).
    """
    mgr = _mgr(_local_worker())
    mgr._engine_provider = lambda: [_real_adapter(monkeypatch, _engine(), "ready", 20000)]
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is not None, "a loaded engine's resident size is reclaimable"
    assert getattr(lease, "swap_engine", None) == "strata-default"


async def test_resident_is_capped_at_the_cards_used_memory(monkeypatch):
    """Never reclaim more than the card's used memory. The engine's status
    over-reports a 20000 MiB resident size, but the card only reports 2000 MiB
    used, so only 2000 is reclaimable. Driven through the real adapter status
    and swap_admit: a card with 5000 free + 2000 reclaimable = 7000 admits a
    7000 claim but refuses an 8000 one (the stated 20000 is capped to 2000).
    """
    from tinyagentos.cluster.gpu_devices import swap_admit, swap_candidates
    device = {"id": "gpu-cuda-0", "uuid": "GPU-aaaa", "index": 0,
              "used_mb": 2000, "free_mb": 5000, "measured": True}
    adapter = _real_adapter(monkeypatch, _engine(), "ready", 20000)
    candidates = swap_candidates("local", [adapter])
    assert candidates, "the exclusive default engine on card 0 is a candidate"
    leases: list = []
    assert await swap_admit(device, 7000, leases, candidates) == "strata-default"
    assert await swap_admit(device, 8000, leases, candidates) is None, (
        "never reclaim more than the card's used memory"
    )


async def test_unknown_resident_figure_is_refused(monkeypatch):
    """A loaded engine whose status carries no resident size (no card figure) is
    NOT reclaimable: unknown = refuse, do not assume it frees the card.
    """
    mgr = _mgr(_local_worker())
    mgr._engine_provider = lambda: [_real_adapter(monkeypatch, _engine(), "ready", None)]
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is None, "an unknown resident figure must refuse"


async def test_unreachable_engine_status_is_refused(monkeypatch):
    """An engine whose status() cannot be read (unreachable) is no swap."""
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=req)

    real = httpx.AsyncClient

    class Patched(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(handler)
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Patched)
    mgr = _mgr(_local_worker())
    mgr._engine_provider = lambda: [StrataCtlAdapter(_engine(), "tok-strata")]
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is None, "an unreadable engine status must refuse"


# ---------------------------------------------------------------------------
# Point 2: ONE source at start-up, used by every claim; the route sets nothing.
# ---------------------------------------------------------------------------
async def test_queue_own_claim_uses_the_startup_provider(monkeypatch):
    """A claim by the queue itself (no HTTP route ran) admits with swap purely
    from the provider the manager holds -- the single source every claim reads.
    """
    mgr = _mgr(_local_worker())
    mgr._engine_provider = lambda: [_real_adapter(monkeypatch, _engine(), "ready", 20000)]
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="queue", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is not None
    assert getattr(lease, "swap_engine", None) == "strata-default"


async def test_the_old_engine_specs_path_no_longer_admits():
    """Round 2's route wrote ``cluster._engine_specs``; round 3 reads ONE
    provider. A manager carrying only the old ``_engine_specs`` (no provider)
    must NOT admit with swap -- the dead path is gone.
    """
    mgr = _mgr(_local_worker())
    mgr._engine_specs = [_engine(memory_mib=24000)]  # the OLD route-written path
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800, required_vram_mb=6000,
    )
    assert lease is None, "the old _engine_specs path must not admit with swap"


async def test_an_engine_that_does_not_answer_holds_up_nobody(monkeypatch):
    """Renewals wait for the lock the claim holds: the question has a time limit."""
    from tinyagentos.cluster import gpu_devices

    monkeypatch.setattr(gpu_devices, "ENGINE_STATUS_TIMEOUT_S", 0.2, raising=False)

    class Hanging:
        spec = _engine()

        async def status(self):
            await asyncio.sleep(8)

    mgr = ClusterManager()
    worker = _local_worker()
    mgr._workers["local"] = worker
    worker.gpu_devices = CARD_ROWS
    worker.gpu_devices_sampled_at = time.time()
    mgr._engine_provider = lambda: [Hanging()]
    start = time.monotonic()
    assert await mgr.claim_lease("local:gpu-cuda-0", caller="t", required_vram_mb=18000) is None
    assert time.monotonic() - start < 3
