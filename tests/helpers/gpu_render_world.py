"""A broker with strata, ComfyUI and a blender engine in the stand-in world, for the render tests."""
from __future__ import annotations

import importlib

from helpers.gpu_render_fakes import BLENDER, COMFY, STRATA, TOKEN, install
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.broker import BrokerTimings, GpuBroker
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_placement_store import GpuPlacementStore

FAST = BrokerTimings(poll_s=0.01, ready_timeout_s=5, free_timeout_s=2, vram_timeout_s=2, hold_margin_s=60,
                     renew_every_s=0.05, blocked_poll_s=0.01)
SCENE = b"BLENDER-v502 a small scene"


class _Late:
    """A module read on first use, so that each test fails on its own where it is missing."""

    def __init__(self, name):
        self.__dict__["_name"] = name

    def __getattr__(self, key):
        return getattr(importlib.import_module(self._name), key)

    def __setattr__(self, key, value):
        setattr(importlib.import_module(self._name), key, value)

    def __delattr__(self, key):
        delattr(importlib.import_module(self._name), key)


render = _Late("tinyagentos.gpu_broker.render")
blender_adapter = _Late("tinyagentos.gpu_broker.blender_adapter")


async def _make(tmp_path, monkeypatch, world, *, gpu="0", db="q.db"):
    install(monkeypatch, world)
    qs = QueueStore(tmp_path / db)
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    await ps.set("engine", "comfyui", ["0"])
    adapters = {
        "strata": StrataCtlAdapter(EngineSpec("strata", "strata-ctl", STRATA, "S", "0", True, True),
                                   token="tok-strata", poll_s=0.01),
        "comfyui": ComfyUIAdapter(EngineSpec("comfyui", "comfyui", COMFY, None, "0"), poll_s=0.01),
        "blender": blender_adapter.BlenderCtlAdapter(EngineSpec("blender", "blender", BLENDER, "B", gpu), token=TOKEN),
    }

    async def poster(job, image):
        return None

    broker = GpuBroker(store=qs, placement=ps, adapters=adapters, probe=world.probe, image_engine="comfyui",
                       default_engine="strata", poster=poster, timings=FAST, results_dir=tmp_path / "results")
    return broker, qs


async def _submit(broker, *, first=1, last=3, max_run_s=3600, **kw) -> str:
    job_id = render.new_job_id()
    render.scene_path(broker, job_id).parent.mkdir(parents=True, exist_ok=True)
    render.scene_path(broker, job_id).write_bytes(SCENE)
    settings = {"first": first, "last": last, "width": 64, "height": 64, "samples": 4, "format": "png",
                "memory_mib": 2000, "max_run_s": max_run_s}
    await render.submit(broker, job_id=job_id, settings=settings, agent=kw.get("agent"),
                        user_id=kw.get("user_id", "u1"), band=3)
    return job_id


def _steps(world):
    keep = {("strata", "unload"), ("blender", "scene"), ("blender", "start"), ("blender", "done"),
            ("blender", "stop"), ("strata", "load"), ("strata", "ready")}
    return [c[:2] for c in world.calls if c[:2] in keep]


def _frames(broker, job_id):
    return sorted(p.name for p in render.frames_dir(broker, job_id).glob("frame_*"))


def _reloaded(world):
    return world.strata == "ready" and world.holder is None and not world.rendering
