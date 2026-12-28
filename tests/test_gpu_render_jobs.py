"""taOStask render jobs: Blender as an engine of the graphics queue.

strata-ctl, ComfyUI and blender-ctl are mock HTTP servers and the probe is a
fake card reading, all sharing one state (``helpers.gpu_render_fakes``).
"""
from __future__ import annotations

import asyncio
import importlib
import sqlite3
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from helpers.gpu_render_fakes import BLENDER, COMFY, STRATA, TOKEN, RenderWorld, install
from tinyagentos.gpu_broker import engine_kinds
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


def test_blender_is_a_kind_that_only_runs_renders():
    kinds = engine_kinds
    assert "blender" in kinds.ENGINE_KINDS
    assert kinds.runs_renders("blender") and not kinds.runs_images("blender")
    assert not kinds.runs_renders("comfyui") and not kinds.runs_renders("strata-ctl")


@pytest.mark.asyncio
async def test_unload_room_free_render_stop_reload_ready(tmp_path, monkeypatch):
    w = RenderWorld()
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker)
    await broker.run_job(job_id)

    job = await qs.get_job(job_id)
    assert job["status"] == "done", job
    assert job["kind"] == "render" and job["engine"] == "blender"
    assert _steps(w) == [("strata", "unload"), ("blender", "scene"), ("blender", "start"), ("blender", "done"),
                         ("blender", "stop"), ("strata", "load"), ("strata", "ready")]
    assert _frames(broker, job_id) == ["frame_0001.png", "frame_0002.png", "frame_0003.png"]
    assert w.scenes == {}  # the engine's working copy is removed, the controller's scene stays
    assert render.scene_path(broker, job_id).read_bytes() == SCENE
    states = [e["state"] for e in await qs.events(job_id)]
    for state in ("queued", "unloading", "vram_free", "running", "frame", "freeing", "reloading", "done"):
        assert state in states, states
    assert not [c for c in w.calls if c[0] in ("comfy", "comfyctl")]
    assert _reloaded(w)


@pytest.mark.asyncio
async def test_an_image_job_never_goes_to_blender_and_leaves_it_alone(tmp_path, monkeypatch):
    w = RenderWorld()
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await broker.submit(prompt="a fox", size="64x64", chat_ref=None, agent="ann")
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "done" and job["engine"] == "comfyui" and job["kind"] == "image", job
    assert not [c for c in w.calls if c[0] == "blender"]


@pytest.mark.asyncio
@pytest.mark.parametrize("world_kw,says", [
    ({"end": "failed", "error": "Blender crashed (signal 11)"}, "crashed"),
    ({"end": "failed", "error": "refused: the scene uses a file that is not packed"}, "not packed"),
    ({"end": "failed", "error": "No space left on device"}, "No space left"),
    ({"start_status": 503, "error": "no sandbox: bwrap is missing"}, "bwrap"),
])
async def test_engines_come_back_after_a_failed_render(tmp_path, monkeypatch, world_kw, says):
    w = RenderWorld(**world_kw)
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker)
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed" and says in job["error"], job
    assert ("strata", "load") in _steps(w) and _reloaded(w)


@pytest.mark.asyncio
async def test_a_full_disk_on_the_controller_fails_the_job_and_reloads(tmp_path, monkeypatch):
    w = RenderWorld()
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker)

    def full(path, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(render, "write_frame", full)
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed" and "No space left" in job["error"], job
    assert ("blender", "stop") in _steps(w) and _reloaded(w)


@pytest.mark.asyncio
async def test_cancel_while_it_renders_stops_it_and_reloads(tmp_path, monkeypatch):
    w = RenderWorld()
    w.stuck = True
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker)
    task = asyncio.create_task(broker.run_job(job_id))
    for _ in range(500):
        if w.rendering:
            break
        await asyncio.sleep(0.01)
    assert w.rendering
    loop = asyncio.get_running_loop()
    start = loop.time()
    assert await broker.cancel_job(job_id) is True
    await asyncio.wait_for(task, 10)
    assert loop.time() - start < 10
    job = await qs.get_job(job_id)
    assert job["status"] == "cancelled", job
    assert ("blender", "stop") in _steps(w) and _reloaded(w)


