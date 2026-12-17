"""GPU queue: a GUI GPU app (ComfyUI Desktop) renders behind the queue.

A GUI app render request submitted through its local API becomes a queue job.
When the chat engine (Strata) is resident and fills the card, the job takes
the swap path (unload the chat engine, render, reload it) instead of running
straight into an OOM. The app's placement is read from the broker store, and
the app takes a lease on its placed card while it holds VRAM during the
render. No biggest-card default: the store's placement decides the card.
"""

from __future__ import annotations

import pytest

from helpers.gpu_queue_fakes import COMFY, GPU0, STRATA, World, install
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.broker import BrokerTimings, GpuBroker
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_placement_store import GpuPlacementStore

FAST = BrokerTimings(
    poll_s=0.01, ready_timeout_s=5, free_timeout_s=2, vram_timeout_s=2, hold_margin_s=60, renew_every_s=0.05
)


class Posted:
    def __init__(self):
        self.items = []

    async def __call__(self, job, image_bytes):
        self.items.append((job, image_bytes))


async def _make(tmp_path, monkeypatch, world):
    install(monkeypatch, world)
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    # the GUI app is placed on card 0 by the broker store, not a biggest-card default
    await ps.set("engine", "comfyui", ["0"])
    await ps.set("app", "image-gen", ["0"])
    strata = StrataCtlAdapter(
        EngineSpec("strata", "strata-ctl", STRATA, "STRATA_TOK", "0", True, True), token="tok-strata", poll_s=0.01
    )
    comfy = ComfyUIAdapter(EngineSpec("comfyui", "comfyui", COMFY, None, "0", False, False), poll_s=0.01)
    broker = GpuBroker(
        store=qs,
        placement=ps,
        adapters={"strata": strata, "comfyui": comfy},
        probe=world.probe,
        image_engine="comfyui",
        default_engine="strata",
        poster=Posted(),
        timings=FAST,
    )
    return broker, qs


@pytest.mark.asyncio
async def test_gui_render_while_chat_resident_swaps_and_leases(tmp_path, monkeypatch):
    """Strata fills card 0; a GUI app render swaps it out and takes a lease."""
    w = World()  # strata ready and resident: 21000+ MiB of 24576 on card 0
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None, agent=None, app="image-gen")
    await broker.run_job(job_id)

    job = await qs.get_job(job_id)
    assert job["status"] == "done", job

    # the swap path ran: the resident chat engine was unloaded, not left to OOM beside the render
    steps = [
        c[:2]
        for c in w.calls
        if c[:2]
        in {("strata", "unload"), ("comfy", "prompt"), ("comfy", "free"), ("strata", "load"), ("strata", "ready")}
    ]
    assert ("strata", "unload") in steps, steps

    # placement read from the broker store: the job ran on the app's placed card
    assert job["device"] == GPU0, job

    # a lease is taken on the app's placed card while the app holds VRAM during the render
    events = await qs.events(job_id)
    leases = [e for e in events if e["state"] == "lease_taken"]
    assert leases, [e["state"] for e in events]
    assert leases[0]["detail"]["app"] == "image-gen"
    assert leases[0]["detail"]["device"] == GPU0
