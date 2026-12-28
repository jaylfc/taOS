"""Red-first regression tests for PR #5181 CodeRabbit review findings."""

from __future__ import annotations

import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from tinyagentos.cli.taosctl.client import TaosClient, TransportError
from tinyagentos.engine_ctl import blender_ctl
from tinyagentos.gpu_broker import render
from tinyagentos.gpu_broker.blender_adapter import BlenderCtlAdapter
from tinyagentos.gpu_broker.errors import EngineError
from tinyagentos.gpu_broker.registry import EngineConfigError, EngineSpec
from tinyagentos.routes.gpu_render import render_caller


def _spec(url: str = "http://127.0.0.1:30191", gpu: str = "0") -> EngineSpec:
    return EngineSpec(name="blender", kind="blender", url=url, gpu=gpu)


def test_blender_adapter_rejects_plain_http_non_loopback():
    # Loopback HTTP and HTTPS / taos-worker are allowed.
    BlenderCtlAdapter(_spec("http://127.0.0.1:30191"), "tok")
    BlenderCtlAdapter(_spec("http://localhost:30191"), "tok")
    BlenderCtlAdapter(_spec("https://render.example.com:30191"), "tok")
    BlenderCtlAdapter(_spec("taos-worker://node-1:30191"), "tok")

    # Remote plain HTTP must be rejected at build time.
    with pytest.raises(EngineConfigError):
        BlenderCtlAdapter(_spec("http://10.0.0.5:30191"), "tok")


@pytest.mark.asyncio
async def test_blender_adapter_stop_keeps_job_id_when_still_running():
    adapter = BlenderCtlAdapter(_spec(), "tok")
    adapter.job_id = "job-1"
    resp = MagicMock()
    resp.json.return_value = {"state": "running", "job": "job-1"}
    adapter._call = AsyncMock(return_value=resp)

    with pytest.raises(EngineError):
        await adapter.stop()
    assert adapter.job_id == "job-1"

    fr = await adapter.free()
    assert fr.confirmed is False
    assert adapter.job_id == "job-1"


def test_sandbox_argv_cpu_hides_gpus_and_multi_card_nvidia_and_amd(monkeypatch):
    # Fake a 2-GPU host so /dev/nvidia0 and /dev/nvidia1 both exist.
    fake_devs = ["/dev/nvidia0", "/dev/nvidia1", "/dev/nvidiactl", "/dev/dri", "/dev/kfd"]
    monkeypatch.setattr(blender_ctl.glob, "glob", lambda pat: fake_devs[:3] if "nvidia" in pat else [])
    monkeypatch.setattr(blender_ctl.os.path, "exists", lambda p: p in fake_devs)

    # CPU ("none"): hides all GPU device nodes and clears visibility vars.
    argv_cpu = blender_ctl.sandbox_argv("/usr/bin/bwrap", "/opt/blender/blender", "/opt/render.py", "/tmp/j1", device="cpu")
    joined_cpu = " ".join(argv_cpu)
    assert "/dev/dri" not in joined_cpu
    assert "/dev/kfd" not in joined_cpu
    assert "/dev/nvidia" not in joined_cpu
    assert "CUDA_VISIBLE_DEVICES" in argv_cpu

    # Card 1 of 2 NVIDIA: binds ALL nvidia nodes, sets CUDA_VISIBLE_DEVICES=<uuid>, no AMD vars.
    argv_nv = blender_ctl.sandbox_argv("/usr/bin/bwrap", "/opt/blender/blender", "/opt/render.py", "/tmp/j1", device="nvidia:GPU-card-1")
    assert "/dev/nvidia0" in argv_nv
    assert "/dev/nvidia1" in argv_nv
    assert "/dev/nvidiactl" in argv_nv
    assert argv_nv[argv_nv.index("CUDA_VISIBLE_DEVICES") + 1] == "GPU-card-1"
    assert "HIP_VISIBLE_DEVICES" not in argv_nv
    assert "ROCR_VISIBLE_DEVICES" not in argv_nv

    # Card 1 of 2 AMD: sets ONLY ROCR_VISIBLE_DEVICES=1, never HIP_VISIBLE_DEVICES alongside it.
    argv_amd = blender_ctl.sandbox_argv("/usr/bin/bwrap", "/opt/blender/blender", "/opt/render.py", "/tmp/j1", device="amd:1")
    assert argv_amd[argv_amd.index("ROCR_VISIBLE_DEVICES") + 1] == "1"
    assert "HIP_VISIBLE_DEVICES" not in argv_amd
    assert "CUDA_VISIBLE_DEVICES" not in argv_amd


