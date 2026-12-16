"""GPU queue: ComfyUI is started through comfy-ctl inside the swap window and stopped before Strata reloads.

Measured live (RTX 3090): ComfyUI cannot start while Strata is loaded, and /free
leaves ~386 MiB (the CUDA context) behind; only stopping the server returns it.
"""
from __future__ import annotations

import pytest

from helpers.gpu_queue_fakes import COMFY, COMFYCTL, STRATA, World, install
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.broker import BrokerTimings, GpuBroker
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec, parse_engine_specs
from tinyagentos.gpu_placement_store import GpuPlacementStore

FAST = BrokerTimings(poll_s=0.01, ready_timeout_s=5, free_timeout_s=2, vram_timeout_s=0.3,
                     hold_margin_s=60, renew_every_s=0.05)


async def _make(tmp_path, monkeypatch, world):
    install(monkeypatch, world)
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    await ps.set("engine", "comfyui", ["0"])
    strata = StrataCtlAdapter(EngineSpec("strata", "strata-ctl", STRATA, "S", "0", True, True),
                              token="tok-strata", poll_s=0.01)
    comfy = ComfyUIAdapter(EngineSpec("comfyui", "comfyui", COMFY, None, "0", False, False,
                                      ctl_url=COMFYCTL, ctl_token_secret="C"),
                           ctl_token="tok-comfyctl", poll_s=0.01)

    async def poster(job, image):
        return None

    broker = GpuBroker(store=qs, placement=ps, adapters={"strata": strata, "comfyui": comfy}, probe=world.probe,
                       image_engine="comfyui", default_engine="strata", poster=poster, timings=FAST)
    return broker, qs


def _steps(w):
    keep = {("strata", "unload"), ("comfyctl", "load"), ("comfyctl", "ready"), ("comfy", "prompt"),
            ("comfy", "free"), ("comfyctl", "unload"), ("strata", "load"), ("strata", "ready")}
    out = []
    for c in w.calls:
        if c[:2] in keep and (not out or out[-1] != c[:2]):
            out.append(c[:2])
    return out


def test_engine_spec_parses_ctl_keys():
    spec, = parse_engine_specs({"gpu_engines": [{"name": "comfyui", "kind": "comfyui", "url": "http://x:1/",
                                                 "ctl_url": "http://x:2/", "ctl_token_secret": "T"}]})
    assert spec.ctl_url == "http://x:2" and spec.ctl_token_secret == "T"


@pytest.mark.asyncio
async def test_comfy_server_started_before_prompt_and_stopped_before_strata_loads(tmp_path, monkeypatch):
    w = World(managed=True)
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await broker.submit(prompt="a red fox", size="512x512", chat_ref=None, agent="ann")
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "done" and not job["error"], job
    assert _steps(w) == [("strata", "unload"), ("comfyctl", "load"), ("comfyctl", "ready"), ("comfy", "prompt"),
                         ("comfy", "free"), ("comfyctl", "unload"), ("strata", "load"), ("strata", "ready")]
    assert next(c for c in w.calls if c[:2] == ("comfyctl", "load"))[2] == job_id
    assert next(c for c in w.calls if c[:2] == ("comfyctl", "unload"))[2] == job_id
    # the card is back at the pre-job baseline (431 MiB) before Strata is told to load
    i_un = next(i for i, c in enumerate(w.calls) if c[:2] == ("comfyctl", "unload"))
    i_ld = next(i for i, c in enumerate(w.calls) if c[:2] == ("strata", "load"))
    assert any(c[0] == "probe" and c[2] <= 431 + 256 for c in w.calls[i_un:i_ld])
    states = [e["state"] for e in await qs.events(job_id)]
    for s in ("comfy_starting", "comfy_ready", "comfy_stopping", "comfy_stopped", "vram_returned"):
        assert s in states, states
    assert not w.comfy_running and w.strata == "ready" and w.holder is None


@pytest.mark.asyncio
async def test_comfy_ctl_unload_failure_still_reloads_strata_and_notes_it(tmp_path, monkeypatch):
    w = World(managed=True, ctl_unload_fails=True)
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await broker.submit(prompt="x", size="512x512", chat_ref=None, agent="ann")
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "done"
    assert "comfy-ctl unload failed" in job["error"], job
    assert w.strata == "ready" and w.holder is None
    assert any(c[:2] == ("strata", "load") for c in w.calls)
    states = [e["state"] for e in await qs.events(job_id)]
    assert "comfy_stop_failed" in states and "reloaded" in states


@pytest.mark.asyncio
async def test_failed_job_still_stops_comfy_and_reloads_strata(tmp_path, monkeypatch):
    w = World(managed=True, comfy_fails=True)
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await broker.submit(prompt="x", size="512x512", chat_ref=None, agent="ann")
    await broker.run_job(job_id)
    assert (await qs.get_job(job_id))["status"] == "failed"
    assert not w.comfy_running and w.strata == "ready"
    steps = _steps(w)
    assert steps.index(("comfyctl", "unload")) < steps.index(("strata", "load"))


@pytest.mark.asyncio
async def test_card_not_back_to_baseline_is_noted_but_strata_reloads(tmp_path, monkeypatch):
    w = World(managed=True)
    orig = w.comfyctl_handler

    def leaky(req):
        r = orig(req)
        if req.url.path == "/engine/unload":
            w.comfy_running = True  # the stop "succeeded" but the context is still on the card
        return r

    w.comfyctl_handler = leaky
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await broker.submit(prompt="x", size="512x512", chat_ref=None, agent="ann")
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert "did not return" in (job["error"] or "") and w.strata == "ready"
    assert "vram_not_returned" in [e["state"] for e in await qs.events(job_id)]
