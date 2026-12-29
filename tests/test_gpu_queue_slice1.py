"""GPU queue slice 1: Strata -> ComfyUI -> Strata swap on one card, driven by the broker.

strata-ctl and ComfyUI are mock HTTP servers (httpx.MockTransport) and the probe
is a fake nvidia-smi reading, all sharing one state in ``gpu_queue_fakes.World``.
"""
from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient

from helpers.gpu_queue_fakes import COMFY, GPU0, PNG, STRATA, World, install
from tinyagentos.chat.message_store import ChatMessageStore
from tinyagentos.gpu_broker.adapters import ComfyUIAdapter, StrataCtlAdapter
from tinyagentos.gpu_broker.broker import BrokerTimings, GpuBroker
from tinyagentos.gpu_broker.chat_post import ChatImagePoster
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_placement_store import GpuPlacementStore

FAST = BrokerTimings(poll_s=0.01, ready_timeout_s=5, free_timeout_s=2,
                     vram_timeout_s=2, hold_margin_s=60, renew_every_s=0.05)


class Posted:
    def __init__(self):
        self.items = []

    async def __call__(self, job, image_bytes):
        self.items.append((job, image_bytes))


async def _make(tmp_path, monkeypatch, world, *, placement=("0",), poster=None, timings=FAST):
    install(monkeypatch, world)
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    await ps.set("engine", "comfyui", list(placement))
    strata = StrataCtlAdapter(EngineSpec("strata", "strata-ctl", STRATA, "STRATA_TOK", "0", True, True),
                              token="tok-strata", poll_s=0.01)
    comfy = ComfyUIAdapter(EngineSpec("comfyui", "comfyui", COMFY, None, "0", False, False), poll_s=0.01)
    broker = GpuBroker(store=qs, placement=ps, adapters={"strata": strata, "comfyui": comfy},
                       probe=world.probe, image_engine="comfyui", default_engine="strata",
                       poster=poster or Posted(), timings=timings)
    return broker, qs


@pytest_asyncio.fixture
async def stores(tmp_path):
    yield tmp_path


@pytest.mark.asyncio
async def test_exclusive_strata_swap_order(tmp_path, monkeypatch):
    w = World()
    posted = Posted()
    broker, qs = await _make(tmp_path, monkeypatch, w, poster=posted)
    job_id = await broker.submit(prompt="a red fox", size="512x512", chat_ref="chan1", agent="ann")
    await broker.run_job(job_id)

    job = await qs.get_job(job_id)
    assert job["status"] == "done", job
    steps = [c[:2] for c in w.calls if c[:2] in {("strata", "unload"), ("comfy", "prompt"),
                                                 ("comfy", "free"), ("strata", "load"), ("strata", "ready")}]
    assert steps == [("strata", "unload"), ("comfy", "prompt"), ("comfy", "free"),
                     ("strata", "load"), ("strata", "ready")]
    unload = next(c for c in w.calls if c[:2] == ("strata", "unload"))
    assert unload[2] == job_id
    assert w.last_unload_body["max_hold_s"] >= 60 and w.last_unload_body["eta_s"] > 0
    # a VRAM-free check (probe) sits between the unload and the ComfyUI prompt
    i_un = w.calls.index(unload)
    i_pr = next(i for i, c in enumerate(w.calls) if c[:2] == ("comfy", "prompt"))
    assert any(c[0] == "probe" for c in w.calls[i_un:i_pr])
    # the last ready comes after the load, and the card is released only then
    assert w.strata == "ready" and w.holder is None
    # prompt used the checkpoint ComfyUI reports
    assert w.last_prompt["4"]["inputs"]["ckpt_name"] == "sd15.safetensors"
    # every transition is recorded with VRAM samples
    evs = await qs.events(job_id)
    states = [e["state"] for e in evs]
    for s in ("queued", "unloading", "vram_free", "running", "freeing", "reloading", "done"):
        assert s in states, states
    assert all(e["ts"] for e in evs)
    assert any(e["vram"] and e["vram"][0]["uuid"] == GPU0 for e in evs)
    assert posted.items and posted.items[0][1] == PNG


@pytest.mark.asyncio
async def test_comfy_error_fails_job_and_reloads_strata(tmp_path, monkeypatch):
    w = World(comfy_fails=True)
    posted = Posted()
    broker, qs = await _make(tmp_path, monkeypatch, w, poster=posted)
    job_id = await broker.submit(prompt="x", size="512x512", chat_ref="c", agent="ann")
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed" and job["error"]
    assert ("strata", "load", None) in [c[:3] for c in w.calls] or any(c[:2] == ("strata", "load") for c in w.calls)
    assert w.strata == "ready" and w.holder is None
    assert not posted.items


@pytest.mark.asyncio
async def test_no_checkpoint_fails_clearly_without_touching_strata(tmp_path, monkeypatch):
    w = World(checkpoints=())
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await broker.submit(prompt="x", size="512x512", chat_ref="c", agent="ann")
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed" and "no image model installed" in job["error"]
    assert not any(c[:2] == ("strata", "unload") for c in w.calls)


