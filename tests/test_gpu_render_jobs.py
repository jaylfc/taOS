"""taOStask render jobs: Blender as an engine of the graphics queue.

strata-ctl, ComfyUI and blender-ctl are mock HTTP servers and the probe is a
fake card reading, all sharing one state (``helpers.gpu_render_fakes``).
"""
from __future__ import annotations

import asyncio
import sqlite3
from types import SimpleNamespace

import pytest

from helpers.gpu_render_world import (SCENE, _frames, _make, _reloaded, _steps, _submit, render)
from helpers.gpu_render_fakes import BLENDER, COMFY, RenderWorld, install
from tinyagentos.gpu_broker import engine_kinds
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_placement_store import GpuPlacementStore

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
async def test_a_render_holds_its_engine_while_it_runs_and_lets_go_after(tmp_path, monkeypatch):
    """An engine in use is not taken away when the services of a worker change (engine_use)."""
    broker, _ = await _make(tmp_path, monkeypatch, RenderWorld())
    job_id, seen, start = await _submit(broker), [], render.run

    async def watched(b, jid):
        seen.append(dict(b.engine_use))
        await start(b, jid)

    monkeypatch.setattr(render, "run", watched)
    await broker.run_job(job_id)
    assert seen == [{job_id: "blender"}]
    assert broker.engine_use == {}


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

    monkeypatch.setattr("tinyagentos.gpu_broker.render.write_frame", full)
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
