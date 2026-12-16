"""A job whose placement allows no usable card is blocked with a reason, never silent.

strata-ctl and ComfyUI are mock HTTP (gpu_queue_fakes), the probe is fake (two cards).
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI, Request

import httpx

from helpers.gpu_placement_helpers import make_broker, adapter_calls
from helpers.gpu_queue_fakes import GPU0, World
from tinyagentos.routes import gpu_queue

RealClient = httpx.AsyncClient  # the fakes patch httpx.AsyncClient per test; keep the real one

S = dict(prompt="a fox", size="512x512", chat_ref="c1", agent="ann")


async def _until(qs, job_id, want, tries=300):
    for _ in range(tries):
        job = await qs.get_job(job_id)
        if job["status"] in want:
            return job
        await asyncio.sleep(0.02)
    raise AssertionError(f"job stayed {job['status']}, wanted {want}")


def _states(events):
    return [e["state"] for e in events]


@pytest.mark.asyncio
async def test_impossible_pin_fails_at_once_with_reason_and_touches_nothing(tmp_path, monkeypatch):
    w = World()
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, w, engine_pin=("1",))
    job_id = await broker.submit(**S)
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed"
    assert job["error"] == "ComfyUI is limited to RTX 3060, but its engine runs on RTX 3090"
    events = await qs.events(job_id)
    blocked = [e for e in events if e["state"] == "blocked"]
    assert blocked and blocked[0]["detail"]["reason"] == job["error"] and blocked[0]["detail"]["fatal"] is True
    assert adapter_calls(w) == []  # no strata-ctl, comfy-ctl or ComfyUI call at all
    assert w.object_info_calls == 0  # not even an /object_info probe


@pytest.mark.asyncio
async def test_blocked_job_never_blocks_the_one_behind_it(tmp_path, monkeypatch):
    w = World()
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, w, engine_pin=("0",))
    await broker._locks.setdefault(GPU0, asyncio.Lock()).acquire()  # card 0 busy with someone else
    broker.start()
    a = await broker.submit(**S)
    b = await broker.submit(**S)
    ja = await _until(qs, a, {"blocked"})
    jb = await _until(qs, b, {"blocked"})  # the second one was picked up too, not left 'queued'
    assert "in use" in [e for e in await qs.events(a) if e["state"] == "blocked"][0]["detail"]["reason"]
    assert ja["status"] == jb["status"] == "blocked"
    assert adapter_calls(w) == []
    broker._locks[GPU0].release()
    broker.notify_placement_changed()
    await _until(qs, a, {"done"})
    await _until(qs, b, {"done"})
    await broker.stop()


@pytest.mark.asyncio
async def test_waiting_job_is_reevaluated_when_the_pin_changes(tmp_path, monkeypatch):
    w = World()
    broker, qs, ps = await make_broker(tmp_path, monkeypatch, w, engine_pin=("0",))
    await broker._locks.setdefault(GPU0, asyncio.Lock()).acquire()
    broker.start()
    job_id = await broker.submit(**S)
    await _until(qs, job_id, {"blocked"})
    await ps.set("engine", "comfyui", ["1"])  # now impossible: the engine runs on card 0
    broker.notify_placement_changed()
    job = await _until(qs, job_id, {"failed"})
    assert "ComfyUI is limited to RTX 3060" in job["error"]
    # and back: a fresh job waits, then runs as soon as the pin is fixed and the card is free
    await ps.set("engine", "comfyui", ["0"])
    second = await broker.submit(**S)
    await _until(qs, second, {"blocked"})
    broker._locks[GPU0].release()
    broker.notify_placement_changed()
    await _until(qs, second, {"done"})
    await broker.stop()


@pytest.mark.asyncio
async def test_cancel_a_blocked_job_records_event_and_it_never_runs(tmp_path, monkeypatch):
    w = World()
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, w)
    lock = broker._locks.setdefault(GPU0, asyncio.Lock())
    await lock.acquire()
    broker.start()
    job_id = await broker.submit(**S)
    await _until(qs, job_id, {"blocked"})
    assert await broker.cancel_job(job_id) is True
    lock.release()
    broker.notify_placement_changed()
    await asyncio.sleep(0.2)
    job = await qs.get_job(job_id)
    assert job["status"] == "cancelled"
    assert "cancelled" in _states(await qs.events(job_id))
    assert adapter_calls(w) == []
    await broker.stop()


@pytest.mark.asyncio
async def test_cannot_cancel_a_finished_job(tmp_path, monkeypatch):
    w = World()
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, w)
    job_id = await broker.submit(**S)
    await broker.run_job(job_id)
    assert (await qs.get_job(job_id))["status"] == "done"
    assert await broker.cancel_job(job_id) is False


def _app(broker, *, user_id, admin):
    app = FastAPI()

    @app.middleware("http")
    async def _auth(request: Request, call_next):
        request.state.user_id, request.state.is_admin = user_id, admin
        return await call_next(request)

    app.include_router(gpu_queue.router)
    app.state.gpu_broker = broker
    return app


@pytest.mark.asyncio
@pytest.mark.parametrize("who,code", [(("u1", False), 200), (("u2", True), 200), (("u3", False), 403)])
async def test_delete_route_owner_or_admin(tmp_path, monkeypatch, who, code):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    w = World()
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, w)
    job_id = await broker.submit(**S, user_id="u1")
    app = _app(broker, user_id=who[0], admin=who[1])
    async with RealClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.delete(f"/api/images/jobs/{job_id}")
        assert r.status_code == code, r.text
        if code == 200:
            assert r.json()["status"] == "cancelled"
            assert "cancelled" in _states(await qs.events(job_id))
        assert (await c.delete("/api/images/jobs/nope")).status_code == 404


@pytest.mark.asyncio
async def test_delete_route_returns_409_once_started(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    w = World()
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, w)
    job_id = await broker.submit(**S, user_id="u1")
    await broker.run_job(job_id)
    assert (await qs.get_job(job_id))["status"] == "done"
    app = _app(broker, user_id="u1", admin=False)
    async with RealClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.delete(f"/api/images/jobs/{job_id}")
        assert r.status_code == 409, r.text


@pytest.mark.asyncio
async def test_card_lock_released_when_give_back_raises(tmp_path, monkeypatch):
    w = World()
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, w)

    async def boom(*_a, **_kw):
        raise RuntimeError("give_back exploded")

    monkeypatch.setattr(broker, "_give_back", boom)
    job_id = await broker.submit(**S)
    await broker.run_job(job_id)
    assert (await qs.get_job(job_id))["status"] == "failed"
    assert not broker.lock_for(GPU0).locked()
