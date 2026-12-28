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


def test_sandbox_argv_cpu_hides_gpus_and_gpu_restricts_visible_devices():
    argv_cpu = blender_ctl.sandbox_argv("/usr/bin/bwrap", "/opt/blender/blender", "/opt/render.py", "/tmp/j1", device="cpu")
    joined_cpu = " ".join(argv_cpu)
    assert "/dev/dri" not in joined_cpu
    assert "/dev/kfd" not in joined_cpu
    assert "/dev/nvidia" not in joined_cpu
    assert "CUDA_VISIBLE_DEVICES" in argv_cpu

    argv_gpu = blender_ctl.sandbox_argv("/usr/bin/bwrap", "/opt/blender/blender", "/opt/render.py", "/tmp/j1", device="1")
    idx = argv_gpu.index("CUDA_VISIBLE_DEVICES")
    assert argv_gpu[idx + 1] == "1"
    hidx = argv_gpu.index("HIP_VISIBLE_DEVICES")
    assert argv_gpu[hidx + 1] == "1"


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