def test_render_in_blender_refuses_when_assigned_gpu_not_found(monkeypatch):
    import sys

    fake_prefs = SimpleNamespace(compute_device_type="", devices=[], get_devices=lambda: None)
    fake_bpy = SimpleNamespace(
        context=SimpleNamespace(preferences=SimpleNamespace(addons={"cycles": SimpleNamespace(preferences=fake_prefs)})),
    )
    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)
    scene = SimpleNamespace(render=SimpleNamespace(engine="CYCLES"), cycles=SimpleNamespace(device=""))
    src = Path(blender_ctl.SCRIPT).read_text()
    ns = {"bpy": fake_bpy}
    exec(compile(src.replace("\nmain()", "\n"), blender_ctl.SCRIPT, "exec"), ns)
    with pytest.raises(RuntimeError, match="GPU"):
        ns["use_card"](scene, "gpu")
    assert ns["use_card"](scene, "cpu") == "CPU"
    assert scene.cycles.device == "CPU"
    assert ns["use_card"](scene, "auto") == "CPU"
    assert scene.cycles.device == "CPU"


@pytest.mark.asyncio
async def test_resume_partial_failure_does_not_requeue_running_job():
    import asyncio
    from tinyagentos.gpu_broker import service

    queued = []
    calls = 0

    class _FakeStore:
        async def unfinished(self, kind):
            return [
                {"id": "j1", "engine": "blender", "cancel_requested": 0},
                {"id": "j2", "engine": "blender", "cancel_requested": 0},
            ]

        async def update_job(self, jid, **kw):
            nonlocal calls
            calls += 1
            if jid == "j2" and calls == 2:
                raise RuntimeError("transient db error on second job")

    class _FakeBroker:
        def __init__(self):
            self.store = _FakeStore()
            self.live = set()
            self._queue = asyncio.Queue()

        async def _event(self, jid, kind, data):
            queued.append(jid)

    broker = _FakeBroker()
    app = SimpleNamespace(state=SimpleNamespace(gpu_broker=broker, gpu_renders_resumed=False, gpu_broker_lock=asyncio.Lock()))

    # First lookup: j1 queues, j2 fails partway through resume.
    await service.get_broker(app)
    assert queued == ["j1"]
    assert app.state.gpu_renders_resumed is False

    # Simulate j1 moving onto the card (discarded from broker.live by _on_the_card).
    broker.live.discard("j1")

    # Next lookup retries resume: must queue ONLY j2, never j1 again.
    await service.get_broker(app)
    assert queued == ["j1", "j2"]
    assert app.state.gpu_renders_resumed is True


def test_taosctl_download_rejects_truncated_response_and_preserves_dest(tmp_path, monkeypatch):
    dest = tmp_path / "frame_0001.png"
    dest.write_bytes(b"ORIGINAL_GOOD_FRAME")

    class _TruncatedResp:
        headers = {"Content-Length": "10"}

        def __init__(self):
            self._buf = io.BytesIO(b"abc")

        def read(self, n=-1):
            return self._buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    client = TaosClient("http://127.0.0.1:6969", token="t")
    monkeypatch.setattr(client, "_open", lambda req: _TruncatedResp())

    with pytest.raises(TransportError):
        client.download("/api/gpu-queue/jobs/j1/artifacts/frame_0001.png", dest)

    assert dest.read_bytes() == b"ORIGINAL_GOOD_FRAME"
    assert not Path(f"{dest}.part").exists()


@pytest.mark.asyncio
async def test_render_caller_rejects_bound_agent_local_token():
    req = SimpleNamespace(
        state=SimpleNamespace(via="agent_token", user_id="owner-1", is_admin=False),
        headers={"Authorization": "Bearer local-agent-tok"},
        app=SimpleNamespace(state=SimpleNamespace()),
    )
    with pytest.raises(HTTPException) as exc:
        await render_caller(req)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_fetch_frame_aborts_mid_stream_when_check_raises(tmp_path):
    class _SlowEngine:
        async def frame(self, job_id, number, limit):
            yield b"chunk1"
            yield b"chunk2"

    calls = 0

    async def _check():
        nonlocal calls
        calls += 1
        if calls >= 2:
            raise render._CancelAsked

    dest = tmp_path / "frame_0001.png"
    with pytest.raises(render._CancelAsked):
        await render.fetch_frame(_SlowEngine(), "j1", 1, dest, 1024, check=_check)

    assert not dest.exists()
    assert not dest.with_name("frame_0001.png.part").exists()


def test_done_frames_uses_directory_scan_not_full_range(tmp_path):
    broker = SimpleNamespace(results_dir=tmp_path)
    job = {"id": "bigjob", "settings": {"first": 0, "last": 99_999, "format": "png"}}
    fdir = render.frames_dir(broker, "bigjob")
    fdir.mkdir(parents=True)
    (fdir / "frame_0005.png").write_bytes(b"ok")
    (fdir / "frame_99999.png").write_bytes(b"ok")
    (fdir / "frame_100000.png").write_bytes(b"out_of_range")

    assert render.done_frames(broker, job) == [5, 99_999]