@pytest.mark.asyncio
async def test_hold_is_renewed_during_long_job(tmp_path, monkeypatch):
    w = World()
    broker, qs = await _make(tmp_path, monkeypatch, w)
    renewed_twice = asyncio.Event()
    orig_strata = w.strata_handler

    def track_renews(req):
        resp = orig_strata(req)
        if w.renews >= 2:
            renewed_twice.set()
        return resp

    w.strata_handler = track_renews

    comfy = broker.adapters["comfyui"]
    orig_run = comfy.run

    async def gated_run(workflow, *, holder):
        assert holder == job_id
        await asyncio.wait_for(renewed_twice.wait(), timeout=5.0)
        return await orig_run(workflow, holder=holder)

    comfy.run = gated_run
    job_id = await broker.submit(prompt="x", size="512x512", chat_ref="c", agent="ann")
    await broker.run_job(job_id)
    assert (await qs.get_job(job_id))["status"] == "done"
    assert w.renews >= 2
    assert sum(1 for e in await qs.events(job_id) if e["state"] == "hold_renewed") >= 2


@pytest.mark.asyncio
async def test_unload_refused_by_other_holder_fails_without_comfy(tmp_path, monkeypatch):
    w = World()
    broker, qs = await _make(tmp_path, monkeypatch, w)
    orig = w.strata_handler
    import httpx
    w.strata_handler = lambda r: (httpx.Response(409, json={"error": "held"})
                                  if r.url.path == "/engine/unload" else orig(r))
    job_id = await broker.submit(prompt="x", size="512x512", chat_ref="c", agent="ann")
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed"
    assert not any(c[:2] == ("comfy", "prompt") for c in w.calls)


@pytest.mark.asyncio
async def test_chat_poster_writes_message_with_image_attachment(tmp_path):
    ms = ChatMessageStore(tmp_path / "chat.db")
    await ms.init()

    class Hub:
        def __init__(self):
            self.sent = []

        def next_seq(self):
            return 1

        async def broadcast(self, ch, msg):
            self.sent.append((ch, msg))

    class Chans:
        async def update_last_message_at(self, ch):
            pass

    hub = Hub()
    poster = ChatImagePoster(data_dir=tmp_path, chat_messages=ms, chat_channels=Chans(), chat_hub=hub)
    await poster({"id": "j1", "chat_ref": "chan9", "agent": "ann", "prompt": "a fox"}, PNG)
    assert hub.sent and hub.sent[0][0] == "chan9"
    att = hub.sent[0][1]["attachments"][0]
    assert att["content_type"] == "image/png" and att["url"].startswith("/api/chat/files/")
    assert (tmp_path / "chat-files" / att["url"].rsplit("/", 1)[1]).read_bytes() == PNG
    assert hub.sent[0][1]["author_id"] == "ann"


@pytest.mark.asyncio
async def test_routes_submit_and_events(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    w = World()
    posted = Posted()
    broker, qs = await _make(tmp_path, monkeypatch, w, poster=posted)
    from tinyagentos.routes import gpu_queue

    app = FastAPI()
    app.include_router(gpu_queue.router)
    app.state.gpu_broker = broker
    with TestClient(app) as c:
        r = c.post("/api/images/jobs", json={"prompt": "a fox", "size": "512x512", "chat_ref": "chan1"})
        assert r.status_code == 202, r.text
        jid = r.json()["job_id"]
    # TestClient runs its own loop; run the job on ours
    await broker.run_job(jid)
    with TestClient(app) as c:
        g = c.get(f"/api/images/jobs/{jid}").json()
        assert g["status"] == "done"
        ev = c.get(f"/api/gpu/queue/events?job_id={jid}").json()
        assert [e["state"] for e in ev["events"]][0] == "queued"
        q = c.get("/api/gpu/queue").json()
        assert any(j["id"] == jid for j in q["jobs"])


def test_flag_off_routes_disabled_and_skill_unchanged(monkeypatch):
    monkeypatch.delenv("TAOS_GPU_QUEUE", raising=False)
    from tinyagentos.routes import gpu_queue

    app = FastAPI()
    app.include_router(gpu_queue.router)
    with TestClient(app) as c:
        assert c.post("/api/images/jobs", json={"prompt": "x", "chat_ref": "c"}).status_code == 404
        assert c.get("/api/gpu/queue").status_code == 404
    from tinyagentos.gpu_broker.service import queue_enabled
    assert queue_enabled() is False
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    assert queue_enabled() is True


@pytest.mark.asyncio
async def test_skill_path_flag_off_uses_old_tool_and_on_returns_job_id(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from tinyagentos.routes.skill_exec import _skill_image_generation

    seen = {}

    async def old(**kw):
        seen["old"] = kw
        return {"success": True, "image_ref": "x.png"}

    monkeypatch.setattr("tinyagentos.tools.image_tool.execute_image_generation", old)
    monkeypatch.delenv("TAOS_GPU_QUEUE", raising=False)
    req = SimpleNamespace(state=SimpleNamespace(user_id="u"), app=SimpleNamespace(state=SimpleNamespace()))
    assert (await _skill_image_generation({"prompt": "p"}, req))["image_ref"] == "x.png"

    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    broker, qs = await _make(tmp_path, monkeypatch, World())
    req.app.state.gpu_broker = broker
    out = await _skill_image_generation({"prompt": "p", "chat_ref": "c1", "agent_name": "ann"}, req)
    assert out["success"] and out["job_id"] and "post it here" in out["message"]
    assert (await qs.get_job(out["job_id"]))["chat_ref"] == "c1"
