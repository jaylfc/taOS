"""tsk-m3lqio: hardware.gpu must be the primary COMPUTE GPU, not the first by PCI.

On a mixed machine (Intel iGPU at 0000:00:02.0 + an NVIDIA discrete card) the
old ``detect_hardware`` set ``gpu = all_gpus[0]`` and ``_detect_gpus`` sorts by
PCI address, so the iGPU won and every reader of ``hardware["gpu"]`` (tier id,
VRAM accounting, gpu type) mis-tiered the worker. The fix is ``primary_gpu``:
an entry with cuda/rocm/apple beats one without, then larger vram_mb, then the
existing list order; the controller also normalises a worker's stored hardware
so an OLD worker that still sends the iGPU as ``gpu`` is corrected on ingest.

These tests are RED on origin/dev (no ``primary_gpu``; ``detect_hardware`` still
picks the iGPU; the manager stores the worker's own ``gpu``). The test file is
new because tests/test_hardware.py is at its size baseline.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict

import pytest

from tinyagentos import hardware as hw
from tinyagentos.hardware import GpuInfo, detect_hardware
from tinyagentos.cluster.capabilities import worker_tier_id
from tinyagentos.cluster.manager import ClusterManager
from tinyagentos.cluster.worker_protocol import WorkerInfo


# ── the mixed machine the card measured (an Intel iGPU + two NVIDIA cards) ──

def _gpu(type_: str, model: str, vram_mb: int, *, cuda=False, rocm=False,
         vulkan=False, pci="") -> GpuInfo:
    g = GpuInfo()
    g.type = type_
    g.model = model
    g.vram_mb = vram_mb
    g.cuda = cuda
    g.rocm = rocm
    g.vulkan = vulkan
    g.pci_address = pci
    return g


_MIXED = [
    # PCI order is what _detect_gpus returns: the iGPU sorts first.
    _gpu("intel", "Intel UHD Graphics 750", 0, vulkan=True, pci="0000:00:02.0"),
    _gpu("nvidia", "NVIDIA GeForce RTX 3090", 24576, cuda=True, vulkan=True, pci="0000:01:00.0"),
    _gpu("nvidia", "NVIDIA GeForce RTX 3060", 12288, cuda=True, vulkan=True, pci="0000:0a:00.0"),
]


# ── primary_gpu (the new helper) ───────────────────────────────────────────

def test_primary_gpu_picks_the_compute_card_over_the_igpu():
    """intel iGPU + RTX 3090 + RTX 3060 -> the 3090 (compute beats iGPU, then VRAM)."""
    from tinyagentos.hardware import primary_gpu
    dicts = [asdict(g) for g in _MIXED]
    picked = primary_gpu(dicts)
    assert picked["model"] == "NVIDIA GeForce RTX 3090"
    assert picked["cuda"] is True


def test_primary_gpu_intel_only_stays_intel():
    """intel only -> intel (no compute card to prefer)."""
    from tinyagentos.hardware import primary_gpu
    intel = [_gpu("intel", "Intel UHD Graphics 750", 0, vulkan=True, pci="0000:00:02.0")]
    picked = primary_gpu([asdict(g) for g in intel])
    assert picked["type"] == "intel"


def test_primary_gpu_larger_vram_wins_among_compute_cards():
    """two nvidia 12 GB + 24 GB in reverse PCI order -> the 24 GB card."""
    from tinyagentos.hardware import primary_gpu
    gpus = [
        _gpu("nvidia", "NVIDIA GeForce RTX 3060", 12288, cuda=True, vulkan=True, pci="0000:0a:00.0"),
        _gpu("nvidia", "NVIDIA GeForce RTX 3090", 24576, cuda=True, vulkan=True, pci="0000:01:00.0"),
    ]
    picked = primary_gpu([asdict(g) for g in gpus])
    assert picked["model"] == "NVIDIA GeForce RTX 3090"
    assert picked["vram_mb"] == 24576


def test_primary_gpu_empty_returns_empty_dict():
    from tinyagentos.hardware import primary_gpu
    assert primary_gpu([]) == {}


def test_primary_gpu_tie_keeps_existing_list_order():
    """two identical compute cards -> the first in list order (stable)."""
    from tinyagentos.hardware import primary_gpu
    gpus = [
        _gpu("nvidia", "RTX 3090 A", 24576, cuda=True, vulkan=True, pci="0000:01:00.0"),
        _gpu("nvidia", "RTX 3090 B", 24576, cuda=True, vulkan=True, pci="0000:02:00.0"),
    ]
    picked = primary_gpu([asdict(g) for g in gpus])
    assert picked["model"] == "RTX 3090 A"


# ── detect_hardware uses primary_gpu for gpu= ──────────────────────────────

def _stub_detect(monkeypatch, gpus):
    """Make _detect_gpus return *gpus* (list[GpuInfo]) so detect_hardware's
    gpu= selection is what we exercise, without touching the host."""
    monkeypatch.setattr(hw, "_detect_gpus", lambda: list(gpus))
    monkeypatch.setattr(hw, "_detect_cpu", lambda: hw.CpuInfo(arch="x86_64", model="test", cores=8))
    monkeypatch.setattr(hw, "_detect_npu", lambda: hw.NpuInfo())


def test_detect_hardware_gpu_is_the_compute_card(monkeypatch):
    _stub_detect(monkeypatch, _MIXED)
    profile = detect_hardware()
    assert profile.gpu.model == "NVIDIA GeForce RTX 3090"
    # gpus keeps its content and PCI order (gpu_device_probe indices depend on it)
    assert [g.model for g in profile.gpus] == [g.model for g in _MIXED]


def test_detect_hardware_mixed_case_tiers_as_cuda(monkeypatch):
    """asdict(detect_hardware()) of the mixed case -> worker_tier_id starts x86-cuda-."""
    _stub_detect(monkeypatch, _MIXED)
    profile = detect_hardware()
    hardware = asdict(profile)
    tier = worker_tier_id(hardware)
    assert tier.startswith("x86-cuda-"), tier


# ── controller side: an OLD worker sending the iGPU is corrected on ingest ──

def _old_worker_payload():
    """An OLD worker (runs pre-fix code) sends hardware.gpu = the iGPU and
    hardware.gpus = the three real cards, exactly as a mixed host reports."""
    return {
        "cpu": {"arch": "x86_64", "model": "Intel", "cores": 16, "soc": ""},
        "ram_mb": 131072,
        "npu": {"type": "none", "device": "", "tops": 0, "cores": 0},
        "gpu": asdict(_MIXED[0]),  # the iGPU, the bug
        "gpus": [asdict(g) for g in _MIXED],
        "disk": {"total_gb": 0, "free_gb": 0, "type": ""},
        "os": {"distro": "linux", "kernel": "x"},
    }


def test_register_normalises_old_worker_gpu_to_compute_card():
    async def run():
        mgr = ClusterManager()
        info = WorkerInfo(name="w1", url="http://w1:9000", platform="linux",
                          hardware=_old_worker_payload())
        ok, reason = await mgr.register_worker(info)
        assert ok, reason
        stored = mgr._workers["w1"].hardware
        assert stored["gpu"]["model"] == "NVIDIA GeForce RTX 3090"
        tier = worker_tier_id(stored)
        assert tier.startswith("x86-cuda-"), tier
    asyncio.run(run())


def test_heartbeat_normalises_old_worker_gpu_to_compute_card():
    async def run():
        mgr = ClusterManager()
        info = WorkerInfo(name="w1", url="http://w1:9000", platform="linux",
                          hardware=_old_worker_payload())
        await mgr.register_worker(info)
        # a fresh heartbeat from the same OLD worker, still sending the iGPU
        mgr.heartbeat("w1", hardware=_old_worker_payload())
        stored = mgr._workers["w1"].hardware
        assert stored["gpu"]["model"] == "NVIDIA GeForce RTX 3090"
        assert worker_tier_id(stored).startswith("x86-cuda-")
    asyncio.run(run())


def test_worker_without_gpus_list_is_left_untouched():
    """a worker that sends only hardware.gpu (no gpus list) is not rewritten."""
    async def run():
        mgr = ClusterManager()
        hw_payload = {"cpu": {"arch": "x86_64"}, "ram_mb": 16384,
                      "gpu": {"type": "nvidia", "model": "RTX 3090", "cuda": True,
                              "vram_mb": 24576}, "gpus": []}
        info = WorkerInfo(name="w1", url="http://w1:9000", platform="linux",
                          hardware=hw_payload)
        await mgr.register_worker(info)
        stored = mgr._workers["w1"].hardware
        assert stored["gpu"]["model"] == "RTX 3090"
    asyncio.run(run())


@pytest.mark.parametrize("gpus", [
    [{"type": "nvidia", "cuda": True, "vram_mb": None}, {"type": "nvidia", "cuda": True, "vram_mb": 8192}],
    [{"type": "nvidia", "cuda": True, "vram_mb": "24576"}, {"type": "nvidia", "cuda": True, "vram_mb": 8192}],
    ["not a card", None, {"type": "nvidia", "cuda": True, "vram_mb": 8192}],
])
def test_a_worker_with_odd_card_entries_can_still_register_and_beat(gpus):
    """Workers send this, so nothing in it may stop the controller."""
    async def run():
        mgr = ClusterManager()
        info = WorkerInfo(name="w1", url="http://w1:9000", platform="linux", hardware={"gpu": {}, "gpus": gpus})
        ok, reason = await mgr.register_worker(info)
        assert ok, reason
        mgr.heartbeat("w1", hardware={"gpu": {}, "gpus": gpus})
        assert mgr._workers["w1"].hardware["gpu"]["vram_mb"] == 8192
    asyncio.run(run())


@pytest.mark.parametrize("gpus", [["not a card"], "text", {"a": 1}, 7])
def test_a_card_list_without_any_card_leaves_the_reported_gpu(gpus):
    from tinyagentos.cluster.gpu_normalise import normalize_primary_gpu
    assert normalize_primary_gpu({"gpu": {"type": "intel"}, "gpus": gpus})["gpu"] == {"type": "intel"}


@pytest.mark.parametrize("gpus", [[{}], [{"model": "RTX 3090"}], [{"type": "nvidia", "vram_mb": None}]])
def test_a_half_filled_list_keeps_the_card_the_worker_named(gpus):
    from tinyagentos.cluster.capabilities import worker_tier_id
    from tinyagentos.cluster.gpu_normalise import normalize_primary_gpu

    card = {"type": "nvidia", "cuda": True, "vram_mb": 24576, "model": "RTX 3090"}
    hw = {"cpu": {"arch": "x86_64"}, "ram_mb": 65536, "gpu": dict(card), "gpus": gpus}
    tier = worker_tier_id({**hw, "gpus": []})
    assert normalize_primary_gpu(hw)["gpu"] == card
    assert worker_tier_id(hw) == tier


@pytest.mark.parametrize("entry", [
    {},
    {"type": "none", "vram_mb": 24576},
    {"type": "nvidia", "cuda": True, "vram_mb": "24576"},
    {"type": "nvidia", "cuda": True, "vram_mb": -1},
    {"type": "nvidia", "cuda": True, "vram_mb": True},
    {"type": "nvidia", "cuda": True, "vram_mb": 24576.5},
])
def test_an_entry_that_is_no_sound_card_never_replaces_the_reported_one(entry):
    from tinyagentos.cluster.gpu_normalise import normalize_primary_gpu
    sent = {"type": "intel", "vulkan": True, "vram_mb": 0, "model": "Iris"}
    hardware = {"cpu": {"arch": "x86_64"}, "ram_mb": 65536, "gpu": dict(sent), "gpus": [entry]}
    before = worker_tier_id(hardware)
    assert normalize_primary_gpu(hardware)["gpu"] == sent
    assert worker_tier_id(hardware) == before


def test_a_sound_card_next_to_a_broken_entry_is_still_found():
    from tinyagentos.cluster.gpu_normalise import normalize_primary_gpu
    good = {"type": "nvidia", "cuda": True, "vram_mb": 12288}
    hardware = {"gpu": {"type": "intel", "vram_mb": 0}, "gpus": [{"type": "nvidia", "cuda": True, "vram_mb": "9"}, good]}
    assert normalize_primary_gpu(hardware)["gpu"] == good


@pytest.mark.parametrize("way", ["register", "heartbeat", "stored"])
def test_a_card_of_unknown_memory_does_not_break_the_resources(way):
    """The list entry wins over the Intel card and has no memory size."""
    from tinyagentos.capabilities import CapabilityChecker

    sent = {"gpu": {"type": "intel", "vram_mb": 0}, "gpus": [{"type": "nvidia", "cuda": True, "vram_mb": None}]}
    worker = WorkerInfo(name="w1", url="http://w1:9000", hardware={})

    async def run():
        mgr = ClusterManager()
        if way == "register":
            worker.hardware = dict(sent)
        await mgr.register_worker(worker)
        if way == "heartbeat":
            mgr.heartbeat("w1", hardware=dict(sent))
        if way == "stored":  # kept by a version that did not fill it in
            mgr._workers["w1"].hardware = {"gpu": sent["gpus"][0]}
        checker = CapabilityChecker(hw.HardwareProfile(), mgr)
        assert checker._get_total_resources()["vram_mb"] == 0
    asyncio.run(run())
