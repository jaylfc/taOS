"""GPU queue job record API: GET /api/gpu-queue/jobs/{job_id} and artifact download.

RED-FIRST: this test must fail against the tree before the route exists
(404 on /api/gpu-queue/jobs/{id}), then pass once routes/gpu_queue_jobs.py is
implemented and mounted.
"""
from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from helpers.gpu_placement_helpers import make_broker
from helpers.gpu_queue_fakes import GPU0, World

RealClient = httpx.AsyncClient  # the fakes patch httpx.AsyncClient; keep the real one for the API

ALICE = {"x-user": "alice"}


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


@pytest.mark.asyncio
async def test_gpu_queue_job_record_exposes_lease_timeline_and_artifacts(tmp_path, monkeypatch):
    broker, qs, _ps = await make_broker(tmp_path, monkeypatch, World())
    job_id = await qs.create_job(
        prompt="a fox", size="512x512", chat_ref="c1", agent=None, user_id="alice",
        engine="comfyui", app=None, lease_id="lease-abc123", gpu_id=GPU0,
    )
    now = time.time()
    timeline = {
        "queued": now,
        "idle_wait": now + 10,
        "unloaded": now + 20,
        "started": now + 30,
        "stopped": now + 60,
        "zero_proc_verified": now + 61,
        "reloaded": now + 70,
        "smoke_verified": now + 75,
        "done": now + 80,
    }
    await qs.set_hold_timeline(job_id, timeline)
    await qs.update_job(job_id, status="done", finished_at=now + 80)
    result_path = str(broker.results_dir / f"{job_id}.png")
    broker.results_dir.mkdir(parents=True, exist_ok=True)
    Path(result_path).write_bytes(b"\x89PNG fake")
    await qs.update_job(job_id, result_path=result_path)

    async with _client(_app(broker)) as c:
        r = await c.get(f"/api/gpu-queue/jobs/{job_id}", headers=ALICE)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["job_id"] == job_id
        assert body["lease_id"] == "lease-abc123"
        assert body["gpu_id"] == GPU0
        assert body["engine"] == "comfyui"
        assert body["status"] == "done"
        assert body["hold_timeline"], "hold_timeline must be non-empty"
        assert set(body["hold_timeline"]) == set(timeline)
        assert body["stage_seconds"], "stage_seconds must be non-empty"
        assert body["stage_seconds"]["queued"] == 10.0
        assert body["stage_seconds"]["done"] is None  # last stage has no successor
        assert body["result_artifacts"], "result_artifacts must be non-empty"
        art = body["result_artifacts"][0]
        assert art["url"].startswith("/api/gpu-queue/jobs/")
        assert art["path"] == result_path

        # the artifact is retrievable over HTTP without touching host files
        ar = await c.get(art["url"], headers=ALICE)
        assert ar.status_code == 200, ar.text
        assert ar.content == b"\x89PNG fake"

        # a missing job is 404
        assert (await c.get("/api/gpu-queue/jobs/nope", headers=ALICE)).status_code == 404
