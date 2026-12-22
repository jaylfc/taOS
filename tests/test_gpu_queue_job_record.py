"""GPU queue job record API: GET /api/gpu-queue/jobs/{job_id} and artifact download.

RED-FIRST: a job must finish through the broker and its record read back from the
API. Before the fix the record is empty (no timeline, gpu_id null, no owner check
on either route, host paths leaked) so these tests fail for that reason.
"""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest
from fastapi import FastAPI

from helpers.gpu_placement_helpers import make_broker
from helpers.gpu_queue_fakes import GPU0, World, PNG

RealClient = httpx.AsyncClient  # the fakes patch httpx.AsyncClient; keep the real one for the API

ALICE = {"x-user": "alice"}
BOB = {"x-user": "bob"}
ADMIN = {"x-user": "admin", "x-admin": "1"}


@pytest.fixture(autouse=True)
def _queue_on(monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")


def _app(broker) -> FastAPI:
    from tinyagentos.routes.scheduler import router  # the router the controller mounts

    app = FastAPI()
    app.include_router(router)
    app.state.gpu_broker = broker

    @app.middleware("http")
    async def stamp(request, call_next):
        h = request.headers
        if h.get("x-user"):
            request.state.user_id = h["x-user"]
        request.state.is_admin = h.get("x-admin") == "1"
        request.state.via = h.get("x-via", "session")
        request.state.agent_name = h.get("x-agent")
        return await call_next(request)

    return app


def _client(app) -> httpx.AsyncClient:
    return RealClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def _finished_job(tmp_path, monkeypatch, world=None, **kwargs):
    """Submit through the broker with a fake engine, run it to completion, return (broker, qs, job_id)."""
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, world or World())
    job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None, user_id="alice", **kwargs)
    await broker.run_job(job_id)
    return broker, qs, job_id


async def _wait_done(broker, job_id, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        job = await broker.store.get_job(job_id)
        if job and job["status"] in ("done", "failed", "cancelled"):
            return job
        await _sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish in time")


async def _sleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


@pytest.mark.asyncio
async def test_real_finished_job_has_a_timeline_and_card(tmp_path, monkeypatch):
    broker, _qs, job_id = await _finished_job(tmp_path, monkeypatch)
    await _wait_done(broker, job_id)

    async with _client(_app(broker)) as c:
        r = await c.get(f"/api/gpu-queue/jobs/{job_id}", headers=ALICE)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["job_id"] == job_id
        assert body["status"] == "done"
        assert body["gpu_id"] == GPU0
        # the timeline is rebuilt from the broker's event rows, not from a stored column
        assert body["hold_timeline"], "a real finished job must have a timeline"
        assert body["hold_timeline"]["queued"] > 0
        assert body["hold_timeline"]["done"] > body["hold_timeline"]["queued"]
        for stage in ("idle_wait", "zero_proc_verified", "smoke_verified"):
            assert stage not in body["hold_timeline"]
        assert body["stage_seconds"], "stage_seconds must be non-empty"
        assert body["lease_id"] is None


@pytest.mark.asyncio
async def test_real_finished_job_serves_artifact_without_host_path(tmp_path, monkeypatch):
    broker, _qs, job_id = await _finished_job(tmp_path, monkeypatch)
    job = await broker.store.get_job(job_id)
    assert job and job["result_path"], "a finished job must have a result file"
    assert (job["result_path"]).endswith(".png")

    async with _client(_app(broker)) as c:
        body = (await c.get(f"/api/gpu-queue/jobs/{job_id}", headers=ALICE)).json()
        art = body["result_artifacts"][0]
        assert art["url"].startswith(f"/api/gpu-queue/jobs/{job_id}/artifacts/")
        assert job["result_path"] not in art["url"]
        assert job["result_path"] not in str(body)
        assert "path" not in art
        ar = await c.get(art["url"], headers=ALICE)
        assert ar.status_code == 200, ar.text
        assert ar.content == PNG


@pytest.mark.asyncio
async def test_artifact_url_is_url_encoded(tmp_path, monkeypatch):
    broker, qs, job_id = await _finished_job(tmp_path, monkeypatch)
    odd = "a b&c.png"
    result_path = str(broker.results_dir / odd)
    Path(result_path).parent.mkdir(parents=True, exist_ok=True)
    Path(result_path).write_bytes(b"\x89PNG fake")
    await qs.update_job(job_id, result_path=result_path)
    job = await broker.store.get_job(job_id)
    assert job and job["result_path"] == result_path

    async with _client(_app(broker)) as c:
        body = (await c.get(f"/api/gpu-queue/jobs/{job_id}", headers=ALICE)).json()
        art = body["result_artifacts"][0]
        assert art["name"] == odd
        assert art["url"].endswith(quote(odd, safe=""))
        assert " " not in art["url"]
        ar = await c.get(art["url"], headers=ALICE)
        assert ar.status_code == 200, ar.text
        assert ar.content == b"\x89PNG fake"


@pytest.mark.asyncio
async def test_owner_admin_and_foreign_on_both_routes(tmp_path, monkeypatch):
    broker, _qs, job_id = await _finished_job(tmp_path, monkeypatch)
    await _wait_done(broker, job_id)

    async with _client(_app(broker)) as c:
        # job record
        assert (await c.get(f"/api/gpu-queue/jobs/{job_id}", headers=ALICE)).status_code == 200
        assert (await c.get(f"/api/gpu-queue/jobs/{job_id}", headers=ADMIN)).status_code == 200
        assert (await c.get(f"/api/gpu-queue/jobs/{job_id}", headers=BOB)).status_code == 403
        assert (await c.get("/api/gpu-queue/jobs/nope", headers=ALICE)).status_code == 404
        assert (await c.get("/api/gpu-queue/jobs/nope", headers=BOB)).status_code == 404
        # artifact route
        body = (await c.get(f"/api/gpu-queue/jobs/{job_id}", headers=ALICE)).json()
        url = body["result_artifacts"][0]["url"]
        assert (await c.get(url, headers=ALICE)).status_code == 200
        assert (await c.get(url, headers=ADMIN)).status_code == 200
        assert (await c.get(url, headers=BOB)).status_code == 403
        assert (await c.get(url.replace(job_id, "nope"), headers=ALICE)).status_code == 404


@pytest.mark.asyncio
async def test_timeline_keeps_the_end_of_a_job_with_very_many_events(tmp_path, monkeypatch):
    """Every bump writes an event; the store's event list stops at 500."""
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref=None, user_id="alice")
    for _ in range(520):
        await qs.add_event(job_id, "bumped")
    await broker.run_job(job_id)
    await _wait_done(broker, job_id)

    async with _client(_app(broker)) as c:
        timeline = (await c.get(f"/api/gpu-queue/jobs/{job_id}", headers=ALICE)).json()["hold_timeline"]
    assert timeline["queued"] < timeline["done"]
    assert "running" in timeline