@pytest.mark.asyncio
async def test_a_job_over_its_longest_run_time_is_stopped_and_the_card_given_back(tmp_path, monkeypatch):
    w = RenderWorld()
    w.stuck = True
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker, max_run_s=0.2)
    await asyncio.wait_for(broker.run_job(job_id), 15)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed" and "longest run time" in job["error"], job
    assert ("blender", "stop") in _steps(w) and _reloaded(w)
    assert w.starts[0]["stop_after_s"] <= 0.2  # the engine stops by itself at the same time


@pytest.mark.asyncio
async def test_the_engine_is_told_to_stop_before_the_hold_runs_out(tmp_path, monkeypatch):
    w = RenderWorld()
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker)
    await broker.run_job(job_id)
    assert w.starts[0]["stop_after_s"] == 1200  # the turn setting, 20 minutes
    assert w.starts[0]["stop_after_s"] < w.last_unload_body["max_hold_s"]


@pytest.mark.asyncio
async def test_a_turn_ends_while_somebody_waits_and_the_rest_follows(tmp_path, monkeypatch):
    w = RenderWorld(per_turn=2)
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker, first=1, last=5)
    other: dict = {}

    async def arrive():
        other["id"] = await broker.submit(prompt="a fox", size="64x64", chat_ref=None, agent="ann", user_id="u2")
        other["task"] = asyncio.create_task(broker.run_job(other["id"]))

    def on_poll(world):
        if "asked" not in other:
            other["asked"] = True
            other["arrival"] = asyncio.get_running_loop().create_task(arrive())

    w.on_poll = on_poll
    await asyncio.wait_for(broker.run_job(job_id), 20)
    await other["arrival"]
    await other["task"]

    job, image = await qs.get_job(job_id), await qs.get_job(other["id"])
    assert job["status"] == "done" and image["status"] == "done", (job, image)
    assert len(_frames(broker, job_id)) == 5
    order = [c[:2] for c in w.calls if c[:2] in {("blender", "start"), ("comfy", "prompt"), ("strata", "load")}]
    # first turn, the card given back, the picture, then the rest
    assert order.index(("strata", "load")) < order.index(("comfy", "prompt"))
    assert order[0] == ("blender", "start") and order.index(("comfy", "prompt")) < len(order) - 1
    assert ("blender", "start") in order[order.index(("comfy", "prompt")):]
    assert w.starts[1]["skip"] == [1, 2]
    assert "yielded" in [e["state"] for e in await qs.events(job_id)]
    assert _reloaded(w)


@pytest.mark.asyncio
async def test_with_nobody_waiting_the_next_turn_keeps_the_card(tmp_path, monkeypatch):
    w = RenderWorld(per_turn=2)
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker, first=1, last=5)
    await broker.run_job(job_id)
    assert (await qs.get_job(job_id))["status"] == "done"
    assert len(w.starts) == 3
    assert [s for s in _steps(w) if s == ("strata", "unload")] == [("strata", "unload")]


@pytest.mark.asyncio
async def test_a_frame_longer_than_a_turn_is_refused_not_repeated_for_ever(tmp_path, monkeypatch):
    w = RenderWorld(per_poll=0, per_turn=1)

    def end_turn(world):
        world.rendering = False

    w.on_poll = end_turn
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker)
    await asyncio.wait_for(broker.run_job(job_id), 15)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed" and "one frame" in job["error"], job
    assert len(w.starts) == 1 and _reloaded(w)


@pytest.mark.asyncio
async def test_a_restart_of_the_controller_continues_at_the_first_missing_frame(tmp_path, monkeypatch):
    w = RenderWorld()
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker, first=1, last=4)
    render.frames_dir(broker, job_id).mkdir(parents=True)
    for n in (1, 2):
        (render.frames_dir(broker, job_id) / f"frame_000{n}.png").write_bytes(b"old %d" % n)
    # as the dead controller left it: running, and the resident engine still held for this job
    await qs.update_job(job_id, status="running")
    w.strata, w.holder = "unloaded", job_id
    await qs.close()

    broker2, qs2 = await _make(tmp_path, monkeypatch, w)
    assert await render.resume(broker2) == 1
    await broker2.run_job(job_id)
    job = await qs2.get_job(job_id)
    assert job["status"] == "done", job
    assert w.starts[0]["skip"] == [1, 2]
    assert (render.frames_dir(broker2, job_id) / "frame_0001.png").read_bytes() == b"old 1"
    assert len(_frames(broker2, job_id)) == 4
    assert _reloaded(w)  # taken over under the same holder, so it is loaded again


