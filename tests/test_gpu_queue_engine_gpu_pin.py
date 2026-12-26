"""GPU queue: a comfy-ctl engine's configured gpu is a hard constraint, not a hint.

With placement left ``any`` the broker must start a ComfyUI on the card its ``gpu``
names, never on a free card the ComfyUI container cannot see. A placement that
excludes that card fails at once with a plain reason.

Two cards: GPU0 RTX 3090 (card B) carries an exclusive Strata; GPU1 RTX 3060
(card A) is free. The comfyui engine has ctl_url and gpu "0" (card B).
"""
from __future__ import annotations

import asyncio

import pytest

from helpers.gpu_placement_helpers import FAST, Posted, adapter_calls, two_card_probe
from helpers.gpu_queue_fakes import COMFY, COMFYCTL, GPU0, STRATA, World, install
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.broker import GpuBroker
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_placement_store import GpuPlacementStore

S = dict(prompt="a fox", size="512x512", chat_ref=None, agent="ann")


async def _make(tmp_path, monkeypatch, world, *, placement=None):
    """Broker: two cards, Strata exclusive on GPU 0, a managed comfyui engine whose
    gpu is GPU 0. ``placement`` is None (left 'any') or a list of gpus to pin."""
    install(monkeypatch, world)
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    if placement is not None:
        await ps.set("engine", "comfyui", list(placement))
    strata = StrataCtlAdapter(EngineSpec("strata", "strata-ctl", STRATA, "STRATA_TOK", "0", True, True),
                              token="tok-strata", poll_s=0.01)
    comfy = ComfyUIAdapter(EngineSpec("comfyui", "comfyui", COMFY, None, "0", False, False,
                                      ctl_url=COMFYCTL, ctl_token_secret="C", label="ComfyUI"),
                           ctl_token="tok-comfyctl", poll_s=0.01)
    broker = GpuBroker(store=qs, placement=ps, adapters={"strata": strata, "comfyui": comfy},
                       probe=two_card_probe(world), image_engine="comfyui", default_engine="strata",
                       poster=Posted(), timings=FAST)
    return broker, qs, ps


async def _run_to_done(broker, qs, job_id):
    await broker.run_job(job_id)
    for _ in range(300):
        job = await qs.get_job(job_id)
        if job["status"] in ("done", "failed"):
            return job
        await asyncio.sleep(0.02)
    raise AssertionError(f"job stayed {job['status']}")


@pytest.mark.asyncio
async def test_engine_gpu_is_a_hard_constraint_when_placement_is_any(tmp_path, monkeypatch):
    """Placement 'any': the comfyui engine (gpu 0 = RTX 3090) must start on GPU 0,
    never on the free RTX 3060 (GPU 1) that has nothing exclusive on it."""
    w = World(managed=True)
    broker, qs, _ps = await _make(tmp_path, monkeypatch, w)  # no placement row: 'any'
    job_id = await broker.submit(**S)
    job = await _run_to_done(broker, qs, job_id)
    assert job["status"] == "done", job
    assert job["device"] == GPU0, job
    # GPU 0 holds the exclusive Strata: the job unloads it there and reloads it
    assert any(c[:2] == ("strata", "unload") for c in w.calls)
    assert any(c[:2] == ("strata", "load") for c in w.calls)
    assert any(c[:2] == ("comfyctl", "load") for c in w.calls)
    assert any(c[:2] == ("comfyctl", "unload") for c in w.calls)


@pytest.mark.asyncio
async def test_placement_that_excludes_the_engine_gpu_fails_with_a_reason(tmp_path, monkeypatch):
    """The engine's gpu (GPU 0 = RTX 3090) intersects with placement: a placement
    limited to GPU 1 refuses at once, naming both cards, and touches nothing."""
    w = World(managed=True)
    broker, qs, _ps = await _make(tmp_path, monkeypatch, w, placement=["1"])
    job_id = await broker.submit(**S)
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed", job
    assert job["error"] == "ComfyUI is limited to RTX 3060, but its engine runs on RTX 3090", job
    events = await qs.events(job_id)
    blocked = [e for e in events if e["state"] == "blocked"]
    assert blocked and blocked[0]["detail"]["reason"] == job["error"] and blocked[0]["detail"]["fatal"] is True
    assert adapter_calls(w) == []
