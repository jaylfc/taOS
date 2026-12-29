"""An engine that stops answering for a while, and the time a turn may take."""
from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from helpers.gpu_render_fakes import RenderWorld
from helpers.gpu_render_world import FAST, _frames, _make, _reloaded, _submit

pytestmark = pytest.mark.asyncio


async def _run(tmp_path, monkeypatch, world, *, silent_s=30.0, submit=None, during=None):
    broker, qs = await _make(tmp_path, monkeypatch, world)
    broker.t = replace(FAST, engine_silent_s=silent_s)
    job_id = await _submit(broker, **(submit or {}))
    task = asyncio.create_task(broker.run_job(job_id))
    if during:
        await during(broker, job_id)
    loop = asyncio.get_running_loop()
    begun = loop.time()
    await asyncio.wait_for(task, 10)
    return broker, await qs.get_job(job_id), job_id, loop.time() - begun


def _once_silent(world):
    """The engine falls silent for ever at the first state read of the render."""
    def hush(w):
        w.silent, w.on_poll = -1, None
    world.on_poll = hush


async def test_a_short_silence_does_not_end_the_render(tmp_path, monkeypatch):
    w = RenderWorld()
    w.silent = 5
    broker, job, job_id, _ = await _run(tmp_path, monkeypatch, w)
    assert job["status"] == "done", job
    assert len(_frames(broker, job_id)) == 3 and _reloaded(w)


async def test_a_frame_that_does_not_arrive_is_fetched_again(tmp_path, monkeypatch):
    w = RenderWorld()
    w.silent_frames = 2
    broker, job, job_id, _ = await _run(tmp_path, monkeypatch, w)
    assert job["status"] == "done", job
    assert len(_frames(broker, job_id)) == 3


async def test_a_silence_longer_than_allowed_fails_the_job(tmp_path, monkeypatch):
    w = RenderWorld()
    _once_silent(w)
    _, job, _, took = await _run(tmp_path, monkeypatch, w, silent_s=0.4)
    assert job["status"] == "failed" and "unreachable" in job["error"], job
    assert took >= 0.4 and ("strata", "load") in [c[:2] for c in w.calls]


async def test_cancel_works_while_the_engine_is_silent(tmp_path, monkeypatch):
    w = RenderWorld(per_poll=0)
    _once_silent(w)

    async def cancel(broker, job_id):
        await asyncio.sleep(0.3)
        await broker.cancel_job(job_id)

    _, job, _, took = await _run(tmp_path, monkeypatch, w, during=cancel)
    assert job["status"] == "cancelled" and took < 3, (job, took)


async def test_the_longest_run_time_counts_while_the_engine_is_silent(tmp_path, monkeypatch):
    w = RenderWorld(per_poll=0)
    _once_silent(w)
    _, job, _, took = await _run(tmp_path, monkeypatch, w, submit={"max_run_s": 0.5})
    assert job["status"] == "failed" and "longest run time" in job["error"] and took < 3, (job, took)


async def test_an_answer_with_an_error_status_fails_at_once(tmp_path, monkeypatch):
    w = RenderWorld()
    w.status_error = 500
    _, job, _, took = await _run(tmp_path, monkeypatch, w)
    assert job["status"] == "failed" and "500" in job["error"] and took < 3, job


async def test_an_engine_that_comes_back_without_the_render_ends_the_job(tmp_path, monkeypatch):
    """blender-ctl restarted during the silence: it knows the scene, not the render."""
    w = RenderWorld(per_poll=0)

    def restart(world):
        world.silent, world.on_poll, world.job, world.rendering = 2, None, None, False

    w.on_poll = restart
    _, job, _, took = await _run(tmp_path, monkeypatch, w)
    assert job["status"] == "failed" and "lost the render" in job["error"] and took < 3, job


async def test_the_engine_is_not_waited_for_longer_than_a_cancel_may_take(tmp_path, monkeypatch):
    w = RenderWorld()
    await _run(tmp_path, monkeypatch, w)
    assert w.timeouts["state"] <= 8 and w.timeouts["frame"] <= 8


async def test_a_turn_length_raised_during_a_render_does_not_reach_it(tmp_path, monkeypatch):
    """The hold on the unloaded engine was sized with the first value; no later turn may be longer."""
    from tinyagentos.gpu_broker import queue_config
    from tinyagentos.gpu_broker.queue_view import config

    w = RenderWorld(per_turn=1)

    async def raise_it(broker, job_id):
        while not w.starts:
            await asyncio.sleep(0.005)
        cfg = await config(broker)
        queue_config.apply(broker, replace(cfg, render_turn_s=cfg.render_turn_s * 4))

    _, job, _, _ = await _run(tmp_path, monkeypatch, w, during=raise_it)
    assert job["status"] == "done" and len(w.starts) == 3, job
    assert [s["stop_after_s"] for s in w.starts] == [1200] * 3


async def test_frame_fetched_before_dropped_connection_still_counts_as_progress(tmp_path, monkeypatch):
    """If frame 1 is fetched and frame 2 hits a transient drop before the turn stops, progress is kept."""
    import httpx
    w = RenderWorld(per_poll=2, per_turn=2)
    orig = w.blender_handler
    dropped = False

    def flaky(req):
        nonlocal dropped
        if req.url.path.endswith("/frames/2") and not dropped:
            dropped = True
            w.frames = [1]  # turn stops after frame 1 was already fetched
            w.rendering = False
            raise httpx.ConnectError("transient drop on frame 2", request=req)
        return orig(req)

    monkeypatch.setattr(w, "blender_handler", flaky)
    _, job, _, _ = await _run(tmp_path, monkeypatch, w, submit={"first": 1, "last": 3})
    assert job["status"] == "done", job
