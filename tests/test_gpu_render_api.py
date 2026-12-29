"""Render jobs over HTTP: submit, records and frames, who may see what, and taosctl."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from helpers.gpu_render_fakes import RenderWorld
from helpers.gpu_render_world import SCENE, _make, render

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
    return client.post("/api/gpu/render-jobs", params=data, content=scene, headers=headers)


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


async def _raw_submit(broker, *, user="u1", blocks=(), end=True, declared=None):
    """Drive the route by hand: (status, how often the body was asked for). ``end=False`` drops the line."""
    from tinyagentos.routes import gpu_render

    app = FastAPI()
    app.state.gpu_broker = broker
    app.include_router(gpu_render.router)
    messages = [{"type": "http.request", "body": b, "more_body": True} for b in blocks]
    messages.append({"type": "http.request", "body": b"", "more_body": False} if end else {"type": "http.disconnect"})
    asked, sent = [], []

    async def receive():
        asked.append(1)
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    headers = [] if declared is None else [(b"content-length", str(declared).encode())]
    scope = {"type": "http", "method": "POST", "path": "/api/gpu/render-jobs", "raw_path": b"/api/gpu/render-jobs",
             "query_string": b"first=1&last=2", "headers": headers, "http_version": "1.1", "scheme": "http",
             "client": ("127.0.0.1", 1), "server": ("test", 80), "root_path": "",
             "state": {"user_id": user, "is_admin": False, "via": "session"} if user else {}}
    try:
        await app(scope, receive, send)
    except Exception:  # noqa: BLE001 - a dropped line raises out of the app; what is left behind is the point
        pass
    status = next((m["status"] for m in sent if m["type"] == "http.response.start"), None)
    return status, len(asked)


def _kept(broker) -> list:
    where = broker.results_dir / "render"
    return sorted(where.rglob("*")) if where.exists() else []


def test_the_scene_goes_straight_to_the_job_folder_not_through_tmp(api, monkeypatch):
    import tempfile

    def no_temporary_files(*args, **kwargs):
        raise AssertionError("the upload was spooled to a temporary file")

    monkeypatch.setattr(tempfile, "SpooledTemporaryFile", no_temporary_files)
    monkeypatch.setattr("starlette.formparsers.SpooledTemporaryFile", no_temporary_files, raising=False)
    scene = b"BLENDER" + bytes(3 * 1024 * 1024)
    r = _post(api.client, {"x-test-user": "u1"}, scene=scene)
    assert r.status_code == 202, r.text
    assert render.scene_path(api.broker, r.json()["job_id"]).read_bytes() == scene


def test_nothing_of_the_upload_is_read_before_sign_in_and_the_size_check(api):
    stranger = api.loop.run_until_complete(_raw_submit(api.broker, user=None, blocks=[b"BLENDER"]))
    assert stranger == (401, 0)
    r = api.client.put("/api/gpu/queue/config", json={"render_max_scene_mb": 1}, headers={"x-test-user": "root"})
    assert r.status_code == 200, r.text
    said = api.loop.run_until_complete(_raw_submit(api.broker, blocks=[b"BLENDER"], declared=2 * 1024 * 1024))
    assert said == (413, 0)


def test_a_body_that_grows_past_the_limit_leaves_nothing(api):
    r = api.client.put("/api/gpu/queue/config", json={"render_max_scene_mb": 1}, headers={"x-test-user": "root"})
    assert r.status_code == 200, r.text
    blocks = [b"BLENDER" + bytes(600_000), bytes(600_000), bytes(600_000)]  # no length declared
    status, asked = api.loop.run_until_complete(_raw_submit(api.broker, blocks=blocks))
    assert status == 413 and asked < 4 and _kept(api.broker) == []


def test_a_broken_upload_leaves_nothing(api):
    status, asked = api.loop.run_until_complete(
        _raw_submit(api.broker, blocks=[b"BLENDER" + bytes(100_000)], end=False))
    assert asked >= 2 and status != 202 and _kept(api.broker) == []
    assert api.loop.run_until_complete(api.store.waiting_jobs()) == []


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
        def upload(self, path, params, file):
            seen.append(("upload", path, params, str(file)))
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


@pytest.mark.asyncio
async def test_app_start_up_takes_up_a_render_left_in_the_queue(app, monkeypatch):
    """The real lifespan, with only the memory store check stubbed: nobody sends a request."""
    from tinyagentos import memory_store_guard
    from tinyagentos.gpu_broker import service

    async def no_store(data_dir):
        return None

    seen = []

    async def fake_broker(started):
        seen.append(started)

    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    monkeypatch.setattr(memory_store_guard, "check_at_startup", no_store)
    monkeypatch.setattr(service, "get_broker", fake_broker)
    await app.state.gpu_queue_store.init()
    await app.state.gpu_queue_store.create_job(job_id="abc123", kind="render", settings={}, prompt="", size="",
                                               chat_ref=None, agent=None, user_id="u1", engine="blender")
    await app.state.gpu_queue_store.close()
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(app.state.render_resume, 30)
    assert seen == [app]


@pytest.mark.asyncio
async def test_non_blend_is_refused_on_first_bytes_with_nothing_left(api):
    """A non-.blend stream must be rejected on its first bytes without reading the rest or leaving a folder."""
    blocks = [b"NOTBLEND" * 1024] + [b"X" * 1024] * 9
    status, reads = await _raw_submit(api.broker, blocks=blocks)
    assert status == 400
    assert reads == 1, f"expected early reject on first chunk, read {reads}"
    render_dir = api.broker.results_dir / "render"
    assert not render_dir.exists() or not list(render_dir.iterdir())


def test_failing_submit_leaves_no_folder_and_keeps_existing_jobs(api, monkeypatch):
    """If render.submit fails after upload, its scene folder is removed; existing DB-backed jobs stay."""
    from tinyagentos.gpu_broker import render as render_mod

    r_ok = _post(api.client, {"x-test-user": "u1"})
    assert r_ok.status_code == 202
    keep_id = r_ok.json()["job_id"]

    async def boom(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(render_mod, "submit", boom)
    with pytest.raises(RuntimeError, match="db down"):
        _post(api.client, {"x-test-user": "u1"})
    dirs = sorted(p.name for p in (api.broker.results_dir / "render").iterdir())
    assert dirs == [keep_id], dirs
