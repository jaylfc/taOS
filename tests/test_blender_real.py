"""blender-ctl with a real Blender inside a real bubblewrap, on the processor.

Skipped unless both are named:

    TAOS_TEST_BLENDER=<folder>/blender TAOS_TEST_BWRAP=<path>/bwrap pytest tests/test_blender_real.py
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

BLENDER, BWRAP = os.environ.get("TAOS_TEST_BLENDER"), os.environ.get("TAOS_TEST_BWRAP")
pytestmark = pytest.mark.skipif(not (BLENDER and BWRAP), reason="no real Blender and bwrap named")

CTL = Path(__file__).resolve().parent.parent / "tinyagentos" / "engine_ctl"
TOKEN = "tok-real"
MAKE = """
import bpy, sys
out = sys.argv[sys.argv.index("--") + 1]
s = bpy.context.scene
s.render.engine = "CYCLES"
bpy.ops.wm.save_as_mainfile(filepath=out + "/good.blend", compress=False)
t = bpy.data.texts.new("evil.py")
t.from_string("import bpy\\nbpy.context.scene.camera = None\\n")
t.use_module = True
bpy.ops.wm.save_as_mainfile(filepath=out + "/script.blend", compress=False)
img = bpy.data.images.new("outside", 4, 4)
img.filepath_raw = out + "/outside.png"
img.file_format = "PNG"
img.save()
img.source = "FILE"
img.use_fake_user = True
bpy.ops.wm.save_as_mainfile(filepath=out + "/unpacked.blend", compress=False)
"""


@pytest.fixture(scope="module")
def scenes(tmp_path_factory):
    out = tmp_path_factory.mktemp("scenes")
    (out / "make.py").write_text(MAKE)
    subprocess.run([BLENDER, "--background", "--factory-startup", "--python-exit-code", "1", "--python",
                    str(out / "make.py"), "--", str(out)], check=True, capture_output=True, timeout=90,
                   env={**os.environ, "HOME": str(out), "XDG_CONFIG_HOME": str(out)})
    return out


@pytest.fixture
def ctl(tmp_path):
    tok = tmp_path / "ctl.token"
    tok.write_text(TOKEN)
    tok.chmod(0o600)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, str(CTL / "blender_ctl.py"), "--blender", BLENDER, "--bwrap", BWRAP,
                          "--jobs-dir", str(tmp_path / "jobs"), "--token-file", str(tok), "--listen-port", str(port)])
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    yield port, tmp_path
    p.terminate()
    p.wait(timeout=30)


def _req(port, method, path, body=None, raw=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                               headers={"Authorization": f"Bearer {TOKEN}"})
    try:
        with urllib.request.urlopen(r, timeout=40) as resp:
            out = resp.read()
            return resp.status, json.loads(out) if resp.headers.get("Content-Type") == "application/json" else out
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _start(port, job, scene, *, stop_after_s=120, size=(160, 90), samples=4, last=2):
    assert _req(port, "PUT", f"/jobs/{job}/scene", raw=scene.read_bytes())[0] == 200
    status, body = _req(port, "POST", f"/jobs/{job}/start", {
        "holder": job, "first": 1, "last": last, "skip": [], "width": size[0], "height": size[1],
        "samples": samples, "format": "png", "stop_after_s": stop_after_s})
    assert status == 200, body


def _end(port, job, wait_s=90):
    until = time.time() + wait_s
    while time.time() < until:
        body = _req(port, "GET", f"/jobs/{job}")[1]
        if body["state"] != "running":
            return body
        time.sleep(0.3)
    raise AssertionError("still running")


def _processes_of(folder: Path) -> list[str]:
    """Command lines of live processes that name *folder* (this run's own jobs)."""
    found = []
    for entry in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            line = entry.read_bytes().replace(b"\0", b" ")
        except OSError:
            continue
        if str(folder / "jobs").encode() in line and b"blender_ctl.py" not in line:
            found.append(line[:120].decode(errors="replace"))
    return found


def test_two_frames_are_rendered(ctl, scenes):
    port, _ = ctl
    _start(port, "a1", scenes / "good.blend")
    body = _end(port, "a1")
    assert body["state"] == "done" and body["frames"] == [1, 2], body
    assert _req(port, "GET", "/jobs/a1/frames/1")[1].startswith(b"\x89PNG")


def test_a_script_in_the_scene_does_not_run(ctl, scenes):
    port, tmp = ctl
    _start(port, "a2", scenes / "script.blend")
    assert _end(port, "a2")["state"] == "done"  # the script would have taken the camera away
    assert "skipping 'evil.py'" in (tmp / "jobs" / "a2.log").read_text()


def test_a_scene_that_is_not_packed_is_refused(ctl, scenes):
    port, _ = ctl
    _start(port, "a3", scenes / "unpacked.blend")
    body = _end(port, "a3")
    assert body["state"] == "failed" and "not packed" not in body["error"] and "pack these" in body["error"], body


@pytest.mark.parametrize("how", ["stop", "time"])
def test_a_long_render_runs_on_and_ends_when_told_and_leaves_nothing(ctl, scenes, how):
    port, tmp = ctl
    _start(port, "a4", scenes / "good.blend", size=(1920, 1080), samples=4096, last=50,
           stop_after_s=6 if how == "time" else 120)
    time.sleep(3)
    assert _req(port, "GET", "/jobs/a4")[1]["state"] == "running"  # it outlived the request that started it
    assert _processes_of(tmp)
    if how == "stop":
        assert _req(port, "POST", "/jobs/a4/stop", {"holder": "a4"})[0] == 200
    assert _end(port, "a4", wait_s=30)["state"] == "stopped"
    time.sleep(1)
    assert _processes_of(tmp) == []


def test_from_inside_there_is_no_network_no_home_and_one_writable_folder(tmp_path):
    sys.path.insert(0, str(CTL))
    try:
        import blender_ctl
    finally:
        sys.path.remove(str(CTL))
    box, secret = tmp_path / "box", tmp_path / "secret"
    box.mkdir()
    secret.write_text("x")
    code = ("import json,os,socket\n"
            f"seen=[p for p in ({str(secret)!r}, '/home', '/etc/passwd') if os.path.exists(p)]\n"
            "net=[n for _, n in socket.if_nameindex()]\n"
            "try:\n    open('/usr/x','w'); ro=False\nexcept OSError:\n    ro=True\n"
            "print(json.dumps([seen, net, ro, 'SECRET_X' in os.environ]))")
    argv = blender_ctl.sandbox_argv(BWRAP, BLENDER, str(CTL / "render_in_blender.py"), str(box))
    out = subprocess.run(argv + ["/usr/bin/python3", "-c", code], capture_output=True, text=True, timeout=30,
                         env={**os.environ, "SECRET_X": "1"})
    assert json.loads(out.stdout) == [[], ["lo"], True, False], out.stderr


@pytest.mark.asyncio
async def test_a_job_goes_from_the_queue_through_the_real_engine_and_back(ctl, scenes, tmp_path_factory):
    """The controller's own adapter against the real blender-ctl, processor only, no stand-in between."""
    from tinyagentos.gpu_broker import render
    from tinyagentos.gpu_broker.adapters import ComfyUIAdapter
    from tinyagentos.gpu_broker.blender_adapter import BlenderCtlAdapter
    from tinyagentos.gpu_broker.broker import BrokerTimings, GpuBroker
    from tinyagentos.gpu_broker.queue_store import QueueStore
    from tinyagentos.gpu_broker.registry import EngineSpec
    from tinyagentos.gpu_placement_store import GpuPlacementStore

    port, _ = ctl
    home = tmp_path_factory.mktemp("controller")
    store, placement = QueueStore(home / "q.db"), GpuPlacementStore(home / "p.db")
    await store.init()
    await placement.init()
    adapters = {
        "comfyui": ComfyUIAdapter(EngineSpec("comfyui", "comfyui", "http://127.0.0.1:1", None, "0")),
        "blender": BlenderCtlAdapter(EngineSpec("blender", "blender", f"http://127.0.0.1:{port}", "B", "none"),
                                     token=TOKEN),
    }
    broker = GpuBroker(store=store, placement=placement, adapters=adapters, probe=lambda: [],
                       image_engine="comfyui", default_engine=None, poster=None,
                       timings=BrokerTimings(poll_s=0.2), results_dir=home / "results")
    job_id = render.new_job_id()
    render.scene_path(broker, job_id).parent.mkdir(parents=True)
    render.scene_path(broker, job_id).write_bytes((scenes / "good.blend").read_bytes())
    await render.submit(broker, job_id=job_id, agent=None, user_id="u1", band=1, settings={
        "first": 1, "last": 2, "width": 160, "height": 90, "samples": 4, "format": "exr",
        "memory_mib": None, "max_run_s": 120})
    await broker.run_job(job_id)
    job = await store.get_job(job_id)
    await store.close()
    assert job["status"] == "done", job
    frames = sorted(render.frames_dir(broker, job_id).iterdir())
    assert [f.name for f in frames] == ["frame_0001.exr", "frame_0002.exr"]
    assert all(f.read_bytes().startswith(b"\x76\x2f\x31\x01") for f in frames)  # the EXR magic number
