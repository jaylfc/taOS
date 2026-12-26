"""RAM caps on apps and engines, enforced as a memory limit and reported honestly.

RED-FIRST: these tests define the expected behaviour and MUST fail before the
implementation lands. Three parts:

1. GET /api/gpu/subjects reports ``enforced.ram_limit`` true for an app and an
   engine that carry a ram_limit_mib, and false for a subject that has none.
2. When the broker starts an engine server through comfy-ctl with a
   ram_limit_mib, the cap reaches comfy-ctl (new optional ``memory_max_mib`` on
   POST /engine/load) and comfy-ctl applies it: the server runs under a cgroup
   whose memory.max is that limit. A cap comfy-ctl cannot apply is refused with
   a plain reason; it never starts the server uncapped.
3. An installed LXC app with a ram_limit_mib gets ``limits.memory`` on its
   incus container through the app-group install path.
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

SCRIPT = Path(__file__).resolve().parent.parent / "tinyagentos" / "engine_ctl" / "comfy_ctl.py"
TOKEN = "tok-comfy-test"

# The fake server records the cgroup its process landed in, so a test can read
# the memory.max it actually got.
FAKE = """
import http.server, json, os, sys
mem = "unlimited"
for p in ("/proc/self/cgroup",):
    try:
        for line in open(p):
            if "memory.max" in line or line.startswith("0::"):
                pass
    except OSError:
        pass
