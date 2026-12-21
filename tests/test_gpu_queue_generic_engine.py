"""GPU queue generic model servers (llama-server / dexter / tts / python-server).

A queued job may declare a generic engine: {engine, model_files: [{url, sha256, filename}],
gpu_id, vram_mb, port_range, command, health_url, payload}. The broker downloads and
SHA-verifies the files, starts the server pinned strictly to the leased GPU
(CUDA_VISIBLE_DEVICES), polls health_url, runs the job payload, and cleanly stops the
server and tears down its mounts/proxy even on error.

The broker is exercised with fake HTTP servers (httpx.MockTransport) and a fake launcher
that records the command/env instead of starting a process, so the tests pin the contract,
not a runtime.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os

import httpx
import pytest

from helpers.gpu_queue_fakes import GPU0, World, install
from tinyagentos.gpu_probe import GpuDevice
from tinyagentos.gpu_broker.broker import BrokerTimings, GpuBroker
from tinyagentos.gpu_broker.queue_store import QueueStore
from tinyagentos.gpu_broker.registry import EngineSpec
from tinyagentos.gpu_broker.adapters import StrataCtlAdapter
from tinyagentos.gpu_placement_store import GpuPlacementStore

FAST = BrokerTimings(poll_s=0.01, ready_timeout_s=5, free_timeout_s=2, vram_timeout_s=2,
                     hold_margin_s=60, renew_every_s=0.05)

MODEL = b"model-bytes"
MODEL_SHA = hashlib.sha256(MODEL).hexdigest()
WRONG_SHA = "0" * 64


class FakeWorld(World):
    """Fake model server + fake GPU probe on a shared card."""

    def __init__(self, *, healthy=True, run_ok=True, sha_serves=None, health_fails=None):
        super().__init__()
        self.healthy = healthy
        self.run_ok = run_ok
        self.sha_serves = sha_serves or {}  # filename -> body served for sha checks
        self.health_fails = health_fails or 0  # consecutive /health 503 before OK
        self.servers: list[dict] = []  # launched (command, env)
        self.stops: list[dict] = []
        self.payloads: list[dict] = []
        self.health_polls = 0

    def router(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/__model__":
            return httpx.Response(200, content=self.sha_serves.get("model.gguf", MODEL))
        if path == "/health":
            self.health_polls += 1
            if self.health_polls <= self.health_fails:
                return httpx.Response(503, json={"ok": False})
            return httpx.Response(200, json={"ok": True})
        if path == "/run":
            self.payloads.append(json.loads(req.content) if req.content else {})
            if not self.run_ok:
                return httpx.Response(500, json={"error": "boom"})
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404)

    def probe(self):
        self.calls.append(("probe", "vram", self.used_mb()))
        return [GpuDevice(uuid=GPU0, index=0, name="RTX 3090", total_mb=24576, used_mb=self.used_mb())]


def _launcher(world):
    """A stand-in for the container launcher: records the launch, returns a stop callable."""

    async def launch(command, env):
        world.servers.append({"command": list(command), "env": dict(env)})
        stops = world.stops

        async def stop():
            stops.append({"command": list(command), "env": dict(env)})

        return stop

    return launch


def _payload(engine="llama-server", model_files=None, **over):
    base = {
        "engine": engine,
        "model_files": model_files if model_files is not None else
            [{"url": "http://model.test:1/__model__", "sha256": MODEL_SHA, "filename": "model.gguf"}],
        "gpu_id": "0",
        "vram_mb": 4096,
        "port_range": [30000, 32767],
        "command": ["llama-server", "-m", "{model}", "--port", "{port}"],
        "health_url": "http://127.0.0.1:{port}/health",
        "run_url": "http://127.0.0.1:{port}/run",
        "payload": {"input": "hello"},
    }
    base.update(over)
    return base


def _make(tmp_path, monkeypatch, world, *, staging_root, launch=None):
    install(monkeypatch, world)
    qs = QueueStore(tmp_path / "q.db")

    ps = GpuPlacementStore(tmp_path / "p.db")
    # placement initialised by the caller
    broker = GpuBroker(store=qs, placement=ps, adapters={"strata": StrataCtlAdapter(
        EngineSpec("strata", "strata-ctl", "http://strata.test:30187", "S", "0", True, True),
        token="tok-strata", poll_s=0.01)}, probe=world.probe, image_engine="strata",
        default_engine="strata", poster=None, timings=FAST)
    broker.generic_launch = launch or _launcher(world)
    broker.staging_root = staging_root
    return qs, ps, broker


@pytest.mark.asyncio
async def test_generic_engine_sha_mismatch_fails_before_gpu_hold(tmp_path, monkeypatch):
    world = FakeWorld()
    staging_root = tmp_path / "models"
    qs, ps, broker = _make(tmp_path, monkeypatch, world, staging_root=staging_root)
    await qs.init()
    await ps.init()
    await ps.set("engine", "strata", ["0"])

    job_id = await broker.submit(prompt="x", size="512x512", chat_ref=None, agent="ann",
                                payload=_payload(model_files=[{"url": "http://model.test:1/__model__",
                                                              "sha256": WRONG_SHA, "filename": "model.gguf"}]))
    await asyncio.wait_for(broker.run_job(job_id), timeout=15)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed", job
    assert "SHA" in (job["error"] or "") or "sha" in (job["error"] or "").lower(), job["error"]
    # no server was ever launched and no GPU was held for the bad model
    assert world.servers == []
    assert world.stops == []
    assert not (staging_root / job_id).exists(), "a failed stage must not leave the model behind"


@pytest.mark.asyncio
async def test_generic_engine_runs_pinned_and_tears_down(tmp_path, monkeypatch):
    world = FakeWorld()
    staging_root = tmp_path / "models"
    qs, ps, broker = _make(tmp_path, monkeypatch, world, staging_root=staging_root)
    await qs.init()
    await ps.init()
    await ps.set("engine", "strata", ["0"])

    job_id = await broker.submit(prompt="x", size="512x512", chat_ref=None, agent="ann", payload=_payload())
    await asyncio.wait_for(broker.run_job(job_id), timeout=15)
    job = await qs.get_job(job_id)
    assert job["status"] == "done", job
    # the server was started pinned to the leased GPU 0 and given the staged model
    assert len(world.servers) == 1, world.servers
    launch = world.servers[0]
    assert launch["env"]["CUDA_VISIBLE_DEVICES"] == "0"
    assert launch["env"]["TAOS_PORT"].isdigit()
    assert launch["command"][-1] == launch["env"]["TAOS_PORT"]
    assert launch["command"][1] == "-m"
    assert launch["command"][2].endswith("model.gguf")
    # health was polled and the workload was posted to the server
    assert world.health_polls >= 1
    assert world.payloads and world.payloads[0]["input"] == "hello"
    # the server was stopped and the staged mount removed, even on success
    assert len(world.stops) == 1, world.stops
    assert not (staging_root / job_id).exists(), "staged model must be removed after the job"
    assert (await qs.get_job(job_id))["status"] == "done"


@pytest.mark.asyncio
async def test_generic_engine_tears_down_when_workload_fails(tmp_path, monkeypatch):
    world = FakeWorld(run_ok=False)
    staging_root = tmp_path / "models"
    qs, ps, broker = _make(tmp_path, monkeypatch, world, staging_root=staging_root)
    await qs.init()
    await ps.init()
    await ps.set("engine", "strata", ["0"])

    job_id = await broker.submit(prompt="x", size="512x512", chat_ref=None, agent="ann", payload=_payload())
    await asyncio.wait_for(broker.run_job(job_id), timeout=15)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed", job
    # the server was still stopped and the mount torn down after the workload error
    assert len(world.stops) == 1, world.stops
    assert not (staging_root / job_id).exists()


@pytest.mark.asyncio
async def test_generic_engine_tears_down_when_server_never_healthy(tmp_path, monkeypatch):
    world = FakeWorld(healthy=True, health_fails=10 ** 9)
    staging_root = tmp_path / "models"
    qs, ps, broker = _make(tmp_path, monkeypatch, world, staging_root=staging_root)
    await qs.init()
    await ps.init()
    await ps.set("engine", "strata", ["0"])

    job_id = await broker.submit(prompt="x", size="512x512", chat_ref=None, agent="ann", payload=_payload())
    broker.generic_ready_timeout_s = 1.0
    await asyncio.wait_for(broker.run_job(job_id), timeout=15)
    job = await qs.get_job(job_id)
    assert job["status"] == "failed", job
    assert "not healthy" in (job["error"] or ""), job["error"]
    assert len(world.stops) == 1, world.stops
    assert not (staging_root / job_id).exists()