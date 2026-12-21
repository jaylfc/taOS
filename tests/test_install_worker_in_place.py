"""TAOS_WORKER_MODE=in-place: join a Linux host as the `taos` system user.

Card tsk-4dfk6e. The in-place mode of ``scripts/install-worker.sh`` joins a
host through the join-in-place daemon (no worker LXC, no new storage pool, no
nftables rule, no bundled Ollama) as a dedicated unprivileged `taos` user.

The shell functions are extracted from the shipped script (same technique as
tests/test_install_worker_macos.py) and run in a wrapper with every host
command (sudo, useradd, usermod, getent, chown, runuser, incus, nft, curl,
systemctl) stubbed on PATH to log its argv. Every path the functions write
(unit file, sudoers drop-in, ports.tsv, deploy helper, state dir) comes from a
variable, so nothing outside the test's temp dir is touched.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install-worker.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None, reason="bash required to exercise the installer"
)

FUNCTIONS = [
    "log",
    "warn",
    "die",
    "have_root_or_sudo",
    "in_place_host_setup",
    "dispatch_phase",
    "ensure_taos_user",
    "validate_incus_port",
    "record_incus_port",
    "install_deploy_helper",
    "install_linux_systemd_in_place",
    "pair_in_place",
    "install_taos_ollama",
]


def _extract_function(script: Path, name: str) -> str:
    text = script.read_text()
    match = re.search(rf"^{re.escape(name)}\(\)\s*\{{", text, re.MULTILINE)
    assert match, f"{name}() not found in {script}"
    depth = 0
    index = match.end() - 1
    while index < len(text):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[match.start() : index + 1]
        index += 1
    raise AssertionError(f"no closing brace for {name}()")


def _stub(bindir: Path, name: str, body: str = "") -> None:
    path = bindir / name
    path.write_text(
        '#!/bin/bash\nprintf "%s" "' + name + '" >> "$STUB_LOG"\n'
        'for a in "$@"; do printf " %s" "$a" >> "$STUB_LOG"; done\n'
        'printf "\\n" >> "$STUB_LOG"\n' + body + "\n"
    )
    path.chmod(0o755)


def _run(tmp_path: Path, body: str, *, mode="in-place", pools="team,btrfs,,1",
         extra_env: str = "", have_user=False):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "stub.log"
    log.write_text("")
    # sudo drops itself and runs the rest, so tee/cp/mkdir act on temp paths.
    (bindir / "sudo").write_text('#!/bin/bash\n[ "${1:-}" = "-n" ] && shift\nexec "$@"\n')
    (bindir / "sudo").chmod(0o755)
    _stub(bindir, "incus", f'if [ "$1 $2" = "storage list" ]; then echo "{pools}"; fi')
    for name in ("nft", "useradd", "usermod", "chown", "chmod", "runuser", "systemctl", "curl"):
        _stub(bindir, name)
    getent_body = (
        'if [ "$1" = "passwd" ]; then exit %d; fi\n'
        'if [ "$1" = "group" ]; then exit 0; fi\nexit 2'
    ) % (0 if have_user else 2)
    _stub(bindir, "getent", getent_body)

    funcs = "\n".join(_extract_function(INSTALL_SCRIPT, n) for n in FUNCTIONS)
    inst = tmp_path / "opt" / "tinyagentos"
    (inst / "scripts").mkdir(parents=True)
    (inst / "scripts" / "taos-deploy-helper.sh").write_text("#!/bin/sh\n")
    script = f"""#!/usr/bin/env bash