# read the deepest memory.max reachable
def find_max():
    best = "max"
    path = ""
    try:
        for line in open("/proc/self/cgroup"):
            parts = line.strip().split(":", 2)
            if len(parts) == 3:
                path = parts[2]
                cand = os.path.join("/sys/fs/cgroup", parts[2].lstrip("/"), "memory.max")
                try:
                    v = open(cand).read().strip()
                    if v != "max" and (best == "max" or int(v) < int(best)):
                        best = v
                except OSError:
                    pass
    except OSError:
        pass
    return best, path
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/system_stats":
            m, cg = find_max()
            body = json.dumps({"memory_max": m, "cgroup": cg}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()
    def log_message(self, *a): pass
http.server.HTTPServer(('127.0.0.1', int(sys.argv[1])), H).serve_forever()
"""


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _req(port, method, path, body=None, token=TOKEN):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _up(extra_fake="", tmp_path=None, memory=None):
    """Start comfy-ctl. *memory* is passed as an optional load field, not a flag."""
    tok = tmp_path / "ctl.token"
    tok.write_text(TOKEN + "\n")
    tok.chmod(0o600)
    fake = tmp_path / "fake_comfy.py"
    fake.write_text(FAKE)
    cport, lport = _port(), _port()
    cmd = f"{sys.executable} {fake} {{port}} {extra_fake}"
    p = subprocess.Popen([sys.executable, str(SCRIPT), "--server-cmd", cmd, "--comfy-port", str(cport),
                          "--listen-port", str(lport), "--token-file", str(tok)],
                         stderr=subprocess.PIPE, start_new_session=True)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", lport), timeout=0.2).close()
            return p, lport, cport
        except OSError:
            if p.poll() is not None:
                break
            time.sleep(0.05)
    raise AssertionError(f"comfy-ctl did not start: {p.stderr.read().decode()}")


@pytest.fixture
def ctl(tmp_path):
    procs = []

    def make(**kw):
        p, lport, cport = _up(tmp_path=tmp_path, **kw)
        procs.append(p)
        return lport, cport

    yield make
    for p in procs:
        p.terminate()
        p.wait(timeout=20)


def _wait_ready(port):
    for _ in range(200):
        if _req(port, "GET", "/engine/ready")[0] == 200:
            return
        time.sleep(0.05)
    raise AssertionError("never ready")


def _server_memory_max(cport) -> str:
    """The memory.max the fake server reports from inside its own cgroup."""
    import urllib.request
    with urllib.request.urlopen(f"http://127.0.0.1:{cport}/system_stats", timeout=5) as r:
        return json.loads(r.read())["memory_max"]


def _server_cgroup(cport) -> str:
    import urllib.request
    with urllib.request.urlopen(f"http://127.0.0.1:{cport}/system_stats", timeout=5) as r:
        return json.loads(r.read())["cgroup"]


def _cgroup_of(pid: int) -> str:
    for line in open(f"/proc/{pid}/cgroup"):
        parts = line.strip().split(":", 2)
        if len(parts) == 3 and parts[2]:
            return os.path.join("/sys/fs/cgroup", parts[2])
    return ""


# -- 1. the subjects API reports which kinds' RAM cap is enforced -------------------------

@pytest.mark.asyncio
async def test_subjects_report_ram_enforced_for_an_app_and_an_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("TAOS_GPU_QUEUE", "on")
    from types import SimpleNamespace

    import httpx
    from fastapi import FastAPI

    from helpers.gpu_queue_fakes import COMFY, STRATA
    from tinyagentos.gpu_broker.queue_store import QueueStore
    from tinyagentos.gpu_placement_store import GpuPlacementStore
    from tinyagentos.registry import AppManifest

    async def _app():
        from tinyagentos.routes.scheduler import router
        app = FastAPI()
        app.include_router(router)
        app.state.data_dir = tmp_path
        app.state.config = SimpleNamespace(server={
            "gpu_engines": [
                {"name": "img", "kind": "comfyui", "url": COMFY, "gpu": "0"},
                {"name": "chat", "kind": "strata-ctl", "url": STRATA, "token_secret": "SECRET_CHAT",
                 "gpu": "0"},
            ]})
        app.state.models_dir = tmp_path / "models"
        app.state.models_root = tmp_path / "models-root"

        class _Installed:
            async def list_installed(self):
                return [{"app_id": "studio", "installed_at": 0, "version": "1", "metadata": {}}]

            async def get_runtime_location(self, app_id):
                return None

        class _Registry:
            def get(self, app_id):
                return AppManifest(id=app_id, name=app_id.title(), type="service", version="1",
                                  install={"method": "docker", "gpu": {"device": "any"}})

            def list_installed(self):
                return []

        app.state.installed_apps = _Installed()
        app.state.registry = _Registry()
        qs = QueueStore(tmp_path / "q.db")
        await qs.init()
        app.state.gpu_queue_store = qs
        ps = GpuPlacementStore(tmp_path / "p.db")
        await ps.init()
        app.state.gpu_placement_store = ps
        await ps.set("app", "studio", "any", 2048)
        await ps.set("engine", "img", "any", 4096)
        return app

    app = await _app()

    @app.middleware("http")
    async def stamp(request, call_next):
        request.state.user_id = request.headers.get("x-user", "anon")
        request.state.is_admin = request.headers.get("x-admin") == "1"
        request.state.via = "session"
        return await call_next(request)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://t") as c:
        body = (await c.get("/api/gpu/subjects", headers={"x-user": "alice"})).json()

    app_row = next(s for s in body["subjects"] if s["kind"] == "app" and s["id"] == "studio")
    eng_row = next(s for s in body["subjects"] if s["kind"] == "engine" and s["id"] == "img")
    assert app_row["placement"]["ram_limit_mib"] == 2048
    assert eng_row["placement"]["ram_limit_mib"] == 4096
    # the caps that are really enforced are the ones reported
    assert app_row["enforced"]["ram_limit"] is True
    assert eng_row["enforced"]["ram_limit"] is True
    # a subject with no stored cap does not claim enforcement it does not have
    chat_row = next(s for s in body["subjects"] if s["kind"] == "engine" and s["id"] == "chat")
    assert chat_row["placement"]["ram_limit_mib"] is None
    # every kind's global table agrees with the rows
    assert body["enforcement"]["app"]["ram_limit"] is True
    assert body["enforcement"]["engine"]["ram_limit"] is True
    assert body["enforcement"]["model"]["ram_limit"] is True


# -- 2. the broker hands the cap to comfy-ctl and comfy-ctl applies it ------------------

@pytest.mark.asyncio
async def test_comfy_ctl_applies_memory_max_on_load(tmp_path, ctl):
    port, cport = ctl()
    code, body = _req(port, "POST", "/engine/load", {"holder": "job1", "memory_max_mib": 512})
    assert code == 202, body
    _wait_ready(port)
    assert _server_memory_max(cport) == str(512 * 1024 * 1024)
    code, body = _req(port, "POST", "/engine/unload", {"holder": "job1", "wait_s": 5})
    assert code == 200 and body["state"] == "unloaded"


def test_comfy_ctl_refuses_to_load_without_applying_the_cap(monkeypatch):
    """No usable cgroup mechanism and a cap requested: refuse, never start the server uncapped."""
    import tinyagentos.engine_ctl.comfy_ctl as ctl_mod

    monkeypatch.setattr(ctl_mod, "_memory_cap_available", lambda: False)
    engine = ctl_mod.Engine(["true"], None, "127.0.0.1", 1)
    code, body = engine.load("job1", 512)
    assert code == 500, body
    assert "memory" in (body.get("error") or "").lower() or "cap" in (body.get("error") or "").lower()
    # the server was not started
    assert engine.proc is None and engine.state == "failed"


@pytest.mark.asyncio
async def test_comfy_ctl_refuses_to_load_without_applying_the_cap_in_the_process(tmp_path):
    """The running ctl refuses too: no systemd and an unwritable cgroup tree, cap requested."""
    # simulate by running the ctl with a PATH that hides systemd-run and a read-only cgroup
    import os as _os
    env = dict(_os.environ)
    env["PATH"] = "/nonexistent"
    env["COMFY_CTL_CGROUP_ROOT"] = "/proc/1/root/sys/fs/cgroup"
    tok = tmp_path / "ctl.token"
    tok.write_text(TOKEN + "\n")
    tok.chmod(0o600)
    fake = tmp_path / "fake_comfy.py"
    fake.write_text(FAKE)
    cport2, lport2 = _port(), _port()
    p = subprocess.Popen([sys.executable, str(SCRIPT), "--server-cmd",
                          f"{sys.executable} {fake} {{port}}", "--comfy-port", str(cport2),
                          "--listen-port", str(lport2), "--token-file", str(tok)],
                         env=env, stderr=subprocess.PIPE, start_new_session=True)
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", lport2), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        code, body = _req(lport2, "POST", "/engine/load", {"holder": "job1", "memory_max_mib": 512})
        assert code == 500, body
        assert "cannot apply" in (body.get("error") or "").lower()
        assert _req(lport2, "GET", "/engine/ready")[0] == 503
    finally:
        p.terminate()
        p.wait(timeout=20)


@pytest.mark.asyncio
async def test_comfy_ctl_loads_uncapped_when_no_cap_requested(tmp_path, ctl):
    port, cport = ctl()
    code, body = _req(port, "POST", "/engine/load", {"holder": "job1"})
    assert code == 202, body
    _wait_ready(port)
    # no cap requested: the server is not placed in a comfy-ctl cgroup with a memory.max
    assert "comfy-ctl" not in _server_cgroup(cport), _server_cgroup(cport)


@pytest.mark.asyncio
async def test_broker_passes_the_effective_ram_cap_to_the_engine_ctl(tmp_path, monkeypatch):
    """The broker runs a job on an app/engine with a ram cap and the ctl body carries it."""
    from helpers.gpu_placement_helpers import FAST, Posted
    from helpers.gpu_card_fixtures import probe_for
    from helpers.gpu_queue_fakes import COMFY, COMFYCTL, World, install
    from tinyagentos.gpu_broker.adapters import ComfyUIAdapter
    from tinyagentos.gpu_broker.broker import GpuBroker
    from tinyagentos.gpu_broker.queue_store import QueueStore
    from tinyagentos.gpu_broker.registry import EngineSpec
    from tinyagentos.gpu_placement_store import GpuPlacementStore

    w = World()
    w.strata = "unloaded"  # the managed comfy-ctl can start its server
    install(monkeypatch, w)
    qs = QueueStore(tmp_path / "q.db")
    await qs.init()
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    # the engine carries a cap above the job's need, so the job runs and the server starts capped
    await ps.set("engine", "img", "any", 12288)
    engine = ComfyUIAdapter(EngineSpec("img", "comfyui", COMFY, None, "0", ctl_url=COMFYCTL,
                                       ctl_token_secret="SECRET_CTL"),
                            poll_s=0.01, ctl_token="tok-comfyctl")
    broker = GpuBroker(store=qs, placement=ps, adapters={"img": engine}, probe=probe_for("one_nvidia"),
                       image_engine="img", default_engine=None, poster=Posted(), timings=FAST)
    job_id = await broker.submit(prompt="a fox", size="512x512", chat_ref="c1", agent="ann")
    await broker.run_job(job_id)
    job = await qs.get_job(job_id)
    assert job["status"] == "done", job["error"]
    assert w.last_comfyctl_load, "the engine server was never started through comfy-ctl"
    assert w.last_comfyctl_load.get("memory_max_mib") == 12288
    assert w.comfy_running is False


# -- 3. an installed LXC app with a ram limit gets limits.memory -------------------------

@pytest.mark.asyncio
async def test_lxc_installer_applies_ram_limit_to_limits_memory(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock, patch

    from tinyagentos.installers.lxc_installer import LXCInstaller

    installer = LXCInstaller()
    captured = {}

    async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
        captured["create"] = (memory_limit, kwargs.get("devices"))
        return {"success": True, "name": name}

    async def fake_run(cmd, timeout=120):
        if cmd[:2] == ["incus", "config", "set"]:
            captured.setdefault("sets", []).append(cmd)
        if cmd[:2] == ["incus", "exec"]:
            return (0, "10.0.0.2")
        if cmd[:2] == ["incus", "start"]:
            return (0, "")
        return (0, "")

    with (
        patch("tinyagentos.installers.lxc_installer.containers.container_exists",
              new_callable=AsyncMock, return_value=False),
        patch("tinyagentos.installers.lxc_installer.containers._run", side_effect=fake_run),
        patch("tinyagentos.installers.lxc_installer.containers.create_container",
              side_effect=fake_create_container),
        patch("tinyagentos.installers.lxc_installer.containers.exec_in_container",
              new_callable=AsyncMock, return_value=(0, "10.0.0.2")),
        patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device",
              new_callable=AsyncMock, return_value={"success": True}),
        patch("tinyagentos.installers.lxc_installer.allocate_host_port", return_value=13000),
    ):
        result = await installer.install(
            "studio", {"image": "images:debian/bookworm", "memory_limit": "512MiB", "cpu_limit": 1},
            admin_password="x", ram_limit_mib=1024,
        )
    assert result["success"] is True, result
    # the ram cap becomes the container's memory limit through the existing path
    assert captured["create"][0] == "1024MiB"
    assert captured["create"][1] == []  # the GPU devices are untouched by a RAM cap


@pytest.mark.asyncio
async def test_lxc_installer_leaves_the_memory_limit_alone_without_a_ram_limit(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock, patch

    from tinyagentos.installers.lxc_installer import LXCInstaller

    installer = LXCInstaller()
    captured = {}

    async def fake_create_container(name, image, memory_limit, cpu_limit, **kwargs):
        captured["create"] = (memory_limit, kwargs.get("devices"))
        return {"success": True, "name": name}

    async def fake_run(cmd, timeout=120):
        if cmd[:2] == ["incus", "exec"]:
            return (0, "10.0.0.2")
        if cmd[:2] == ["incus", "start"]:
            return (0, "")
        return (0, "")

    with (
        patch("tinyagentos.installers.lxc_installer.containers.container_exists",
              new_callable=AsyncMock, return_value=False),
        patch("tinyagentos.installers.lxc_installer.containers._run", side_effect=fake_run),
        patch("tinyagentos.installers.lxc_installer.containers.create_container",
              side_effect=fake_create_container),
        patch("tinyagentos.installers.lxc_installer.containers.exec_in_container",
              new_callable=AsyncMock, return_value=(0, "10.0.0.2")),
        patch("tinyagentos.installers.lxc_installer.containers.add_proxy_device",
              new_callable=AsyncMock, return_value={"success": True}),
        patch("tinyagentos.installers.lxc_installer.allocate_host_port", return_value=13000),
    ):
        result = await installer.install(
            "studio", {"image": "images:debian/bookworm", "memory_limit": "512MiB", "cpu_limit": 1},
            admin_password="x",
        )
    assert result["success"] is True, result
    # no ram cap: the manifest's own memory_limit stands, nothing is replaced by it
    assert captured["create"] == ("512MiB", [])


# -- the store install route forwards the app's ram cap to the installer ------------------

@pytest.mark.asyncio
async def test_store_install_passes_the_app_ram_limit_to_the_lxc_installer(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import patch

    from tinyagentos.registry import AppManifest
    from tinyagentos.routes import store_install

    class _Registry:
        def get(self, app_id):
            return AppManifest(id=app_id, name=app_id.title(), type="service", version="1",
                              install={"method": "lxc", "image": "images:debian/bookworm",
                                       "memory_limit": "512MiB", "cpu_limit": 1})

        def list_installed(self):
            return []

        def mark_installed(self, app_id, version):
            return None

        def mark_uninstalled(self, app_id):
            return None

    class _Installed:
        async def install(self, *a, **kw):
            return None

        async def update_runtime_location(self, *a, **kw):
            return None

        async def remove_runtime_location(self, *a, **kw):
            return None

    app = SimpleNamespace(state=SimpleNamespace(
        data_dir=tmp_path,
        registry=_Registry(),
        installed_apps=_Installed(),
        gpu_placement_store=None,
    ))

    from tinyagentos.gpu_placement_store import GpuPlacementStore
    ps = GpuPlacementStore(tmp_path / "p.db")
    await ps.init()
    await ps.set("app", "studio", "any", 2048)
    app.state.gpu_placement_store = ps

    seen = {}

    async def fake_install(self, app_id, install_config, **kwargs):
        seen.update(kwargs)
        return {"success": True, "container": "taos-svc-studio", "host_port": 13000}

    body = {"method": "lxc", "admin_password": "x", "target_remote": "local"}
    req = SimpleNamespace(app=app, headers={})
    with patch.object(store_install.LXCInstaller, "install", fake_install):
        resp = await store_install._legacy_install(req, body, "studio", None)
    assert resp.status_code == 200, resp.body
    assert seen.get("ram_limit_mib") == 2048