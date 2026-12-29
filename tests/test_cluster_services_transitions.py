"""Worker services that change state while something else is going on (#5156)."""
from __future__ import annotations

import asyncio
import json
import os
import sys
from types import SimpleNamespace

import httpx
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from test_gpu_broker_worker_probe import FakeCluster, FakeWorker, World, _app
from test_worker_service_gate_faults import _base, _ctl, _gate, _req, _token, _write_manifest

from tinyagentos.cluster.service_registry import (
    _service_lock,
    bind_offline_hook,
    handle_heartbeat_services,
    handle_worker_offline,
    merge_worker_services,
)
from tinyagentos.cluster.service_store import ClusterServiceStore
from tinyagentos.gpu_broker import service as broker_service
from tinyagentos.worker.service_drain import DRAIN_IDLE_S

_SVC = {"id": "svc-c1", "label": "Comfy", "kind": "comfyui", "capabilities": ["image"], "cards": ["GPU-1"],
        "control": False}


async def _cluster(tmp_path, monkeypatch, svcs):
    world = World(loads_to_ready=1)
    app, _qs = await _app(tmp_path, monkeypatch, world, FakeCluster(FakeWorker(world, "w1")), [])
    app.state.config.server.pop("gpu_image_engine", None)
    st = ClusterServiceStore(tmp_path / "cs.db")
    await st.init()
    app.state.cluster_service_store = st
    await merge_worker_services(st, worker="w1", services=svcs)
    return app, st


@pytest.mark.asyncio
@pytest.mark.parametrize("back", [True, False])
async def test_queued_offline_hook_does_not_undo_a_reconnect(tmp_path, back):
    st = ClusterServiceStore(tmp_path / "cs.db")
    await st.init()
    try:
        worker = SimpleNamespace(status="offline")
        mgr = SimpleNamespace(get_worker=lambda name: worker)
        app = SimpleNamespace(state=SimpleNamespace(cluster_service_store=st, cluster_manager=mgr))
        await merge_worker_services(st, worker="w1", services=[_SVC])
        bind_offline_hook(app, mgr)
        async with _service_lock(app):
            mgr._offline_hook("w1")
            await asyncio.sleep(0)
            if back:
                worker.status = "online"
        await asyncio.gather(*list(mgr._offline_tasks))
        assert (await st.get("svc-c1"))["status"] == ("online" if back else "offline")
    finally:
        await st.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("services", [[_SVC], None])
async def test_updating_worker_takes_no_new_jobs_and_keeps_the_running_one(tmp_path, monkeypatch, services):
    app, st = await _cluster(tmp_path, monkeypatch, [_SVC])
    b = await broker_service.get_broker(app)
    try:
        app.state.cluster_manager = SimpleNamespace(get_worker=lambda name: SimpleNamespace(status="updating"))
        b.engine_use["job-1"] = "svc-c1"
        await handle_heartbeat_services(app, "w1", None, services)
        assert (await st.get("svc-c1"))["status"] == "updating"
        assert "svc-c1" in b.adapters and "svc-c1" in b.retiring
        with pytest.raises(Exception, match="no image engine"):
            await b.submit(prompt="p", size="1x1", chat_ref=None)
    finally:
        await b.stop()
        await st.close()


@pytest.mark.asyncio
async def test_image_engine_moves_on_when_its_service_becomes_control_only(tmp_path, monkeypatch):
    app, st = await _cluster(tmp_path, monkeypatch, [_SVC, dict(_SVC, id="svc-c2")])
    b = await broker_service.get_broker(app)
    try:
        assert b.image_engine == "svc-c1"
        await handle_heartbeat_services(
            app, "w1", "online", [dict(_SVC, kind="strata-ctl", control=True), dict(_SVC, id="svc-c2")])
        assert set(b.adapters) == {"svc-c1", "svc-c2"}
        assert b.image_engine == "svc-c2"
    finally:
        await b.stop()
        await st.close()


@pytest.mark.asyncio
async def test_worker_going_offline_during_broker_build_is_not_missed(tmp_path, monkeypatch):
    app, st = await _cluster(tmp_path, monkeypatch, [_SVC])
    building, go_on = asyncio.Event(), asyncio.Event()
    from tinyagentos.gpu_broker import queue_config
    load = queue_config.load

    async def slow_load(broker):
        building.set()
        await go_on.wait()
        return await load(broker)

    monkeypatch.setattr(queue_config, "load", slow_load)
    build = asyncio.create_task(broker_service.get_broker(app))
    try:
        await building.wait()
        gone = asyncio.create_task(handle_worker_offline(app, "w1"))
        # Enough turns for an unguarded offline step to finish before the broker is installed.
        await asyncio.wait({gone}, timeout=0.3)
        go_on.set()
        b = await build
        await gone
        assert "svc-c1" not in b.adapters
        assert app.state.gpu_broker is None
    finally:
        go_on.set()
        await st.close()


class _Now:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _ok(request):
    return httpx.Response(200, json={"path": request.url.path})


async def _status(gate, method, path, body=b"", job=None):
    req = _req(method, "svc-a", path, body)
    if job is not None:
        req.headers = [*req.headers, ("X-Taos-Holder", job)]
    return (await gate.handle(req)).status


@pytest.mark.asyncio
async def test_removed_service_lets_the_picture_finish_and_takes_no_new_one(tmp_path):
    directory, now = tmp_path / "services", _Now()
    _write_manifest(directory, "a.json", _base())
    gate = _gate([], services_dir=directory, transport=httpx.MockTransport(_ok), clock=now)
    assert await _status(gate, "POST", "/prompt", b"{}") == 200
    (directory / "a.json").unlink()
    assert gate.heartbeat_services() == []
    for _ in range(4):  # polling keeps the route for longer than the quiet limit
        now.t += DRAIN_IDLE_S - 1
        assert gate.heartbeat_services() == []
        assert await _status(gate, "GET", "/history/p1") == 200
    assert await _status(gate, "POST", "/prompt", b"{}") == 404
    assert await _status(gate, "GET", "/view") == 200
    assert await _status(gate, "POST", "/free", b"{}") == 200
    now.t += DRAIN_IDLE_S
    gate.heartbeat_services()
    assert await _status(gate, "GET", "/history/p1") == 404


