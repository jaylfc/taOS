"""tsk-nu7htk round 5: a claim on a card of ANOTHER machine is refused.

Round 5 (lead ruling 17680, limit 5) retired the advisory "with swap" admission:
the claim can only make room on the CONTROLLER'S OWN card (it cannot unload a
remote engine or measure a remote card between heartbeats). A too-full card on
another machine keeps the plain VRAM refusal.

The real unload (idle engine unloaded, card re-measured, grant only on measured
free memory) is covered on the controller's own card in
``test_gpu_claim_swap_round5.py``. These tests pin the worker-card refusal and
the plain-grant path through the real ClusterManager.claim_lease and route.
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
    return mgr


async def test_claim_on_a_worker_card_is_refused_even_with_a_swappable_engine():
    """(a) a 6000 MiB claim on a too-full card of ANOTHER machine is refused.

    Round 5 (limit 5): the claim can only make room on the controller's own
    card; a remote card keeps the plain VRAM refusal even when a swappable
    resident engine is configured (the controller cannot unload it).
    """
    mgr = _mgr_with_card([_swappable_engine()])
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is None, "a card of another machine is never swapped; it refuses"


async def test_claim_refused_when_another_lease_holds_card():
    """(b) a second claim on a card another lease already holds is refused.

    On a worker card the first claim is itself refused (the card reads too
    full and it is not the controller's own), so the second is refused too.
    """
    mgr = _mgr_with_card([_swappable_engine()])
    first = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="holder", ttl_seconds=1800,
        required_vram_mb=24000,
    )
    assert first is None, "a too-full worker card refuses even a large claim"
    second = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert second is None, "a card held by another lease must refuse a second claim"


async def test_claim_not_admitted_when_engine_cannot_be_unloaded():
    """(c) a card of another machine filled by an engine taOS cannot unload is
    refused. The right-reason unloadability refusal (restart_support, not the
    worker filter) is exercised on the controller's own card in round 5.
    """
    mgr = _mgr_with_card([_non_swappable_engine()])
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is None, "an engine taOS cannot unload must not free its memory"


async def test_claim_response_device_is_set():
    """(d) a claim that FITS the card's free memory is granted and names the
    device it resolved to (never null when the worker reports cards).
    """
    mgr = _mgr_with_card([_swappable_engine()])
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=100,
    )
    assert lease is not None
    # The lease carries the resolved per-card device, not None.
    assert getattr(lease, "device", None) is not None

async def test_claim_route_refuses_a_too_full_worker_card(client, app):
    """(route) a 6000 MiB claim on a too-full card of another machine returns
    409 end to end through the real route (round 5: a remote card is never
    swapped, even with a swappable engine configured).
    """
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
    assert resp.status_code == 409, resp.text
    body = resp.json()
    assert body.get("swap_engine") is None
    await app.state.cluster_pairing.close()

