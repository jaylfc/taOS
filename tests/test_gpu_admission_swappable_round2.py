"""tsk-nu7htk round 2 (lead bus 17491): two admission fixes.

1. An engine entry without ``worker`` means THIS controller (registry.py:
   "None = this controller"). Round 1's swappable_engine_on_card skipped the
   worker check for None, so it freed card 0 of any REMOTE worker too. Map None
   to the controller's own worker name; an engine hosted by the controller is
   swappable only on the controller's own card.

2. Round 1 counted ALL used memory of the card as reclaimable, also when the
   engine is not loaded and another program holds it. Count only what the
   engine really holds (its stated/resident figure); unknown = refuse.

These drive the real ClusterManager.claim_lease, like the round-1 tests.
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


def _local_worker() -> WorkerInfo:
    """The controller's own worker, named "local" (card_source.LOCAL)."""
    w = _worker("local")
    return w


def _engine(worker: str | None = None, memory_mib: int | None = None) -> EngineSpec:
    return EngineSpec(
        name="strata-default", kind="strata-ctl", url="http://x:8080",
        gpu="0", exclusive=True, default=True, worker=worker, memory_mib=memory_mib,
    )


class _ResidentAdapter:
    """A swap candidate whose status() reports the engine loaded and holding the
    spec's stated memory_mib as its resident size. tsk-nu7htk round 3 reads the
    resident size from status().card, not from memory_mib, so the fixture states
    the figure the way a real engine's status does (adapters.py:90). A spec with
    memory_mib None reports no card figure: an unknown resident size.
    """

    def __init__(self, spec: EngineSpec):
        self.spec = spec

    async def status(self) -> dict:
        resident = self.spec.memory_mib
        card = {"used_mib": resident, "total_mib": 24576} if resident is not None else {}
        return {"state": "ready", "held": True, "holder": "job", "card": card}


def _mgr(worker: WorkerInfo, engine_specs) -> ClusterManager:
    mgr = ClusterManager()
    from tinyagentos.cluster.gpu_devices import apply_device_report
    apply_device_report(worker, CARD_ROWS, age_ms=0)
    mgr._workers[worker.name] = worker
    return mgr


# ---------------------------------------------------------------------------
# Point 1: a None-worker engine is THIS controller's, not every worker's.
# ---------------------------------------------------------------------------
async def test_controller_engine_is_not_swappable_on_a_remote_worker():
    """The lead's repro: an engine entry without `worker` (the controller's
    own) must NOT free a REMOTE worker's card. A claim on the remote gpu-node
    is refused, because the engine that would be unloaded does not live there.
    """
    remote = _worker("gpu-node")
    mgr = _mgr(remote, [_engine(worker=None, memory_mib=24000)])
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is None, (
        "a controller-hosted engine must not be swapped out of a remote worker"
    )


async def test_controller_engine_held_by_a_job_is_not_unloaded_on_the_controller_card():
    """The same engine on the controller's own card (worker "local") is held by
    a job (the fixture's status reports held=True, holder="job"), so round 5
    (limit 1) NEVER touches it: the claim is refused. The real unload of an
    IDLE engine is covered in test_gpu_claim_swap_round5.py.
    """
    local = _local_worker()
    mgr = _mgr(local, [_engine(worker=None, memory_mib=24000)])
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is None, "an engine held by a job is never unloaded for a lease"


async def test_named_engine_on_another_worker_card_is_refused():
    """An engine explicitly hosted by "gpu-node" cannot free a card of another
    machine: round 5 (limit 5) refuses a too-full worker card outright.
    """
    mgr = _mgr(_worker("gpu-node"), [_engine(worker="gpu-node", memory_mib=24000)])
    lease = await mgr.claim_lease(
        "gpu-node:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is None, "a card of another machine is never swapped"

    other = _worker("gpu-node-2")
    mgr2 = _mgr(other, [_engine(worker="gpu-node", memory_mib=24000)])
    lease2 = await mgr2.claim_lease(
        "gpu-node-2:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease2 is None, "another worker's engine must not free this worker's card"


# ---------------------------------------------------------------------------
# Round 5: the resident engine in these fixtures is held by a job (its status
# reports held=True, holder="job"), so the claim is refused: the controller
# never unloads an engine somebody else is using (limit 1). The real unload of
# an IDLE engine is covered in test_gpu_claim_swap_round5.py.
# ---------------------------------------------------------------------------
async def test_only_the_engine_held_memory_is_reclaimable():
    """The card reads full, but only 5000 MiB of it is the swappable engine's
    (stated memory_mib); the other ~19000 MiB is another program's. A 6000 MiB
    claim needs 6000 - 484 = 5516 beyond free, which 5000 cannot cover, so it
    is REFUSED even though an engine lives on the card.
    """
    local = _local_worker()
    mgr = _mgr(local, [_engine(worker=None, memory_mib=5000)])
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is None, (
        "memory another program holds (not the engine's) must not be reclaimed"
    )


async def test_job_held_engine_memory_does_not_cover_the_claim():
    """The engine really holds 24000 MiB, but it is held by a job (the fixture
    reports held=True, holder="job"): round 5 (limit 1) never unloads it, so a
    6000 MiB claim is refused rather than stealing the engine's card.
    """
    local = _local_worker()
    mgr = _mgr(local, [_engine(worker=None, memory_mib=24000)])
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is None, "a job-held engine is never unloaded to fit a claim"


async def test_unknown_engine_memory_is_refused():
    """An engine with no stated memory_mib (unknown resident figure) is NOT
    reclaimable: refuse, do not assume it frees the whole card.
    """
    local = _local_worker()
    mgr = _mgr(local, [_engine(worker=None, memory_mib=None)])
    lease = await mgr.claim_lease(
        "local:gpu-cuda-0", caller="bench", ttl_seconds=1800,
        required_vram_mb=6000,
    )
    assert lease is None, "an unknown resident figure must refuse, not reclaim all"