@pytest.mark.asyncio
async def test_no_graphics_card_renders_on_the_processor_and_unloads_nothing(tmp_path, monkeypatch):
    w = RenderWorld()
    w.probe = lambda: []
    broker, qs = await _make(tmp_path, monkeypatch, w, gpu="none")
    job_id = await _submit(broker)
    await asyncio.wait_for(broker.run_job(job_id), 15)
    job = await qs.get_job(job_id)
    assert job["status"] == "done", job
    assert not [c for c in w.calls if c[0] == "strata"]
    assert len(_frames(broker, job_id)) == 3


@pytest.mark.asyncio
async def test_a_render_waiting_for_the_processor_holds_no_card_job_back(tmp_path, monkeypatch):
    w = RenderWorld(per_poll=0)  # the first render never finishes by itself
    broker, qs = await _make(tmp_path, monkeypatch, w, gpu="none")
    renders = [await _submit(broker), await _submit(broker)]
    tasks = [asyncio.create_task(broker.run_job(j)) for j in renders]
    await asyncio.sleep(0.1)
    image = await broker.submit(prompt="a fox", size="64x64", chat_ref=None, agent="ann", band=4)
    try:
        await asyncio.wait_for(broker.run_job(image), 5)
        assert (await qs.get_job(image))["status"] == "done"
    finally:
        for j in reversed(renders):
            await broker.cancel_job(j)
        await asyncio.wait_for(asyncio.gather(*tasks), 10)


@pytest.mark.asyncio
async def test_two_callers_at_once_get_one_broker(tmp_path, monkeypatch):
    """The start-up resume and a first request must not build two, which would run a render twice."""
    from types import SimpleNamespace

    from tinyagentos.gpu_broker.service import get_broker

    install(monkeypatch, RenderWorld())
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()

    class Secrets:
        async def get(self, name, source=None):
            await asyncio.sleep(0.02)
            return {"value": "tok"}

    engines = [{"name": "comfyui", "kind": "comfyui", "url": COMFY, "gpu": "0"},
               {"name": "blender", "kind": "blender", "url": BLENDER, "token_secret": "B", "gpu": "0"}]
    state = SimpleNamespace(config=SimpleNamespace(server={"gpu_engines": engines}), secrets=Secrets(),
                            gpu_queue_store=qs, gpu_placement_store=ps, data_dir=tmp_path, chat_messages=None,
                            chat_channels=None, chat_hub=None, cluster_manager=None)
    app = SimpleNamespace(state=state)
    first, second = await asyncio.gather(get_broker(app), get_broker(app))
    try:
        assert first is not None and first is second
    finally:
        for broker in {id(first): first, id(second): second}.values():
            await broker.stop()
        await qs.close()


@pytest.mark.asyncio
async def test_a_frame_far_larger_than_its_size_allows_is_refused_and_not_kept(tmp_path, monkeypatch):
    w = RenderWorld()
    w.frame_bytes = b"0" * (3 * 1024 * 1024)  # a 64 x 64 frame
    broker, qs = await _make(tmp_path, monkeypatch, w)
    job_id = await _submit(broker)
    await asyncio.wait_for(broker.run_job(job_id), 15)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed" and "larger than" in job["error"], job
    assert not list(render.frames_dir(broker, job_id).glob("*")) and _reloaded(w)


