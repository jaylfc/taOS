"""Backend uninstall commands on the cluster deploy path (taOS #65).

Covers the three layers a deploy command passes through:

1. the controller route ``POST /api/cluster/workers/{name}/deploy`` and its
   ``DEPLOY_COMMANDS`` allowlist,
2. the worker gate ``tinyagentos.worker.deploy.run_deploy`` and its
   ``ALLOWED_COMMANDS`` allowlist,
3. the privileged helper ``scripts/taos-deploy-helper.sh`` that does the work.

The helper is run for real, but against a temporary install dir and unit dir
with ``systemctl`` and ``pip`` replaced by logging stubs, so nothing touches
the host.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

UNINSTALL_COMMANDS = [
    "uninstall-ollama",
    "uninstall-llama-cpp",
    "uninstall-vllm",
    "uninstall-rknpu",
]

INSTALL_COMMANDS = [
    "install-ollama",
    "install-exo",
    "install-llama-cpp",
    "install-llama-cpp --cuda",
    "install-vllm",
    "install-rknpu",
]

HELPER = Path(__file__).resolve().parent.parent / "scripts" / "taos-deploy-helper.sh"


# ---------------------------------------------------------------------------
# Controller route
# ---------------------------------------------------------------------------

async def _register_online_worker(app, name="gpu-box", url="http://gpu-box:9000"):
    from tinyagentos.cluster.worker_protocol import WorkerInfo
    await app.state.cluster_manager.register_worker(
        WorkerInfo(name=name, url=url, capabilities=["chat"],
                   load=0.0, status="online", platform="linux")
    )


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _recording_client(calls: list):
    """An httpx.AsyncClient stand-in that records every POST it receives."""
    class _Recording:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, **k):
            calls.append((url, json))
            return _Resp({"ok": True, "command": json["command"], "output": "", "exit_code": 0})

    return _Recording


async def _deploy(client, app, monkeypatch, command):
    import httpx as _httpx
    calls: list = []
    await _register_online_worker(app)
    monkeypatch.setattr(_httpx, "AsyncClient", _recording_client(calls))
    resp = await client.post("/api/cluster/workers/gpu-box/deploy", json={"command": command})
    return resp, calls


@pytest.mark.asyncio
async def test_uninstall_command_accepted_and_forwarded(client, app, monkeypatch):
    resp, calls = await _deploy(client, app, monkeypatch, "uninstall-ollama")
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    assert calls == [
        ("http://gpu-box:9000/api/worker/deploy", {"command": "uninstall-ollama"}),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("command", UNINSTALL_COMMANDS)
async def test_every_uninstall_command_is_forwarded(client, app, monkeypatch, command):
    resp, calls = await _deploy(client, app, monkeypatch, command)
    assert resp.status_code == 200, resp.text
    assert calls == [("http://gpu-box:9000/api/worker/deploy", {"command": command})]


@pytest.mark.asyncio
@pytest.mark.parametrize("command", INSTALL_COMMANDS + ["update-worker", "status"])
async def test_install_commands_still_forwarded(client, app, monkeypatch, command):
    resp, calls = await _deploy(client, app, monkeypatch, command)
    assert resp.status_code == 200, resp.text
    assert calls == [("http://gpu-box:9000/api/worker/deploy", {"command": command})]


@pytest.mark.asyncio
@pytest.mark.parametrize("command", [
    "uninstall-exo",
    "uninstall-everything",
    "uninstall-ollama; rm -rf /",
    "uninstall-llama-cpp --cuda",
    "UNINSTALL-OLLAMA",
])
async def test_unknown_command_rejected_and_not_forwarded(client, app, monkeypatch, command):
    resp, calls = await _deploy(client, app, monkeypatch, command)
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert body["error"] == f"Unknown command: {command}"
    for c in UNINSTALL_COMMANDS:
        assert c in body["allowed"]
    assert calls == []


def test_controller_and_worker_allowlists_agree():
    """Every command the controller forwards must pass the worker gate."""
    from tinyagentos.routes.cluster import DEPLOY_COMMANDS
    from tinyagentos.worker.deploy import ALLOWED_COMMANDS
    assert set(UNINSTALL_COMMANDS) <= DEPLOY_COMMANDS
    assert set(INSTALL_COMMANDS) <= DEPLOY_COMMANDS
    assert DEPLOY_COMMANDS <= ALLOWED_COMMANDS


# ---------------------------------------------------------------------------
# Worker gate
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("command", UNINSTALL_COMMANDS)
async def test_worker_run_deploy_runs_uninstall_via_helper(monkeypatch, command):
    from tinyagentos.worker import deploy

    proc = AsyncMock()
    proc.returncode = 0
    proc.communicate = AsyncMock(return_value=(b"done\n", None))
    spawn = AsyncMock(return_value=proc)
    monkeypatch.setattr(deploy.shutil, "which", lambda _: deploy.DEPLOY_HELPER)
    monkeypatch.setattr(deploy.asyncio, "create_subprocess_exec", spawn)

    result = await deploy.run_deploy(command)

    assert result["ok"] is True, result
    assert spawn.await_args.args == ("sudo", deploy.DEPLOY_HELPER, command)


@pytest.mark.asyncio
async def test_worker_run_deploy_still_rejects_unknown(monkeypatch):
    from tinyagentos.worker import deploy
    spawn = AsyncMock()
    monkeypatch.setattr(deploy.asyncio, "create_subprocess_exec", spawn)
    result = await deploy.run_deploy("uninstall-everything")
    assert result["ok"] is False
    assert "not allowed" in result["output"]
    spawn.assert_not_awaited()


# ---------------------------------------------------------------------------
# Privileged helper, run against a sandbox
# ---------------------------------------------------------------------------

_SYSTEMCTL_STUB = """#!/bin/sh
echo "systemctl $*" >> "$STUB_LOG"
exit 0
"""

_PIP_STUB = """#!/bin/sh
echo "pip $*" >> "$STUB_LOG"
marker="$(dirname "$0")/../vllm-installed"
case "$1" in
    show) [ -f "$marker" ] && exit 0 || exit 1 ;;
    uninstall) rm -f "$marker"; exit 0 ;;
