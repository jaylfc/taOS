"""When the installer persists a container runtime pin, and when it must not.

Only an explicit ``--runtime`` flag (or ``TAOS_CONTAINER_RUNTIME`` for
unattended installs) may set or change the runtime of an install. A re-run
without it keeps what the install already had. Every host command is stubbed
and every path is under ``tmp_path``; nothing here installs anything.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from install_server_docker_harness import INSTALL_SCRIPT, _extract_func

pytestmark = pytest.mark.skipif(os.name != "posix", reason="bash-only test")

REPO = Path(__file__).resolve().parents[1]
_LOG = 'log(){ echo "[log] $*" >&2; }\nwarn(){ echo "[warn] $*" >&2; }\ndie(){ echo "FATAL: $*" >&2; exit 1; }'
_PIN = "TAOS_CONTAINER_RUNTIME="


def _funcs(*names: str) -> list[str]:
    text = INSTALL_SCRIPT.read_text()
    return [_extract_func(n) for n in names if f"\n{n}() {{" in text]


def _stub(path: Path, body: str = "exit 0") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def _path_dir(tmp: Path) -> Path:
    """A PATH holding only basic file tools, so no host runtime is visible."""
    b = tmp / "bin"
    b.mkdir(exist_ok=True)
    for tool in ["bash", "sh", "env", "grep", "sed", "head", "tail", "cut", "cat",
                 "tee", "mkdir", "chmod", "nohup", "uname", "sleep", "awk"]:
        found = shutil.which(tool)
        if found and not (b / tool).exists():
            (b / tool).symlink_to(found)
    return b


def _bash(tmp: Path, script: str, *args: str, env: dict | None = None, timeout: int = 20):
    f = tmp / "flow.sh"
    f.write_text(script)
    return subprocess.run(
        [shutil.which("bash"), str(f), *args],
        env={"PATH": str(_path_dir(tmp)), "HOME": str(tmp), **(env or {})},
        capture_output=True, text=True, timeout=timeout,
    )


def _resolve(tmp: Path, *args: str, files: tuple = (), env: dict | None = None):
    listed = " ".join(f"'{f}'" for f in files) or "''"
    return _bash(tmp, "\n".join([
        "set -euo pipefail", _LOG,
        *_funcs("read_persisted_runtime_pin", "resolve_container_runtime"),
        f"runtime_pin_files() {{ printf '%s\\n' {listed}; }}",
        'resolve_container_runtime "$@" >/dev/null',
        'echo "resolved=$RESOLVED_CONTAINER_RUNTIME pin=${RUNTIME_PIN-UNDEFINED} '
        'pinned=$RUNTIME_PINNED env=${TAOS_CONTAINER_RUNTIME-unset}"',
    ]), *args, env=env)


def _unit(tmp: Path, name: str, runtime: str | None) -> Path:
    p = tmp / name
    line = f"Environment={_PIN}{runtime}\n" if runtime else ""
    p.write_text(f"[Service]\nEnvironment=PYTHONUNBUFFERED=1\n{line}")
    return p


def test_nothing_chosen_pins_nothing(tmp_path):
    proc = _resolve(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "resolved=lxc pin= pinned=0 env=unset"


def test_rerun_keeps_the_pin_the_install_has(tmp_path):
    proc = _resolve(tmp_path, files=(_unit(tmp_path, "system.service", "docker"),))
    assert proc.stdout.strip() == "resolved=docker pin=docker pinned=0 env=docker", proc.stderr


def test_rerun_of_unpinned_install_ignores_a_stale_runner(tmp_path):
    files = (_unit(tmp_path, "system.service", None),
             _unit(tmp_path, "stale.sh", "docker"))
    proc = _resolve(tmp_path, files=files)
    assert proc.stdout.strip() == "resolved=lxc pin= pinned=0 env=unset", proc.stderr


def test_rerun_reads_the_no_systemd_runner(tmp_path):
    runner = tmp_path / "taos-run.sh"
    runner.write_text(f"export PYTHONUNBUFFERED=1 {_PIN}docker\n")
    proc = _resolve(tmp_path, files=(tmp_path / "absent.service", runner))
    assert "pin=docker pinned=0" in proc.stdout, proc.stderr


@pytest.mark.parametrize("args,env", [(("--runtime", "lxc"), {}), ((), {_PIN[:-1]: "lxc"})])
def test_explicit_choice_changes_the_pin(tmp_path, args, env):
    files = (_unit(tmp_path, "system.service", "docker"),)
    proc = _resolve(tmp_path, *args, files=files, env=env)
    assert proc.stdout.strip() == "resolved=lxc pin=lxc pinned=1 env=lxc", proc.stderr


@pytest.mark.parametrize("args", [("--runtime",), ("--runtime", ""), ("--runtime=",),
                                  ("--runtime", "--other")])
def test_missing_flag_value_errors_instead_of_hanging(tmp_path, args):
    proc = _resolve(tmp_path, *args)
    assert proc.returncode != 0, proc.stdout
    assert "--runtime needs a value" in proc.stderr


def test_macos_ignores_the_flag_and_says_so(tmp_path):
    _stub(tmp_path / "bin" / "uname", "echo Darwin")
    proc = _resolve(tmp_path, "--runtime", "docker")
    assert "pin= " in proc.stdout, proc.stdout + proc.stderr
    assert "no effect on macOS" in proc.stderr


def test_docker_with_its_setup_skipped_is_refused_on_linux_only(tmp_path):
    skip = {"TAOS_SKIP_DOCKER": "1"}
    linux = _stubbed_system(tmp_path / "linux", "Linux", skip)
    assert linux.returncode != 0, linux.stdout
    assert "TAOS_SKIP_DOCKER=1" in linux.stderr
    mac = _stubbed_system(tmp_path / "mac", "Darwin", skip)
    assert mac.stdout.strip() == "resolved=lxc pin= pinned=0 env=unset", mac.stderr
    assert "no effect on macOS" in mac.stderr


def _stubbed_system(tmp: Path, system: str, env: dict):
    _stub(tmp / "bin" / "uname", f"echo {system}")
    return _resolve(tmp, "--runtime", "docker", env=env)


@pytest.mark.parametrize("pinned,ends", [("1", True), ("0", False)])
def test_docker_lost_during_its_own_setup(tmp_path, pinned, ends):
    """The main flow as it stands: Docker is there after the runtime step and
    gone after the Docker step (its package swap failed)."""
    lines = INSTALL_SCRIPT.read_text().splitlines()
    first = next(i for i, l in enumerate(lines) if l.startswith("ensure_container_runtime ||"))
    last = next(i for i, l in enumerate(lines) if l.startswith("# --- clone / update the repo"))
    docker = tmp_path / "bin" / "docker"
    _stub(docker)
    proc = _bash(tmp_path, "\n".join([
        "set -euo pipefail", _LOG,
        *_funcs("runtime_available", "verify_container_runtime_available"),
        "ensure_container_runtime() { :; }",
        f"ensure_docker_for_apps() {{ : > '{docker}.gone'; PATH='{tmp_path}/none'; hash -r; }}",
        f"os_name=Linux RUNTIME_PINNED={pinned} RESOLVED_CONTAINER_RUNTIME=docker",
        *lines[first:last],
        "echo went-on",
    ]))
    assert Path(f"{docker}.gone").exists(), proc.stderr
    assert (proc.returncode != 0) is ends, proc.stdout + proc.stderr
    assert ("went-on" in proc.stdout) is not ends
    assert ("container runtime 'docker' is unavailable" in proc.stderr) is ends


def test_docker_notice_comes_before_anything_is_installed(tmp_path):
    """Run the real script from the top up to the runtime resolution call."""
    lines = INSTALL_SCRIPT.read_text().splitlines()
    call = next(i for i, l in enumerate(lines) if l.startswith('resolve_container_runtime "$@"'))
    installs = [i for i, l in enumerate(lines)
                if l.startswith(("ensure_linux_deps", "ensure_macos_deps", "ensure_container_runtime "))]
    assert installs and call < min(installs), "runtime is resolved after installing starts"
    b = _path_dir(tmp_path)
    calls = tmp_path / "pm.log"
    for pm in ["apt-get", "dnf", "pacman", "apk", "brew", "sudo", "curl", "git", "systemctl"]:
        _stub(b / pm, f'echo "{pm} $*" >> {calls}; exit 1')
    proc = _bash(tmp_path, "\n".join(lines[: call + 1]), "--runtime", "docker",
                 env={"TAOS_INSTALL_DIR": str(tmp_path / "inst")})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = proc.stdout + proc.stderr
    assert "Deploying agents does not work on Docker yet" in out
    assert "does not install incus" in out
    ran = calls.read_text() if calls.exists() else ""
    assert not [l for l in ran.splitlines() if not l.startswith("systemctl ")], ran


def _write_units(tmp: Path, func: str, pin: str) -> str:
    """Run a real systemd unit writer with /etc redirected into tmp."""
    etc = tmp / "etc"
    etc.mkdir(exist_ok=True)
    b = _path_dir(tmp)
    for name in ["systemctl", "loginctl", "sudo", "install"]:
        _stub(b / name)
    _stub(b / "sudo", 'case "$1" in tee|sed) exec "$@" ;; esac\nexit 0')
    _stub(b / "id", 'case "$1" in -gn) echo u ;; *) echo 1000 ;; esac')
    body = _extract_func(func).replace("/etc/systemd/system", str(etc))
    proc = _bash(tmp, "\n".join([
        "set -euo pipefail", _LOG, "ensure_taos_user(){ :; }", "set_data_dir_ownership(){ :; }",
        body, f"INSTALL_DIR='{REPO}'", "TAOS_PORT=6969", "TAOS_BROWSER_PROXY_PORT=6970",
        "USER=u", f"RUNTIME_PIN='{pin}'", "RESOLVED_CONTAINER_RUNTIME=lxc", func,
    ]))
    assert proc.returncode == 0, proc.stderr
    base = etc if func.endswith("system") else tmp / ".config/systemd/user"
    return (base / "tinyagentos.service").read_text()


@pytest.mark.parametrize("func", ["install_linux_systemd_system", "install_linux_systemd_user"])
def test_unit_carries_only_a_real_pin(tmp_path, func):
    unit = _write_units(tmp_path, func, "")
    assert "Environment=TAOS_SPA_DIR=" in unit
    assert _PIN not in unit
    unit = _write_units(tmp_path, func, "docker")
    assert f"\nEnvironment={_PIN}docker\n" in unit


@pytest.mark.parametrize("pin", ["", "docker"])
def test_no_systemd_launch_and_runner_carry_the_pin(tmp_path, pin):
    inst = tmp_path / "inst"
    (inst / "scripts").mkdir(parents=True)
    (inst / "data").mkdir()
    seen = tmp_path / "seen"
    _stub(inst / ".venv/bin/python", f'echo "pin=${{{_PIN[:-1]}-unset}}" >> {seen}')
    b = _path_dir(tmp_path)
    _stub(b / "curl")
    _stub(b / "id", 'case "$1" in -un) echo u ;; *) echo 1000 ;; esac')
    proc = _bash(tmp_path, "\n".join([
        "set -euo pipefail", _LOG, _extract_func("install_linux_nohup"),
        f"INSTALL_DIR='{inst}'", "TAOS_PORT=6969", "TAOS_BROWSER_PROXY_PORT=6970",
        f"RUNTIME_PIN='{pin}'", "install_linux_nohup",
        'i=0; while [[ ! -s ' + str(seen) + ' && $i -lt 50 ]]; do sleep 0.1; i=$((i+1)); done',
        f"bash '{inst}/scripts/taos-run.sh'",
    ]))
    assert proc.returncode == 0, proc.stderr
    assert seen.read_text().splitlines() == [f"pin={pin or 'unset'}"] * 2