@pytest.mark.asyncio
async def test_a_database_from_before_render_jobs_opens_with_every_job_unchanged(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE gpu_queue_jobs (id TEXT PRIMARY KEY, status TEXT NOT NULL, prompt TEXT NOT NULL,"
                " size TEXT NOT NULL, chat_ref TEXT, agent TEXT, user_id TEXT, engine TEXT, error TEXT,"
                " result_path TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL)")
    old.execute("INSERT INTO gpu_queue_jobs VALUES ('a1','done','a fox','512x512','c','ann','u1','comfyui',"
                "NULL,'/x/a1.png',1.0,2.0)")
    old.commit()
    old.close()
    qs = QueueStore(path)
    await qs.init()
    job = await qs.get_job("a1")
    assert (job["status"], job["prompt"], job["size"], job["result_path"], job["created_at"]) == (
        "done", "a fox", "512x512", "/x/a1.png", 1.0)
    assert job["kind"] == "image" and job["settings"] == {}
    await qs.close()


# -- the API ----------------------------------------------------------------

def _app(broker, registry=None):
    from tinyagentos.routes import gpu_jobs, gpu_queue, gpu_queue_jobs, gpu_render

    app = FastAPI()
    app.state.gpu_broker = broker
    app.state.agent_registry = registry

    @app.middleware("http")
    async def who(request: Request, call_next):
        name = request.headers.get("x-test-user")
        if name:
            request.state.user_id, request.state.is_admin = name, name == "root"
            request.state.via = "session"
        return await call_next(request)

    for module in (gpu_render, gpu_queue_jobs, gpu_jobs, gpu_queue):
        app.include_router(module.router)
    return app


def _post(client, headers, **over):
    data = {"first": 1, "last": 2, "width": 64, "height": 64, "samples": 4, "format": "png",
            "memory_mib": 2000, "max_run_s": 600, **over}
    scene = data.pop("scene", SCENE)
    return client.post("/api/gpu/render-jobs", data=data, files={"scene": ("s.blend", scene)}, headers=headers)


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    w = RenderWorld()
    loop = asyncio.new_event_loop()
    broker, qs = loop.run_until_complete(_make(tmp_path, monkeypatch, w))
    with TestClient(_app(broker)) as client:
        yield SimpleNamespace(client=client, broker=broker, store=qs, world=w, loop=loop)
    loop.run_until_complete(qs.close())
    loop.close()


def test_submit_answers_202_and_keeps_the_scene(api):
    r = _post(api.client, {"x-test-user": "u1"})
    assert r.status_code == 202, r.text
    job_id = r.json()["job_id"]
    assert render.scene_path(api.broker, job_id).read_bytes() == SCENE
    record = api.client.get(f"/api/gpu-queue/jobs/{job_id}", headers={"x-test-user": "u1"}).json()
    assert record["kind"] == "render" and record["frames_total"] == 2 and record["frames_done"] == 0
    assert record["events"][0]["state"] == "queued"


@pytest.mark.parametrize("over,says", [
    ({"scene": b"#!/bin/sh"}, "not a .blend"),
    ({"last": 0}, "last"),
    ({"format": "jpg"}, "format"),
    ({"width": 100000}, "width"),
    ({"max_run_s": 0}, "max_run_s"),
])
def test_a_bad_request_is_refused(api, over, says):
    r = _post(api.client, {"x-test-user": "u1"}, **over)
    assert r.status_code == 400 and says in r.json()["detail"], r.text


def test_a_scene_over_the_size_setting_is_refused(api):
    r = api.client.put("/api/gpu/queue/config", json={"render_max_scene_mb": 1}, headers={"x-test-user": "root"})
    assert r.status_code == 200 and r.json()["render_max_scene_mb"] == 1, r.text
    r = _post(api.client, {"x-test-user": "u1"}, scene=b"BLENDER" + b"0" * (1024 * 1024))
    assert r.status_code == 413, r.text
    assert not list((api.broker.results_dir / "render").glob("*/scene.blend"))


def test_nothing_of_the_upload_is_read_before_sign_in_and_the_size_check(api, monkeypatch):
    from starlette.formparsers import MultiPartParser

    read, parse = [], MultiPartParser.parse

    async def counted(self):
        read.append(1)
        return await parse(self)

    monkeypatch.setattr(MultiPartParser, "parse", counted)
    assert _post(api.client, {}).status_code == 401
    assert read == []  # not a byte of the form was read for a stranger
    r = api.client.put("/api/gpu/queue/config", json={"render_max_scene_mb": 1}, headers={"x-test-user": "root"})
    assert r.status_code == 200, r.text
    assert _post(api.client, {"x-test-user": "u1"}, scene=b"BLENDER" + bytes(2 * 1024 * 1024)).status_code == 413
    r = api.client.post("/api/gpu/render-jobs", headers={"x-test-user": "u1", "Content-Type": "multipart/form-data"},
                        content=iter([b"x"]))  # no length said: refused, not read to find out
    assert r.status_code == 411, r.text
    assert read == []


def test_another_persons_render_job_is_404(api):
    job_id = _post(api.client, {"x-test-user": "u1"}).json()["job_id"]
    other = {"x-test-user": "u2"}
    assert api.client.get(f"/api/gpu-queue/jobs/{job_id}", headers=other).status_code == 404
    assert api.client.get(f"/api/gpu-queue/jobs/{job_id}/artifacts/frame_0001.png", headers=other).status_code == 404
    assert api.client.get(f"/api/gpu/jobs/{job_id}", headers=other).status_code == 404
    assert api.client.delete(f"/api/gpu/jobs/{job_id}", headers=other).status_code == 404
    assert api.client.get(f"/api/images/jobs/{job_id}", headers=other).status_code == 404
    assert api.client.get(f"/api/gpu-queue/jobs/{job_id}", headers={"x-test-user": "root"}).status_code == 200


def test_finished_frames_are_artifacts(api):
    job_id = _post(api.client, {"x-test-user": "u1"}).json()["job_id"]
    api.loop.run_until_complete(api.broker.run_job(job_id))
    mine = {"x-test-user": "u1"}
    record = api.client.get(f"/api/gpu-queue/jobs/{job_id}", headers=mine).json()
    assert record["status"] == "done" and record["frames_done"] == 2, record
    assert [a["name"] for a in record["result_artifacts"]] == ["frame_0001.png", "frame_0002.png"]
    assert api.client.get(record["result_artifacts"][1]["url"], headers=mine).content == b"frame 2"
    assert api.client.get(f"/api/gpu-queue/jobs/{job_id}/artifacts/scene.blend", headers=mine).status_code == 404


def test_without_a_render_engine_submit_is_503(api):
    del api.broker.adapters["blender"]
    r = _post(api.client, {"x-test-user": "u1"})
    assert r.status_code == 503, r.text


def test_an_agent_without_the_right_is_403_and_one_with_it_owns_its_job(api, monkeypatch):
    from fastapi import HTTPException

    from tinyagentos.routes import gpu_render

    async def fake(request, scope):
        assert scope == "gpu_render"
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if not token:
            return None
        if token == "no-grant":
            raise HTTPException(403, "forbidden")
        return token

    monkeypatch.setattr(gpu_render, "registry_agent_caller", fake)
    assert _post(api.client, {"authorization": "Bearer no-grant"}).status_code == 403
    r = _post(api.client, {"authorization": "Bearer agent-a"})
    assert r.status_code == 202, r.text
    job_id = r.json()["job_id"]
    job = api.loop.run_until_complete(api.store.get_job(job_id))
    assert job["agent"] == "agent-a" and job["band"] == 3
    a, b = {"authorization": "Bearer agent-a"}, {"authorization": "Bearer agent-b"}
    assert api.client.get(f"/api/gpu-queue/jobs/{job_id}", headers=a).status_code == 200
    assert api.client.get(f"/api/gpu-queue/jobs/{job_id}", headers=b).status_code == 404
    assert api.client.delete(f"/api/gpu/jobs/{job_id}", headers=b).status_code == 404
    assert api.client.delete(f"/api/gpu/jobs/{job_id}", headers=a).status_code == 200
    assert _post(api.client, {}).status_code == 401


@pytest.mark.asyncio
async def test_real_app_real_tokens_and_a_plain_session(app, tmp_data_dir, tmp_path, monkeypatch):
    """No stand-ins for sign-in: the app's middleware, registry, grants and tokens."""
    from httpx import ASGITransport, AsyncClient

    from taos_test_csrf import csrf_event_hooks
    from tinyagentos.agent_registry_store import mint_registry_token

    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    for name in ("agent_registry", "agent_grants", "metrics"):
        store = getattr(app.state, name)
        if store._db is None:
            await store.init()
    app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
    owner = app.state.auth.find_user("admin")["id"]
    session = app.state.auth.create_session(user_id=owner, long_lived=True)
    app.state._startup_complete = True
    broker, qs = await _make(tmp_path, monkeypatch, RenderWorld())
    app.state.gpu_broker = broker
    priv = app.state.agent_registry_keypair[0]

    async def agent(handle, *scopes):
        record = await app.state.agent_registry.register(framework="taosmd", display_name=handle,
                                                         origin="taos-deployed", handle=handle, user_id=owner)
        cid = record["canonical_id"]
        for scope in scopes:
            await app.state.agent_grants.add_grant(cid, scope)
        token = mint_registry_token(cid, priv, user_id=owner, framework="taosmd")
        return cid, {"Authorization": f"Bearer {token}"}

    async def native(handle):
        record = await app.state.agent_registry.register(framework="taosmd", display_name=handle,
                                                         origin="taos-native", handle=handle, user_id=owner)
        token = mint_registry_token(record["canonical_id"], priv, user_id=owner, framework="taosmd")
        return {"Authorization": f"Bearer {token}"}

    built_in = await native("@builtin")
    local = {"Authorization": f"Bearer {app.state.auth.get_local_token()}"}
    cid, mine = await agent("@renderer", "gpu_render")
    _, other = await agent("@other", "gpu_render")
    _, unallowed = await agent("@nothing", "a2a_send")
    transport = ASGITransport(app=app)
    hooks = csrf_event_hooks()
    try:
        async with AsyncClient(transport=transport, base_url="http://test", event_hooks=hooks) as bare:
            assert (await _post(bare, unallowed)).status_code == 403
            assert (await _post(bare, built_in)).status_code == 403  # the built-in agent needs the right too
            # taosctl's usual token, the local one, on all three calls
            with_local = await _post(bare, local)
            assert with_local.status_code == 202, with_local.text
            local_job = with_local.json()["job_id"]
            assert (await bare.get(f"/api/gpu-queue/jobs/{local_job}", headers=local)).status_code == 200
            assert (await bare.delete(f"/api/gpu/jobs/{local_job}", headers=local)).status_code == 200
            assert (await _post(bare, {})).status_code == 401
            sent = await _post(bare, mine)
            assert sent.status_code == 202, sent.text
            job = sent.json()["job_id"]
            row = await qs.get_job(job)
            assert (row["agent"], row["user_id"], row["band"]) == (cid, owner, 3)
            record = await bare.get(f"/api/gpu-queue/jobs/{job}", headers=mine)
            assert record.status_code == 200 and record.json()["kind"] == "render", record.text
            assert (await bare.get(f"/api/gpu-queue/jobs/{job}", headers=other)).status_code == 404
            assert (await bare.delete(f"/api/gpu/jobs/{job}", headers=other)).status_code == 404
            assert (await bare.get(f"/api/gpu-queue/jobs/{job}", headers=unallowed)).status_code == 403
            # the right opens nothing else
            assert (await bare.get("/api/gpu/jobs", headers=mine)).status_code in (401, 403)
            assert (await bare.get("/api/gpu/queue/config", headers=mine)).status_code in (401, 403)
            assert (await bare.delete(f"/api/gpu/jobs/{job}", headers=mine)).status_code == 200
        # a plain session still reaches the two routes now on the agent list
        await qs.create_job(job_id="img1", prompt="p", size="64x64", chat_ref=None, agent=None, user_id=owner,
                            engine="comfyui")
        async with AsyncClient(transport=transport, base_url="http://test", event_hooks=hooks,
                               cookies={"taos_session": session}) as person:
            assert (await person.get("/api/gpu-queue/jobs/img1")).status_code == 200
            assert (await person.get(f"/api/gpu-queue/jobs/{job}")).status_code == 200  # the agent's owner
            assert (await person.delete("/api/gpu/jobs/img1")).status_code == 200
            own = await _post(person, {})
            assert own.status_code == 202, own.text
            assert (await qs.get_job(own.json()["job_id"]))["band"] == 1  # a person waiting on their own work
    finally:
        await qs.close()
        for name in ("agent_registry", "agent_grants", "metrics"):
            await getattr(app.state, name).close()


def test_the_cli_client_uploads_and_downloads_over_a_real_socket(api, tmp_path):
    import socket
    import threading
    import time

    import uvicorn

    from tinyagentos.cli.taosctl.client import TaosClient
    from tinyagentos.cli.taosctl.commands import _gpu_render

    app = _app(api.broker)

    @app.middleware("http")
    async def signed_in(request: Request, call_next):
        request.state.user_id, request.state.is_admin, request.state.via = "u1", False, "session"
        return await call_next(request)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.02)
        client = TaosClient(f"http://127.0.0.1:{port}", token=None)
        scene = tmp_path / 'a "quoted" film.blend'
        scene.write_bytes(b"BLENDER" + bytes(range(256)) * 9000)  # over two blocks, every byte value
        args = SimpleNamespace(scene=str(scene), frames="1-2", width=64, height=64, samples=4, format="png",
                               memory_mib=None, max_run_s=600)
        job_id = _gpu_render._submit(args, client)["job_id"]
        assert render.scene_path(api.broker, job_id).read_bytes() == scene.read_bytes()
        frame = render.frames_dir(api.broker, job_id) / "frame_0001.png"
        frame.parent.mkdir(parents=True)
        frame.write_bytes(scene.read_bytes())
        out = _gpu_render._fetch(SimpleNamespace(job=job_id, out=str(tmp_path / "out")), client)
        assert out["saved"] == [str(tmp_path / "out" / "frame_0001.png")]
        assert (tmp_path / "out" / "frame_0001.png").read_bytes() == scene.read_bytes()
    finally:
        server.should_exit = True
        thread.join(10)