esac
exit 0
"""


class _Sandbox:
    def __init__(self, root: Path):
        self.root = root
        self.install_dir = root / "install"
        self.unit_dir = root / "units"
        self.stubs = root / "stubs"
        self.log = root / "stub.log"
        for d in (self.install_dir, self.unit_dir, self.stubs):
            d.mkdir(parents=True)
        self.log.write_text("")
        systemctl = self.stubs / "systemctl"
        systemctl.write_text(_SYSTEMCTL_STUB)
        systemctl.chmod(0o755)

    def run(self, command: str) -> subprocess.CompletedProcess:
        env = {
            "PATH": f"{self.stubs}:/usr/bin:/bin",
            "HOME": str(self.root),
            "TAOS_INSTALL_DIR": str(self.install_dir),
            "TAOS_SYSTEMD_UNIT_DIR": str(self.unit_dir),
            "TAOS_OLLAMA_BIN": str(self.root / "usr-local" / "bin" / "ollama"),
            "TAOS_OLLAMA_LIB_DIR": str(self.root / "usr-local" / "lib" / "ollama"),
            "STUB_LOG": str(self.log),
        }
        return subprocess.run(
            ["bash", str(HELPER), *command.split()],
            # Generous: the helper finishes in milliseconds, but shared CI
            # hosts under heavy load can stall process start-up.
            env=env, capture_output=True, text=True, timeout=120,
        )

    def calls(self) -> list[str]:
        return [line for line in self.log.read_text().splitlines() if line]

    def make_vllm_venv(self, installed: bool) -> None:
        venv_bin = self.install_dir / ".venv" / "bin"
        venv_bin.mkdir(parents=True)
        pip = venv_bin / "pip"
        pip.write_text(_PIP_STUB)
        pip.chmod(0o755)
        if installed:
            (self.install_dir / ".venv" / "vllm-installed").write_text("")


@pytest.fixture
def sandbox(tmp_path) -> _Sandbox:
    return _Sandbox(tmp_path)


def _assert_ok(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 0, f"stdout={result.stdout!r} stderr={result.stderr!r}"


@pytest.mark.parametrize("command", UNINSTALL_COMMANDS)
def test_helper_uninstall_absent_backend_is_noop_success(sandbox, command):
    before = sorted(p.relative_to(sandbox.root) for p in sandbox.root.rglob("*"))
    result = sandbox.run(command)
    _assert_ok(result)
    assert "not installed" in result.stdout
    # Nothing destructive ran: no service was stopped, disabled or reloaded.
    assert sandbox.calls() == []
    after = sorted(p.relative_to(sandbox.root) for p in sandbox.root.rglob("*"))
    assert after == before


@pytest.mark.parametrize("command", UNINSTALL_COMMANDS)
def test_helper_uninstall_twice_is_idempotent(sandbox, command):
    _assert_ok(sandbox.run(command))
    _assert_ok(sandbox.run(command))


def test_helper_uninstall_ollama_taos_layout(sandbox):
    ollama_dir = sandbox.install_dir / "backends" / "ollama"
    (ollama_dir / "bin").mkdir(parents=True)
    (ollama_dir / "bin" / "ollama").write_text("binary")
    (ollama_dir / "lib" / "ollama").mkdir(parents=True)
    (ollama_dir / ".download").mkdir()
    (ollama_dir / "models" / "blobs").mkdir(parents=True)
    (ollama_dir / "models" / "blobs" / "weights").write_text("model data")
    unit = sandbox.unit_dir / "taos-ollama.service"
    unit.write_text("[Service]\nExecStart=ollama serve\n")

    _assert_ok(sandbox.run("uninstall-ollama"))

    assert not unit.exists()
    assert not (ollama_dir / "bin").exists()
    assert not (ollama_dir / "lib").exists()
    assert not (ollama_dir / ".download").exists()
    assert (ollama_dir / "models" / "blobs" / "weights").read_text() == "model data"
    calls = sandbox.calls()
    assert "systemctl disable --now taos-ollama.service" in calls
    assert "systemctl daemon-reload" in calls
    assert not any(" ollama.service" in c for c in calls)

    second = sandbox.run("uninstall-ollama")
    _assert_ok(second)
    assert "not installed" in second.stdout


def test_helper_uninstall_ollama_official_layout(sandbox):
    bin_path = sandbox.root / "usr-local" / "bin" / "ollama"
    lib_dir = sandbox.root / "usr-local" / "lib" / "ollama"
    bin_path.parent.mkdir(parents=True)
    bin_path.write_text("binary")
    (lib_dir / "cuda").mkdir(parents=True)
    (lib_dir / "cuda" / "libx.so").write_text("lib")
    unit = sandbox.unit_dir / "ollama.service"
    unit.write_text("[Service]\nExecStart=/usr/local/bin/ollama serve\n")
    home_models = sandbox.root / ".ollama" / "models"
    home_models.mkdir(parents=True)
    (home_models / "w").write_text("home model")
    svc_models = sandbox.root / "usr-share-ollama" / ".ollama" / "models"
    svc_models.mkdir(parents=True)
    (svc_models / "w").write_text("service model")
    taos_models = sandbox.install_dir / "backends" / "ollama" / "models"
    taos_models.mkdir(parents=True)
    (taos_models / "w").write_text("taos model")

    _assert_ok(sandbox.run("uninstall-ollama"))

    assert not unit.exists()
    assert not bin_path.exists()
    assert not lib_dir.exists()
    assert (home_models / "w").read_text() == "home model"
    assert (svc_models / "w").read_text() == "service model"
    assert (taos_models / "w").read_text() == "taos model"
    calls = sandbox.calls()
    assert "systemctl disable --now ollama.service" in calls
    assert "systemctl daemon-reload" in calls

    second = sandbox.run("uninstall-ollama")
    _assert_ok(second)
    assert "not installed" in second.stdout


def test_helper_uninstall_llama_cpp_present(sandbox):
    llama_dir = sandbox.install_dir / "llama-cpp-turboquant"
    (llama_dir / "build" / "bin").mkdir(parents=True)
    (llama_dir / "build" / "bin" / "llama-server").write_text("binary")
    sibling = sandbox.install_dir / "tinyagentos"
    sibling.mkdir()

    result = sandbox.run("uninstall-llama-cpp")
    _assert_ok(result)

    assert not llama_dir.exists()
    assert sibling.exists()
    assert sandbox.calls() == []


def test_helper_uninstall_vllm_present(sandbox):
    sandbox.make_vllm_venv(installed=True)

    result = sandbox.run("uninstall-vllm")
    _assert_ok(result)

    assert "pip uninstall -y vllm" in sandbox.calls()
    assert not (sandbox.install_dir / ".venv" / "vllm-installed").exists()
    # The worker venv itself stays.
    assert (sandbox.install_dir / ".venv" / "bin" / "pip").exists()


def test_helper_uninstall_vllm_absent_from_existing_venv(sandbox):
    sandbox.make_vllm_venv(installed=False)

    result = sandbox.run("uninstall-vllm")
    _assert_ok(result)

    assert "not installed" in result.stdout
    assert not any("uninstall" in c for c in sandbox.calls())


def _write_rkllama_unit(sandbox: _Sandbox, workdir: Path) -> Path:
    unit = sandbox.unit_dir / "rkllama.service"
    unit.write_text(
        "[Service]\n"
        f"WorkingDirectory={workdir}\n"
        f"ExecStart={workdir}/rkllama-env/bin/python "
        f"{workdir}/rkllama-env/bin/rkllama_server --port 7833\n"
    )
    return unit


def test_helper_uninstall_rknpu_present(sandbox):
    rk_dir = sandbox.root / "rkllama"
    (rk_dir / "rkllama-env" / "bin").mkdir(parents=True)
    (rk_dir / "src").mkdir()
    (rk_dir / "models" / "qwen").mkdir(parents=True)
    (rk_dir / "models" / "qwen" / "w.rkllm").write_text("model data")
    unit = _write_rkllama_unit(sandbox, rk_dir)

    result = sandbox.run("uninstall-rknpu")
    _assert_ok(result)

    assert not unit.exists()
    assert not (rk_dir / "rkllama-env").exists()
    assert (rk_dir / "src").exists()
    assert (rk_dir / "models" / "qwen" / "w.rkllm").read_text() == "model data"
    calls = sandbox.calls()
    assert "systemctl disable --now rkllama.service" in calls
    assert "systemctl daemon-reload" in calls


def test_helper_uninstall_rknpu_refuses_foreign_unit(sandbox):
    unit = sandbox.unit_dir / "rkllama.service"
    unit.write_text("[Service]\nExecStart=/opt/someone-else/server\n")

    result = sandbox.run("uninstall-rknpu")

    assert result.returncode != 0
    assert unit.exists()
    assert sandbox.calls() == []


def test_helper_usage_lists_uninstall_commands(sandbox):
    result = sandbox.run("help")
    for command in UNINSTALL_COMMANDS:
        assert command in result.stdout


def test_helper_is_executable_by_bash():
    assert HELPER.is_file()
    assert os.access(HELPER, os.R_OK)
    assert os.access(HELPER, os.X_OK)
    result = subprocess.run(
        ["bash", "-n", str(HELPER)], capture_output=True, text=True, timeout=120
    )
    assert result.returncode == 0, result.stderr
