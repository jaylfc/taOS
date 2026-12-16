"""Shared builders for the placement tests: two cards (3090 on index 0, 3060 on index 1)."""
from __future__ import annotations

from helpers.gpu_queue_fakes import COMFY, STRATA, World, install
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.broker import BrokerTimings, GpuBroker
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_placement_store import GpuPlacementStore
from tinyagentos.gpu_probe import GpuDevice

GPU1 = "GPU-3060-uuid"
FAST = BrokerTimings(poll_s=0.01, ready_timeout_s=5, free_timeout_s=2, vram_timeout_s=2,
                     hold_margin_s=60, renew_every_s=0.05)
FAST.blocked_poll_s = 0.05  # attribute set, so the module imports on a base without the field


class Posted:
    def __init__(self):
        self.items = []

    async def __call__(self, job, image_bytes):
        self.items.append((job, image_bytes))


def two_card_probe(world: World):
    def probe():
        first = world.probe()
        return [*first, GpuDevice(uuid=GPU1, index=1, name="RTX 3060", total_mb=12288, used_mb=500)]
    return probe


def adapter_calls(world: World) -> list:
    return [c for c in world.calls if c[0] != "probe"]


async def make_broker(tmp_path, monkeypatch, world, *, engine_pin=("0",), checkpoints=None):
    """Broker with the engine pinned, an unmanaged ComfyUI on card 0 and Strata exclusive on card 0."""
    install(monkeypatch, world)
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    if engine_pin is not None:
        await ps.set("engine", "comfyui", list(engine_pin))
    strata = StrataCtlAdapter(EngineSpec("strata", "strata-ctl", STRATA, "STRATA_TOK", "0", True, True),
                              token="tok-strata", poll_s=0.01)
    comfy = ComfyUIAdapter(EngineSpec("comfyui", "comfyui", COMFY, None, "0", False, False), poll_s=0.01)
    broker = GpuBroker(store=qs, placement=ps, adapters={"strata": strata, "comfyui": comfy},
                       probe=two_card_probe(world), image_engine="comfyui", default_engine="strata",
                       poster=Posted(), timings=FAST)
    return broker, qs, ps
