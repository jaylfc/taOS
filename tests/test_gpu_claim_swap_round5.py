"""tsk-nu7htk round 5 (lead ruling 17680, option a): the claim makes the room itself.

A claim on a card whose memory is held by an IDLE resident engine unloads that
engine through the adapter's own unload (claim-scoped holder), re-measures the
card, and only then grants. An engine held by a job or by anybody else is never
touched (the claim is refused). A card on another machine keeps today's refusal:
the claim cannot unload or measure a remote engine.

The REAL StrataCtlAdapter runs against a FAKE ENGINE PROCESS - a mock strata-ctl
served over httpx.MockTransport, with a fake card probe that reflects the engine's
memory - driven through the real ClusterManager.claim_lease. Every scenario here
is RED on 532b98ab8: the code under review only PICKS a swap candidate and never
unloads anything, so no engine is ever actually stopped and the grant is advisory.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid as uuidlib

import httpx
import pytest

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.gpu_broker.adapters import StrataCtlAdapter
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_probe import GpuDevice

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(25)]

GPU_UUID = "GPU-aaaa"
TOTAL_MB = 24576
BASE_USED_MB = 431        # the card's own use when no engine is loaded
ENGINE_USED_MB = 24092    # a loaded engine holds the rest of the 24 GB card
FREE_MB = TOTAL_MB - ENGINE_USED_MB   # 484

CARD_ROWS = [
    {"id": "gpu-cuda-0", "uuid": GPU_UUID, "vendor": "nvidia", "index": 0,
     "name": "RTX 4090", "total_mb": TOTAL_MB, "used_mb": ENGINE_USED_MB,
     "free_mb": FREE_MB, "measured": True},
]


# --------------------------------------------------------------------------
# The fake engine process: a mock strata-ctl + a card probe that reflects memory.
# --------------------------------------------------------------------------
class FakeEngine:
    """One strata engine: its ctl speaks HTTP, its memory is read from a probe.

    ``unload_delay_s`` makes the unload slow (scenario 3); ``unload_leaves_memory``
    makes the unload answer ok while the memory stays used (scenario 4);
    ``holder`` pre-loads the engine with a holder so it is busy (scenario 2).
    """

    token = "tok-strata"

    def __init__(self, *, loaded=True, holder=None, unload_delay_s=0.0,
                 unload_leaves_memory=False, unload_fails=False):
        self.state = "ready" if loaded else "unloaded"
        self.holder = holder
        self.used_mb = ENGINE_USED_MB if loaded else BASE_USED_MB
        self.unload_delay_s = unload_delay_s
        self.unload_leaves_memory = unload_leaves_memory
        self.unload_fails = unload_fails
        self.unload_calls: list[dict] = []
        self.load_calls: list[dict] = []

    def probe(self):
        return [GpuDevice(uuid=GPU_UUID, index=0, name="RTX 4090",
                          total_mb=TOTAL_MB, used_mb=self.used_mb)]

    async def handler(self, req: httpx.Request) -> httpx.Response:
        if req.headers.get("authorization") != f"Bearer {self.token}":
            return httpx.Response(401, json={"error": "bad token"})
        path = req.url.path
        body = json.loads(req.content) if req.content else {}
        if path == "/engine/status":
            card = {"used_mib": self.used_mb, "total_mib": TOTAL_MB}
            return httpx.Response(200, json={
                "state": self.state, "held": self.holder is not None,
                "holder": self.holder, "card": card})
        if path == "/engine/unload":
            self.unload_calls.append(body)
            if self.unload_fails:
                return httpx.Response(500, json={"error": "stop failed"})
            if self.unload_delay_s:
                await asyncio.sleep(self.unload_delay_s)
            # strata-ctl refuses an unload by a holder other than the one it holds for
            if self.holder is not None and body.get("holder") != self.holder:
                return httpx.Response(409, json={"error": "held by another holder"})
            self.state = "unloaded"
            self.holder = body.get("holder")
            if not self.unload_leaves_memory:
                self.used_mb = BASE_USED_MB
            return httpx.Response(200, json={
                "state": "unloaded", "held": True, "holder": self.holder})
        if path == "/engine/load":
            self.load_calls.append(body)
            self.state, self.holder = "loading", None
            return httpx.Response(202, json={"state": "loading"})
        return httpx.Response(404)


class FakeBroker:
    """The broker-like object a claim swaps through: adapters, per-card locks, probe."""

    def __init__(self, engine, *, adapters=None, unload_timeout_s=2.0):
        self._probe = engine.probe
        self.adapters = adapters if adapters is not None else {}
        self._locks: dict[str, asyncio.Lock] = {}
        self.t = _Timings(unload_timeout_s=unload_timeout_s)

    def lock_for(self, dev_uuid):
        return self._locks.setdefault(dev_uuid, asyncio.Lock())


class _Timings:
    def __init__(self, unload_timeout_s):
        self.unload_timeout_s = unload_timeout_s


def _local_worker() -> WorkerInfo:
    w = WorkerInfo(name="local", url="http://local:6969", capabilities=["llm-chat"])
    w.status = "online"
    w.last_heartbeat = time.time()
    w.resources = ["gpu-cuda-0"]
    return w


def _engine_spec(**kw) -> EngineSpec:
    base = dict(name="strata-default", kind="strata-ctl", url="http://strata.test:30187",
                gpu="0", exclusive=True, default=True, worker=None, memory_mib=24000)
    base.update(kw)
    return EngineSpec(**base)


def _install(monkeypatch, engine: FakeEngine):
    """Route every httpx client the real adapter builds to the fake engine."""
    real = httpx.AsyncClient

    class Patched(real):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(engine.handler)
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", Patched)
    return StrataCtlAdapter(_engine_spec(), engine.token)


def _mgr(engine: FakeEngine, monkeypatch, *, broker=None, wire_provider=True) -> ClusterManager:
    from tinyagentos.cluster.gpu_devices import apply_device_report
    mgr = ClusterManager()
    worker = _local_worker()
    apply_device_report(worker, CARD_ROWS, age_ms=0)
    mgr._workers["local"] = worker
    if wire_provider:
        adapter = _install(monkeypatch, engine)
        # The broker a claim swaps through carries the same real adapter, so the
        # candidate filter sees it (an empty adapters dict would refuse the claim
        # before any unload is attempted).
        if broker is None:
            broker = FakeBroker(engine, adapters={"strata-default": adapter})
        elif not broker.adapters:
            broker.adapters = {"strata-default": adapter}
        # the manager awaits the provider; an async callable returning the broker
        mgr._broker_provider = _const(broker)
    return mgr


def _const(value):
    async def _get():
        return value
    return _get


# --------------------------------------------------------------------------
# Scenario 1: an idle resident engine is unloaded for real and the claim granted.
# --------------------------------------------------------------------------
async def test_idle_engine_is_unloaded_for_real_and_claim_granted(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None, "an idle engine must be unloaded so the claim is granted"
    assert engine.state == "unloaded", "the claim must actually stop the engine, not just name it"
    assert engine.used_mb == BASE_USED_MB, "the card's memory must really be freed"
    assert len(engine.unload_calls) == 1, "the engine is unloaded exactly once"
    holder = engine.unload_calls[0].get("holder", "")
    assert holder.startswith("claim-"), f"the unload uses a claim-scoped holder, got {holder!r}"
    assert lease.swap_engine == "strata-default", "the lease names the engine it unloaded"


# --------------------------------------------------------------------------
# Scenario 2: an engine held by a job is never touched - the claim is refused.
# --------------------------------------------------------------------------
async def test_busy_engine_is_never_touched_and_claim_refused(monkeypatch):
    engine = FakeEngine(loaded=True, holder="job-123")
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is None, "an engine held by a job must not be unloaded for a lease"
    assert engine.unload_calls == [], "a busy engine must never be touched"
    assert engine.state == "ready", "the engine keeps running"
    assert engine.holder == "job-123", "the job keeps its hold"


# --------------------------------------------------------------------------
# Scenario 3: an unload that runs out of time refuses - no lease, no reload.
# --------------------------------------------------------------------------
async def test_too_slow_unload_refuses_without_a_lease_or_reload(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None, unload_delay_s=30.0)
    mgr = _mgr(engine, monkeypatch, broker=FakeBroker(engine, unload_timeout_s=0.5))
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is None, "an unload that runs out of time refuses the claim"
    assert mgr.find_existing_lease("local:gpu-cuda-0") is None, "no lease is left behind"
    assert engine.load_calls == [], "the claim never reloads the engine; its next user does"


# --------------------------------------------------------------------------
# Scenario 4: an unload that answers ok but leaves the memory used refuses.
# --------------------------------------------------------------------------
async def test_unload_ok_but_memory_stays_used_refuses(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None, unload_leaves_memory=True)
    mgr = _mgr(engine, monkeypatch)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is None, "a claim is granted only on MEASURED free memory; the card still reads full"
    assert engine.state == "unloaded", "the unload did happen; it is the measurement that refuses"


# --------------------------------------------------------------------------
# Scenario 5: two claims at once - exactly one wins, the engine is unloaded once.
# --------------------------------------------------------------------------
async def test_two_claims_at_once_exactly_one_wins(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    a, b = await asyncio.gather(
        mgr.claim_lease("local:gpu-cuda-0", caller="a", ttl_seconds=1800, required_vram_mb=6000),
        mgr.claim_lease("local:gpu-cuda-0", caller="b", ttl_seconds=1800, required_vram_mb=6000),
    )
    granted = [lease for lease in (a, b) if lease is not None]
    assert len(granted) == 1, f"exactly one of two concurrent claims wins, got {len(granted)}"
    assert len(engine.unload_calls) == 1, "the engine is unloaded exactly once, not twice"


# --------------------------------------------------------------------------
# Scenario 6: the broker was never built since the start - the claim builds it.
# --------------------------------------------------------------------------
async def test_claim_builds_the_broker_when_none_exists_since_start(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch, wire_provider=False)
    built: list[bool] = []

    async def _provider():
        built.append(True)
        adapter = _install(monkeypatch, engine)
        return FakeBroker(engine, adapters={"strata-default": adapter})

    mgr._broker_provider = _provider
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert built, "a claim after a restart must build the broker on demand, not refuse"
    assert lease is not None, "the claim is granted once the broker is built"
    assert engine.state == "unloaded"


# --------------------------------------------------------------------------
# Review BLOCKER (17640): the "engine taOS cannot unload" refusal must come from
# restart_support, not from the worker filter. Under round 5 a worker card is
# refused wholesale (ruling limit 5), so the unloadability filter is only exercised
# on the controller's OWN card: a comfyui engine with no engine-ctl (restart_support
# False) passes the worker filter and must still be refused BECAUSE it cannot be
# unloaded. This test passes on 532b98ab8 AND after the implementation, but it
# FAILS if the restart_support guard in the candidate filter is deleted (the engine
# would then be treated as a candidate and unloaded) - the mutation the review
# demanded be caught.
# --------------------------------------------------------------------------
class _UnstoppableEngine:
    """A loaded engine taOS cannot unload: no engine-ctl (restart_support False)."""

    def __init__(self):
        self.spec = EngineSpec(name="hand-run", kind="comfyui", url="http://comfy.test:30188",
                               gpu="0", exclusive=True, default=False, worker=None)
        self.unload_calls: list[dict] = []

    async def status(self):
        return {"state": "ready", "held": False, "holder": None,
                "card": {"used_mib": ENGINE_USED_MB, "total_mib": TOTAL_MB}}

    async def unload(self, **kw):
        self.unload_calls.append(kw)
        return {}


async def test_engine_without_an_engine_ctl_is_refused_on_its_own_card(monkeypatch):
    engine = FakeEngine(loaded=True, holder=None)
    mgr = _mgr(engine, monkeypatch)
    unstoppable = _UnstoppableEngine()
    # the one candidate source is an engine taOS cannot unload, on the right card
    mgr._broker_provider = _const(FakeBroker(engine, adapters={"hand-run": unstoppable}))
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is None, "an engine taOS cannot unload must not free its memory"
    assert unstoppable.unload_calls == [], (
        "the refusal must come from restart_support, not from unloading the engine")


# --------------------------------------------------------------------------
# Review NIT (17640): the internal _sampled_at must not leak into the response.
# --------------------------------------------------------------------------
async def test_claim_response_device_carries_no_internal_sampling_key(monkeypatch):
    mgr = _mgr(FakeEngine(loaded=False), monkeypatch)
    worker = mgr._workers["local"]
    from tinyagentos.cluster.gpu_devices import apply_device_report
    # a card with plenty free: the plain path stores the device it admitted against
    apply_device_report(worker, [{"id": "gpu-cuda-0", "uuid": GPU_UUID, "vendor": "nvidia",
                                  "index": 0, "name": "RTX 4090", "total_mb": TOTAL_MB,
                                  "used_mb": 431, "free_mb": 24145, "measured": True}], age_ms=0)
    lease = await mgr.claim_lease("local:gpu-cuda-0", caller="bench",
                                  ttl_seconds=1800, required_vram_mb=6000)
    assert lease is not None
    assert lease.device is not None
    assert "_sampled_at" not in lease.device, (
        "the internal sampling timestamp must not be exposed in the claim response")