set -euo pipefail
export STUB_LOG="{log}"
os_name=Linux
PHASE=host
WORKER_MODE="{mode}"
WORKER_USER=taos
INSTALL_DIR="{inst}"
WORKER_STATE_DIR="{tmp_path}/state"
WORKER_UNIT_PATH="{tmp_path}/tinyagentos-worker.service"
SUDOERS_FILE="{tmp_path}/sudoers-taos-worker"
HELPER_DST="{tmp_path}/taos-deploy-helper"
PORTS_TSV="{tmp_path}/etc-taos/ports.tsv"
CONTROLLER_URL="http://ctrl:6969"
WORKER_NAME="box-worker"
{extra_env}
{funcs}
phase1_host_prep() {{ echo "FUNC phase1_host_prep" >> "$STUB_LOG"; }}
setup_port_forward() {{ echo "FUNC setup_port_forward" >> "$STUB_LOG"; }}
reexec_into_worker_lxc() {{ echo "FUNC reexec_into_worker_lxc" >> "$STUB_LOG"; }}
phase2_inside_lxc() {{ echo "FUNC phase2_inside_lxc" >> "$STUB_LOG"; }}
{body}
"""
    wrapper = tmp_path / "wrapper.sh"
    wrapper.write_text(script)
    proc = subprocess.run(
        ["/usr/bin/env", "bash", str(wrapper)],
        env={"PATH": f"{bindir}:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(tmp_path)},
        capture_output=True, text=True, timeout=60,
    )
    return proc, log.read_text()


FORBIDDEN = ("admin init", "storage create", "storage delete", "storage rename",
             "launch", "nft ", "curl ", "FUNC phase1_host_prep",
             "FUNC setup_port_forward", "FUNC reexec_into_worker_lxc")


def test_in_place_leaves_existing_incus_alone(tmp_path):
    """(a) a host with a pool `team`: no init/storage/launch/nft/ollama, and
    the leave-alone line is logged."""
    proc, log = _run(tmp_path, "dispatch_phase\ninstall_taos_ollama\n")
    assert proc.returncode == 0, proc.stderr
    for bad in FORBIDDEN:
        assert bad not in log, f"{bad!r} must not run in in-place mode:\n{log}"
    assert "incus already initialised: leaving existing pools and containers alone" in proc.stdout


def test_unit_runs_as_taos_with_join_in_place_flags(tmp_path):
    """(b) User=taos, ExecStart ends --headless --join-in-place --no-incus-enroll."""
    proc, log = _run(tmp_path, "install_linux_systemd_in_place\n")
    assert proc.returncode == 0, proc.stderr
    unit = (tmp_path / "tinyagentos-worker.service").read_text()
    assert "User=taos" in unit
    exec_line = next(l for l in unit.splitlines() if l.startswith("ExecStart="))
    assert exec_line.endswith("--headless --join-in-place --no-incus-enroll")
    assert "http://ctrl:6969 --name box-worker" in exec_line
    assert f"Environment=TAOS_WORKER_STATE_DIR={tmp_path}/state" in unit


def test_incus_enroll_opt_in_drops_the_skip_flag(tmp_path):
    proc, _ = _run(tmp_path, "install_linux_systemd_in_place\n",
                   extra_env="TAOS_INCUS_ENROLL=1")
    assert proc.returncode == 0, proc.stderr
    unit = (tmp_path / "tinyagentos-worker.service").read_text()
    assert "--no-incus-enroll" not in unit
    assert next(l for l in unit.splitlines() if l.startswith("ExecStart=")
                ).endswith("--headless --join-in-place")


def test_useradd_is_system_nologin_without_password(tmp_path):
    """(c) system user, nologin shell, no password option, no group changes,
    dirs chowned to taos."""
    proc, log = _run(tmp_path, "ensure_taos_user\n")
    assert proc.returncode == 0, proc.stderr
    line = next(l for l in log.splitlines() if l.startswith("useradd "))
    assert "--system" in line and "/usr/sbin/nologin" in line
    assert "--home-dir /var/lib/taos-cluster-worker" in line
    assert line.rstrip().endswith(" taos")
    for opt in ("--password", " -p ", "--create-home", " -m "):
        assert opt not in line
    assert "usermod" not in log
    assert any(l.startswith("chown") and "taos" in l and str(tmp_path / "state") in l
               for l in log.splitlines())


def test_taos_never_joins_incus_admin_and_unit_has_no_supplementary_groups(tmp_path):
    """incus-admin is root in practice: never granted via useradd/usermod and
    never via SupplementaryGroups= in the unit (owner ruling: narrow helper)."""
    proc, log = _run(tmp_path, "ensure_taos_user\ninstall_linux_systemd_in_place\n")
    assert proc.returncode == 0, proc.stderr
    for l in log.splitlines():
        if l.startswith(("useradd", "usermod")):
            assert "incus-admin" not in l
    assert "usermod" not in log
    unit = (tmp_path / "tinyagentos-worker.service").read_text()
    assert "SupplementaryGroups" not in unit
    assert "incus-admin" not in unit


def test_useradd_skipped_when_user_exists(tmp_path):
    proc, log = _run(tmp_path, "ensure_taos_user\n", have_user=True)
    assert proc.returncode == 0, proc.stderr
    assert not any(l.startswith("useradd") for l in log.splitlines())


def test_sudoers_names_taos_and_only_the_helper(tmp_path):
    """(c) one non-comment line, the worker user, the one helper path."""
    proc, _ = _run(tmp_path, "install_deploy_helper\n")
    assert proc.returncode == 0, proc.stderr
    rules = [l for l in (tmp_path / "sudoers-taos-worker").read_text().splitlines()
             if l.strip() and not l.startswith("#")]
    assert rules == [f"taos ALL=(ALL) NOPASSWD: {tmp_path}/taos-deploy-helper"]


def test_incus_port_outside_safe_range_dies_naming_range(tmp_path):
    """(d) 8443 dies naming 30000-32767 and writes nothing."""
    proc, _ = _run(tmp_path, "install_linux_systemd_in_place\n",
                   extra_env="TAOS_INCUS_PORT=8443")
    assert proc.returncode != 0
    assert "30000-32767" in proc.stderr
    assert not (tmp_path / "tinyagentos-worker.service").exists()
    assert not (tmp_path / "etc-taos" / "ports.tsv").exists()


def test_incus_port_in_range_is_passed_and_recorded_once(tmp_path):
    """(d) 30900 lands in ExecStart and ports.tsv; a rerun adds no second line."""
    body = "install_linux_systemd_in_place\ninstall_linux_systemd_in_place\n"
    proc, _ = _run(tmp_path, body, extra_env="TAOS_INCUS_PORT=30900")
    assert proc.returncode == 0, proc.stderr
    unit = (tmp_path / "tinyagentos-worker.service").read_text()
    assert "--incus-port 30900" in unit
    lines = (tmp_path / "etc-taos" / "ports.tsv").read_text().splitlines()
    assert lines == ["30900\ttaos-incus\tworker incus listener"]


def test_pair_runs_in_foreground_as_taos_with_pair_only(tmp_path):
    proc, log = _run(tmp_path, "pair_in_place\n")
    assert proc.returncode == 0, proc.stderr
    line = next(l for l in log.splitlines() if l.startswith("runuser "))
    assert "-u taos --" in line and "--pair-only" in line
    assert f"TAOS_WORKER_STATE_DIR={tmp_path}/state" in line


def test_default_mode_still_runs_phase1(tmp_path):
    """(e) lxc mode: phase 1 prep, port forward and re-exec, then exit 0."""
    proc, log = _run(tmp_path, "dispatch_phase\n", mode="lxc")
    assert proc.returncode == 0, proc.stderr
    funcs = [l for l in log.splitlines() if l.startswith("FUNC ")]
    assert funcs == ["FUNC phase1_host_prep", "FUNC setup_port_forward",
                     "FUNC reexec_into_worker_lxc"]
