"""tsk-nu7htk: GPU lease admission must not count a swappable resident engine
as used memory.

A card whose memory is held by a resident engine that the queue would swap out
(an exclusive or default gpu_engines entry with an engine-ctl that can unload
it) reads as almost full, so an honest VRAM claim gets 409 and holders work
around it with vram_mb: 1. Admission must distinguish memory held by a
swappable resident engine from memory held by another lease holder: a claim may
be admitted "with swap" and the response names the engine that would be
unloaded. The claim itself unloads nothing (the queue does that).

These tests drive the real ClusterManager.claim_lease and the renew/claim
routes. They pass engine specs the way the route will once it wires them from
app.state.gpu_broker.
"""

from __future__ import annotations

import time

import pytest

from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo
from tinyagentos.gpu_broker.registry import EngineSpec

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(20)]

# A 24 GB card with 484 MiB free: a resident engine holds the rest.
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


def _swappable_engine() -> EngineSpec:
    """An exclusive default engine with an engine-ctl that can unload it.

    Round 2 (lead 17491): the engine is hosted on the worker the claim names
    ("gpu-node") and states the memory it really holds (memory_mib), so the
    corrected admission (a None-worker engine is the controller's own; only the
    engine's real figure is reclaimable) admits the claim. Round 1 left these
    unset, which the corrected logic refuses by design.
    """
    return EngineSpec(
        name="strata-default", kind="strata-ctl", url="http://x:8080",
        gpu="0", exclusive=True, default=True, worker="gpu-node", memory_mib=24000,
    )


def _non_swappable_engine() -> EngineSpec:
    """An engine with no engine-ctl that can unload it (restart_support False)."""
    return EngineSpec(
        name="hand-run", kind="comfyui", url="http://x:8188",
        gpu="0", exclusive=True, default=False,
    )


class _LoadedAdapter:
    """A swap candidate: an engine whose status() reports it loaded and holding
    ``resident_mb`` (tsk-nu7htk round 3 reads the resident size from status().card,
    not from memory_mib). The card match is by the spec's gpu field.
    """

    def __init__(self, spec: EngineSpec, resident_mb: int):
        self.spec = spec
        self._resident_mb = resident_mb

    async def status(self) -> dict:
        return {"state": "ready", "held": True, "holder": "job",
                "card": {"used_mib": self._resident_mb, "total_mib": 24576}}


def _mgr_with_card(engine_specs) -> ClusterManager:
    """A manager whose one provider (tsk-nu7htk round 3) offers the specs as
    loaded adapters, so the swap admission reads a real engine status. The
    resident figure is the card's used memory (24092): the resident engine holds
    the card, so the honest claim is covered without over-claiming.
    """
    mgr = ClusterManager()
    w = _worker()
    from tinyagentos.cluster.gpu_devices import apply_device_report
    apply_device_report(w, CARD_ROWS, age_ms=0)
    mgr._workers["gpu-node"] = w
    mgr._engine_provider = lambda: [_LoadedAdapter(s, 24092) for s in engine_specs]
    return mgr


async def test_claim_admitted_with_swap_when_swappable_engine_holds_card():
    """(a) a 6000 MiB claim on a card filled by a swappable default engine is
    admitted, and the lease records which engine would be unloaded."""
    mgr = _mgr_with_card([_swappable_engine()])
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is not None, "a swappable resident engine must not block an honest claim"
    assert getattr(lease, "swap_engine", None) == "strata-default"


async def test_claim_refused_when_another_lease_holds_card():
    """(b) the same claim on a card filled by another lease holder is refused,
    even with a swappable engine configured (the holder is not swappable)."""
    mgr = _mgr_with_card([_swappable_engine()])
    # Another lease already holds the card's memory.
    first = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="holder", ttl_seconds=1800,
        required_vram_mb=24000,
    )
    assert first is not None
    # A second honest claim is refused: the card is held by a lease, not a
    # swappable engine.
    second = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert second is None, "a card held by another lease must refuse a second claim"


async def test_claim_not_admitted_when_engine_cannot_be_unloaded():
    """(c) a card filled by an engine with no engine-ctl is NOT admitted with
    swap: nothing can unload it, so the memory really is used."""
    mgr = _mgr_with_card([_non_swappable_engine()])
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is None, "an engine taOS cannot unload must not free its memory"


async def test_claim_response_device_is_set():
    """(d) the claim response names the device it resolved to (never null when
    the worker reports cards)."""
    mgr = _mgr_with_card([_swappable_engine()])
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=100,
    )
    assert lease is not None
    # The lease carries the resolved per-card device, not None.
    assert getattr(lease, "device", None) is not None

async def test_claim_route_reports_swap_engine_and_device(client, app):
    """(route) a claim on a card held by a swappable engine returns 200 with
    swap_engine named and device set, end to end through the real route."""
    from test_leases import _heartbeat, _register_worker
    from types import SimpleNamespace

    key = await _register_worker(
        client, app, "gpu-node", "http://10.0.0.9:9000",
        capabilities=["llm-chat"],
        hardware={"gpu": {"model": "RTX 4090", "vram_mb": 24576}},
    )
    # A heartbeat whose per-card row reads 484 MiB free (a resident engine
    # holds the rest of the 24 GB card).
    await _heartbeat(
        client, key, "gpu-node", free_vram_mb=484, used_vram_mb=24092,
        resources=["gpu-cuda-0"],
        gpu_devices=[{
            "id": "gpu-cuda-0", "uuid": "GPU-aaaa", "vendor": "nvidia", "index": 0,
            "name": "RTX 4090", "total_mb": 24576, "used_mb": 24092, "free_mb": 484,
            "measured": True,
        }],
        gpu_devices_age_ms=0,
    )
    # A swappable exclusive default engine on that card, with an engine-ctl.
    # tsk-nu7htk round 3: the provider reads the broker's adapters at claim time,
    # so the adapter reports its own loaded status (resident size from status().card).
    async def _loaded_status():
        return {"state": "ready", "held": True, "holder": "job",
                "card": {"used_mib": 24092, "total_mib": 24576}}

    app.state.gpu_broker = SimpleNamespace(adapters={
        "strata-default": SimpleNamespace(spec=_swappable_engine(), status=_loaded_status),
    })

    auth = {"Authorization": f"Bearer {app.state.auth.get_local_token()}"}
    resp = await client.post("/api/cluster/leases/claim", headers=auth, json={
        "resource_id": "gpu-node:gpu-cuda-0",
        "caller": "bench", "ttl_seconds": 1800, "required_vram_mb": 6000,
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["swap_engine"] == "strata-default"
    assert body["device"] is not None
    await app.state.cluster_pairing.close()