def test_the_right_is_one_that_can_be_granted_and_reaches_only_these_routes():
    from tinyagentos import auth_middleware as am
    from tinyagentos.routes.agent_auth_requests import VALID_SCOPES
    from tinyagentos.routes.agent_registry import _ALLOWED_SCOPES

    assert "gpu_render" in VALID_SCOPES and "gpu_render" in _ALLOWED_SCOPES
    for method, path in (("POST", "/api/gpu/render-jobs"), ("GET", "/api/gpu-queue/jobs/ab12"),
                         ("GET", "/api/gpu-queue/jobs/ab12/artifacts/frame_0001.png"),
                         ("DELETE", "/api/gpu/jobs/ab12")):
        assert am._is_agent_render_path(method, path), (method, path)
    for method, path in (("GET", "/api/gpu/jobs"), ("POST", "/api/gpu/jobs/ab12/bump"),
                         ("PUT", "/api/gpu/queue/config"), ("GET", "/api/gpu/queue")):
        assert not am._is_agent_render_path(method, path), (method, path)


def test_taosctl_submit_status_fetch_cancel(tmp_path):
    from tinyagentos.cli.taosctl.commands import _gpu_render

    seen = []

    class Client:
        def upload(self, path, fields, name, file):
            seen.append(("upload", path, fields, name, str(file)))
            return {"job_id": "ab12"}

        def get(self, path, params=None):
            seen.append(("get", path))
            return {"result_artifacts": [{"name": "frame_0001.png", "url": "/u/1"}]}

        def download(self, path, dest):
            seen.append(("download", path, str(dest)))

        def delete(self, path, params=None):
            seen.append(("delete", path))
            return {}

    scene = tmp_path / "s.blend"
    scene.write_bytes(SCENE)
    args = SimpleNamespace(scene=str(scene), frames="3-9", width=640, height=360, samples=8, format="png",
                           memory_mib=None, max_run_s=900)
    assert _gpu_render._submit(args, Client()) == {"job_id": "ab12"}
    assert seen[-1][2] == {"first": 3, "last": 9, "width": 640, "height": 360, "samples": 8, "format": "png",
                           "max_run_s": 900}
    _gpu_render._status(SimpleNamespace(job="ab12"), Client())
    assert seen[-1] == ("get", "/api/gpu-queue/jobs/ab12")
    _gpu_render._fetch(SimpleNamespace(job="ab12", out=str(tmp_path / "out")), Client())
    assert seen[-1] == ("download", "/u/1", str(tmp_path / "out" / "frame_0001.png"))
    _gpu_render._cancel(SimpleNamespace(job="ab12"), Client())
    assert seen[-1] == ("delete", "/api/gpu/jobs/ab12")