@pytest.mark.asyncio
async def test_reload_held_by_stops_restarted_blender_and_survives_httpx_error():
    import httpx
    from tinyagentos.asset_gen.comfyui_client import FreeResult

    reloaded = []
    stopped = []

    class _BrokenAdapter:
        name = "broken"

        async def status(self):
            raise httpx.ConnectError("connection refused")

        async def load(self, holder=None):
            pass

    class _HeldAdapter:
        name = "llm"

        async def status(self):
            return {"state": "unloaded", "holder": "j1"}

        async def load(self, holder=None):
            reloaded.append(holder)

        async def wait_ready(self, timeout_s):
            return True

    class _RestartedBlender:
        name = "blender"
        job_id = None  # lost across controller restart

        async def job_state(self, jid):
            return {"state": "running", "frames": [1]}

        async def stop(self):
            stopped.append(self.job_id)
            self.job_id = None

        async def free(self, timeout_s=30.0):
            return FreeResult(confirmed=True, vram_free_before=None, vram_free_after=None)

    blender = _RestartedBlender()
    held_adapter = _HeldAdapter()

    class _FakeBroker:
        adapters = {"blender": blender, "broken": _BrokenAdapter(), "llm": held_adapter}
        store = SimpleNamespace(update_job=AsyncMock())

        async def _give_back(self, job_id, engine, unloaded, renewers, sw):
            for b in unloaded:
                await b.load(holder=job_id)
            return None

    await render._reload_held_by(_FakeBroker(), "j1", blender)
    assert stopped == ["j1"]
    assert reloaded == ["j1"]


@pytest.mark.asyncio
async def test_finish_and_cancel_are_atomic_conditional_writes(tmp_path):
    from tinyagentos.gpu_broker.queue_store import QueueStore

    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    try:
        await qs.create_job(
            job_id="j-race", kind="render", settings={"first": 1, "last": 1, "format": "png"},
            prompt="", size="", chat_ref=None, agent=None, user_id="u1", engine="blender", band=1,
        )
        # Cancel requested right before finish commits: finish must lose and not overwrite with done.
        assert await qs.request_render_cancel("j-race") is True
        assert await qs.finish_render_job("j-race", "/tmp/frames", 1234.0) is False
        job = await qs.get_job("j-race")
        assert job["status"] != "done"

        # Opposite order: finish commits done first, then late cancel must return False.
        await qs.create_job(
            job_id="j-done", kind="render", settings={"first": 1, "last": 1, "format": "png"},
            prompt="", size="", chat_ref=None, agent=None, user_id="u1", engine="blender", band=1,
        )
        assert await qs.finish_render_job("j-done", "/tmp/frames", 1234.0) is True
        assert await qs.request_render_cancel("j-done") is False
        done_job = await qs.get_job("j-done")
        assert done_job["status"] == "done"
        assert done_job["cancel_requested"] == 0
    finally:
        await qs.close()


@pytest.mark.asyncio
async def test_keep_scene_fsyncs_created_parent_directories(tmp_path, monkeypatch):
    from tinyagentos.routes import gpu_render

    synced = []
    real_fsync_ancestors = gpu_render._fsync_created_ancestors

    def _spy(path):
        synced.append(Path(path))
        return real_fsync_ancestors(path)

    monkeypatch.setattr(gpu_render, "_fsync_created_ancestors", _spy)

    class _Req:
        async def stream(self):
            yield b"BLENDER-v300fake"

    broker = SimpleNamespace(results_dir=tmp_path)
    await gpu_render._keep_scene(broker, "job-dur", _Req(), 1024 * 1024)
    assert synced == [render.scene_path(broker, "job-dur")]
    assert render.scene_path(broker, "job-dur").read_bytes() == b"BLENDER-v300fake"


def test_blender_ctl_start_passes_auto_cpu_and_gpu_modes(tmp_path, monkeypatch):
    fake_bin = tmp_path / "fake"
    fake_bin.write_text("#!/bin/sh\nexit 0\n")
    fake_bin.chmod(0o755)
    jobs_dir = tmp_path / "jobs"
    eng = blender_ctl.Engine(str(fake_bin), str(fake_bin), str(jobs_dir), 1024 * 1024)

    seen_modes = []

    class _FakeProc:
        pid = 99999
        returncode = 0

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    def _fake_popen(argv, **kw):
        seen_modes.append(argv[argv.index("--device") + 1])
        return _FakeProc()

    monkeypatch.setattr(blender_ctl.subprocess, "Popen", _fake_popen)
    base = {"holder": "h", "first": 1, "last": 1, "width": 64, "height": 64,
            "samples": 1, "format": "png", "stop_after_s": 10}

    for jid, extra in [("a1", {}), ("a2", {"device": "cpu"}), ("a3", {"device": "nvidia:GPU-1"})]:
        jdir = jobs_dir / jid
        jdir.mkdir(parents=True)
        (jdir / "scene.blend").write_bytes(b"BLENDER")
        code, _ = eng.start(jid, {**base, **extra})
        assert code == 200
        eng._reap()

    assert seen_modes == ["auto", "cpu", "gpu"]