@pytest.mark.asyncio
async def test_removed_service_without_work_is_gone_at_once(tmp_path):
    directory = tmp_path / "services"
    _write_manifest(directory, "a.json", _base())
    gate = _gate([], services_dir=directory, transport=httpx.MockTransport(_ok), clock=_Now())
    assert await _status(gate, "POST", "/prompt", b"{}") == 200
    assert await _status(gate, "GET", "/view") == 200
    (directory / "a.json").unlink()
    gate.heartbeat_services()
    assert await _status(gate, "GET", "/view") == 404


@pytest.mark.asyncio
async def test_removed_service_serves_only_the_job_that_holds_it(tmp_path):
    directory, now = tmp_path / "services", _Now()
    local = {"url": "http://127.0.0.1:9"}
    _write_manifest(directory, "a.json", _base(ctl=_ctl(local, _token(tmp_path))))
    gate = _gate([], services_dir=directory, transport=httpx.MockTransport(_ok), clock=now)
    mine, other = json.dumps({"holder": "job-1"}).encode(), json.dumps({"holder": "job-2"}).encode()
    assert await _status(gate, "POST", "/engine/load", mine) == 200
    (directory / "a.json").unlink()
    assert gate.heartbeat_services() == []
    assert await _status(gate, "POST", "/engine/load", other) == 404
    assert await _status(gate, "POST", "/prompt", b"{}") == 404
    assert await _status(gate, "POST", "/prompt", b"{}", job="job-2") == 404
    assert await _status(gate, "POST", "/prompt", b"{}", job="job-1") == 200
    assert await _status(gate, "GET", "/view") == 200
    assert await _status(gate, "POST", "/engine/renew", mine) == 200
    assert await _status(gate, "POST", "/engine/unload", mine) == 200
    assert await _status(gate, "GET", "/engine/status") == 200
    assert await _status(gate, "POST", "/engine/load", mine) == 404
    assert await _status(gate, "POST", "/prompt", b"{}", job="job-1") == 404


@pytest.mark.asyncio
async def test_link_loss_still_releases_a_removed_service(tmp_path):
    directory, now, calls = tmp_path / "services", _Now(), []

    def answer(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={})

    _write_manifest(directory, "a.json", _base(ctl=_ctl({"url": "http://127.0.0.1:9"}, _token(tmp_path))))
    gate = _gate([], services_dir=directory, transport=httpx.MockTransport(answer), clock=now)
    assert await _status(gate, "POST", "/engine/load", b'{"holder": "job-1"}') == 200
    (directory / "a.json").unlink()
    gate.heartbeat_services()
    await gate.on_link_down_for(DRAIN_IDLE_S * 2)
    assert calls[-1] == "/engine/unload"
    gate.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("restarted", [False, True])
async def test_service_removed_during_link_loss_is_still_released(tmp_path, restarted):
    """The grace is longer than the quiet limit, and the file goes away in between."""
    directory, now, calls = tmp_path / "services", _Now(), []

    def answer(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={"holder": "fp1:job-1", "op": "ready"})

    ctl = _ctl({"url": "http://127.0.0.1:9"}, _token(tmp_path), 300)
    _write_manifest(directory, "a.json", _base(ctl=ctl))
    gate = _gate([], services_dir=directory, transport=httpx.MockTransport(answer), clock=now)
    assert await _status(gate, "POST", "/engine/load", b'{"holder": "job-1"}') == 200
    if restarted:  # a restarted worker remembers no holder and asks the engine
        gate._last_holder.clear()
    await gate.on_link_down()
    now.t += DRAIN_IDLE_S + 1
    (directory / "a.json").unlink()
    assert gate.heartbeat_services() == []
    now.t += 120
    await gate._sweep(now=now.t)
    assert calls[-1] == "/engine/unload"
    await gate.on_link_up()
    gate.heartbeat_services()
    now.t += DRAIN_IDLE_S
    gate.heartbeat_services()
    assert await _status(gate, "GET", "/engine/status") == 404
    gate.stop()


@pytest.mark.asyncio
async def test_a_picture_names_its_job_to_the_worker_and_not_to_the_engine(tmp_path, monkeypatch):
    from tinyagentos.asset_gen import comfyui_client
    from tinyagentos.gpu_broker.adapters import ComfyUIAdapter
    from tinyagentos.gpu_broker.registry import EngineSpec

    sent = []

    def controller_side(request):
        sent.append((request.url.path, request.headers.get("x-taos-holder")))
        return httpx.Response(500)

    monkeypatch.setattr(comfyui_client, "make_http_client",
                        lambda **_kw: httpx.AsyncClient(transport=httpx.MockTransport(controller_side)))
    assert await ComfyUIAdapter(EngineSpec("c", "comfyui", "http://c.test")).run({}, holder="job-1") is None
    assert sent == [("/prompt", "job-1")]

    seen = []

    def engine_side(request):
        seen.append(dict(request.headers))
        return httpx.Response(200, json={})

    directory = tmp_path / "services"
    _write_manifest(directory, "a.json", _base())
    gate = _gate([], services_dir=directory, transport=httpx.MockTransport(engine_side), clock=_Now())
    assert await _status(gate, "POST", "/prompt", b"{}", job="job-1") == 200
    assert "x-taos-holder" not in seen[0]
