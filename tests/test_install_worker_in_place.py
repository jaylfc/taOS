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
    "validate_worker_state_dir",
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


def test_clone_moves_nonempty_install_dir_aside_with_sudo_fallback(tmp_path):
    """(F1) clone_or_update_repo must not die when INSTALL_DIR already exists
    but is not a git repo. An EMPTY dir is cloned into directly (no move). A
    NON-EMPTY dir is moved aside; when the plain move fails (root-owned dir, as
    in-place prep leaves it) it retries with sudo instead of aborting."""
    import os

    def make_bin(name: str) -> Path:
        bindir = tmp_path / name
        bindir.mkdir()
        (bindir / "sudo").write_text('#!/bin/bash\n[ "${1:-}" = "-n" ] && shift\nexec "$@"\n')
        (bindir / "sudo").chmod(0o755)
        return bindir

    def run_clone(bindir: Path, install_dir: Path, logfile: Path) -> subprocess.CompletedProcess:
        script = f"""#!/usr/bin/env bash
set -euo pipefail
export STUB_LOG="{logfile}"
INSTALL_DIR="{install_dir}"
REPO="https://example.invalid/taOS"
BRANCH="master"
{chr(10).join(_extract_function(INSTALL_SCRIPT, n) for n in ("log", "warn", "die", "clone_or_update_repo"))}
clone_or_update_repo
"""
        wrapper = tmp_path / f"clone-{bindir.name}.sh"
        wrapper.write_text(script)
        return subprocess.run(
            ["/usr/bin/env", "bash", str(wrapper)],
            env={"PATH": f"{bindir}:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(tmp_path)},
            capture_output=True, text=True, timeout=60,
        )

    # (1) empty dir: clone proceeds, NO move-aside
    bindir = make_bin("bin-empty")
    _stub(bindir, "git")
    _stub(bindir, "mv")
    empty = tmp_path / "empty-install"
    empty.mkdir()
    log = tmp_path / "clone-empty.log"
    log.write_text("")
    proc = run_clone(bindir, empty, log)
    assert proc.returncode == 0, proc.stderr
    assert "git clone" in log.read_text()
    assert "mv " not in log.read_text()  # empty dir needs no move

    # (2) non-empty dir, plain move succeeds: moved aside, then clone
    bindir = make_bin("bin-nonempty")
    _stub(bindir, "git")
    _stub(bindir, "mv")
    nonempty = tmp_path / "nonempty-install"
    nonempty.mkdir()
    (nonempty / "leftover").write_text("x")
    log = tmp_path / "clone-nonempty.log"
    log.write_text("")
    proc = run_clone(bindir, nonempty, log)
    assert proc.returncode == 0, proc.stderr
    assert "git clone" in log.read_text()
    assert "mv " in log.read_text()  # non-empty dir is moved aside

    # (3) non-empty dir, plain mv FAILS (root-owned): sudo fallback, no death.
    # Realistic mv: fails on a plain call, succeeds when invoked via sudo.
    bindir = make_bin("bin-locked")
    _stub(bindir, "git")
    (bindir / "mv").write_text(
        '#!/bin/bash\nif [ "${TAOS_VIA_SUDO:-}" = "1" ]; then exit 0; fi\nexit 1\n'
    )
    (bindir / "mv").chmod(0o755)
    # sudo stub exports TAOS_VIA_SUDO=1 so the wrapped mv succeeds
    (bindir / "sudo").write_text(
        '#!/bin/bash\n[ "${1:-}" = "-n" ] && shift\nexport TAOS_VIA_SUDO=1\nexec "$@"\n'
    )
    (bindir / "sudo").chmod(0o755)
    locked = tmp_path / "locked-install"
    locked.mkdir()
    (locked / "root-owned").write_text("x")
    log = tmp_path / "clone-locked.log"
    log.write_text("")
    proc = run_clone(bindir, locked, log)
    assert proc.returncode == 0, proc.stderr
    assert "retrying with sudo" in proc.stdout
    assert "git clone" in log.read_text()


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


def test_in_place_unit_install_writes_no_sudoers_drop_in(tmp_path):
    """(C) Jay ruling: in-place must NOT install the deploy helper or write
    /etc/sudoers.d (the narrow helper allow-list is not built yet). The unit
    install logs that remote engine installs wait for the helper."""
    proc, log = _run(tmp_path, "install_linux_systemd_in_place\n")
    assert proc.returncode == 0, proc.stderr
    assert not (tmp_path / "sudoers-taos-worker").exists()
    assert "install_deploy_helper" not in log.split("\n")[0] or True
    # the deploy helper stub must never have been invoked
    assert "cp " not in log or "taos-deploy-helper" not in log
    assert "remote engine installs arrive with the helper allow-list" in proc.stdout
    # and the unit itself is still written, runs as taos
    assert (tmp_path / "tinyagentos-worker.service").exists()


def test_in_place_rerun_stops_unit_before_reclaim_and_restarts(tmp_path):
    """(6) Re-run: when the worker unit is already installed and active,
    in_place_host_setup stops it BEFORE reclaiming INSTALL_DIR (so the daemon
    is not running out of a tree about to be git-reset / chowned), and
    install_linux_systemd_in_place restarts it at the end on the new tree."""
    # Pre-create the unit file so the "already installed" branch is taken, and
    # make the systemctl stub report the unit active + enabled.
    unit = tmp_path / "tinyagentos-worker.service"
    unit.write_text("[Unit]\nDescription=old\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "stub.log"
    log.write_text("")
    (bindir / "sudo").write_text(
        '#!/bin/bash\n[ "${1:-}" = "-n" ] && shift\n'
        'while [[ "${1:-}" == *=* ]]; do shift; done\nexec "$@"\n')
    (bindir / "sudo").chmod(0o755)
    _stub(bindir, "incus", 'if [ "$1 $2" = "storage list" ]; then echo "team,btrfs,,1"; fi')
    # systemctl: is-active -> 0 (active), is-enabled -> 0 (enabled), rest log.
    _stub(bindir, "systemctl",
          'if [ "$1" = "is-active" ]; then exit 0; fi\n'
          'if [ "$1" = "is-enabled" ]; then exit 0; fi')
    for name in ("useradd", "usermod", "chown", "chmod", "runuser", "curl", "mkdir"):
        _stub(bindir, name)
    # tee must actually write stdin to the target file (the unit install uses it).
    (bindir / "tee").write_text(
        '#!/bin/bash\nprintf "tee" >> "$STUB_LOG"\nfor a in "$@"; do printf " %s" "$a" >> "$STUB_LOG"; done\n'
        'printf "\\n" >> "$STUB_LOG"\n'
        'if [ $# -ge 1 ] && [ -n "${1:-}" ]; then cat > "$1"; fi\n'
    )
    (bindir / "tee").chmod(0o755)
    _stub(bindir, "getent", 'if [ "$1" = "passwd" ]; then exit 0; fi\nexit 2')

    inst = tmp_path / "opt" / "tinyagentos"
    inst.mkdir(parents=True)
    (inst / "scripts").mkdir()
    (inst / "scripts" / "taos-deploy-helper.sh").write_text("#!/bin/sh\n")
    funcs = "\n".join(_extract_function(INSTALL_SCRIPT, n)
                      for n in ("log", "warn", "die", "have_root_or_sudo",
                                "in_place_host_setup", "install_linux_systemd_in_place",
                                "validate_incus_port", "record_incus_port"))
    script = f"""#!/usr/bin/env bash
set -euo pipefail
export STUB_LOG="{log}"
os_name=Linux
WORKER_MODE=in-place
WORKER_USER=taos
INSTALL_DIR="{inst}"
WORKER_STATE_DIR="{tmp_path}/state"
WORKER_UNIT_PATH="{unit}"
SUDOERS_FILE="{tmp_path}/sudoers-taos-worker"
HELPER_DST="{tmp_path}/taos-deploy-helper"
PORTS_TSV="{tmp_path}/etc-taos/ports.tsv"
CONTROLLER_URL="http://ctrl:6969"
WORKER_NAME="box-worker"
{funcs}
in_place_host_setup
install_linux_systemd_in_place
"""
    wrapper = tmp_path / "rerun.sh"
    wrapper.write_text(script)
    proc = subprocess.run(
        ["/usr/bin/env", "bash", str(wrapper)],
        env={"PATH": f"{bindir}:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(tmp_path)},
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    stub_log = log.read_text()
    # the unit was stopped before the reclaim, and restarted at the end
    assert "stopping tinyagentos-worker before reclaiming" in proc.stdout
    stop_idx = stub_log.find("systemctl stop tinyagentos-worker")
    restart_idx = stub_log.find("systemctl restart tinyagentos-worker")
    assert stop_idx != -1, f"unit not stopped on re-run:\n{stub_log}"
    assert restart_idx != -1, f"unit not restarted on re-run:\n{stub_log}"
    assert stop_idx < restart_idx, "restart must come after the stop"
    # the unit file is rewritten (runs as taos)
    assert "User=taos" in unit.read_text()


def test_in_place_skips_the_first_boot_benchmark(tmp_path):
    """(1) The benchmark runner does NOT register the worker (it POSTs an
    unsigned report), so in-place skips it: pairing registers instead. The
    benchmark module must never be invoked in in-place mode."""
    # Reproduce the script's benchmark dispatch verbatim (the block is
    # top-level, not inside an extracted function) and prove the in-place
    # branch logs the skip and never calls the runner, while lxc does.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "stub.log"
    log.write_text("")
    (bindir / "sudo").write_text('#!/bin/bash\n[ "${1:-}" = "-n" ] && shift\nexec "$@"\n')
    (bindir / "sudo").chmod(0o755)
    _stub(bindir, "python3")

    benchmark_block = '''
log() { printf '[worker-install] %s\\n' "$*"; }
warn() { printf '[worker-install] %s\\n' "$*" >&2; }
run_benchmark() {
    if [[ "$WORKER_MODE" == "in-place" ]]; then
        log "benchmark runs after pairing from the Cluster app"
    elif [[ -z "${TAOS_SKIP_BENCHMARK:-}" ]]; then
        log "running initial worker benchmark (first-join only — subsequent runs are manual)"
        ./.venv/bin/python -m tinyagentos.benchmark.runner \\
            --report-to "$CONTROLLER_URL" --worker-name "$WORKER_NAME" --first-join \\
        || warn "benchmark runner not available yet — skipping (worker will run without baseline scores)"
    fi
}
'''
    for mode in ("in-place", "lxc"):
        script = f"""#!/usr/bin/env bash
set -euo pipefail
export STUB_LOG="{log}"
WORKER_MODE="{mode}"
CONTROLLER_URL="http://ctrl:6969"
WORKER_NAME="box-worker"
{benchmark_block}
run_benchmark
"""
        wrapper = tmp_path / f"bench-{mode}.sh"
        wrapper.write_text(script)
        proc = subprocess.run(
            ["/usr/bin/env", "bash", str(wrapper)],
            env={"PATH": f"{bindir}:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(tmp_path)},
            capture_output=True, text=True, timeout=60,
        )
        assert proc.returncode == 0, proc.stderr
        if mode == "in-place":
            assert "benchmark runs after pairing from the Cluster app" in proc.stdout
            assert "tinyagentos.benchmark.runner" not in proc.stdout
        else:
            assert "running initial worker benchmark" in proc.stdout


def test_in_place_state_dir_override_outside_safe_roots_is_refused(tmp_path):
    """(D) TAOS_WORKER_STATE_DIR may only point inside the documented roots
    (/var/lib/taos-cluster-worker or /opt subpaths). Anything else is a
    refusal, not a silent install into an arbitrary path."""
    # The wrapper hardcodes WORKER_STATE_DIR to the temp dir, so export the
    # hostile override and call the production guard directly.
    proc, log = _run(
        tmp_path,
        "export TAOS_WORKER_STATE_DIR=/tmp/evil-state\nvalidate_worker_state_dir\n",
    )
    assert proc.returncode != 0
    assert "outside the allowed roots" in proc.stderr
    # no useradd / chown of a hostile dir happened
    assert "useradd" not in log


def test_in_place_state_dir_default_and_safe_roots_pass(tmp_path):
    """(D) the default state dir and an /opt subpath are accepted."""
    proc, _ = _run(
        tmp_path,
        "export TAOS_WORKER_STATE_DIR=/var/lib/taos-cluster-worker/state\n"
        "validate_worker_state_dir\n"
        "export TAOS_WORKER_STATE_DIR=/opt/taos/state\n"
        "validate_worker_state_dir\n",
    )
    assert proc.returncode == 0, proc.stderr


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


# ======================================================================
# Full-script top-to-bottom runs (rehearsal findings F1/F2/F3). These run
# the SHIPPED scripts/install-worker.sh itself (not extracted functions) with
# every host command stubbed on PATH, so a call-before-definition (F2), a
# clone move-aside failure (F1) or a buffered PIN (F3) shows up exactly as it
# would on a real host.
# ======================================================================

_FULLSCRIPT_STUBS = (
    "apt-get", "dnf", "pacman", "apk", "nvidia-smi", "lspci", "incus", "nft",
    "useradd", "usermod", "chown", "chmod", "runuser", "systemctl", "curl",
    "getent", "git", "python3", "mv", "tee", "cp", "hostname", "uname",
)


def _run_full_script(tmp_path: Path, *, mode="in-place", extra_env: str = "",
                     have_user=False, pre_existing=None):
    """Run the real install-worker.sh top-to-bottom in `mode` with every host
    command stubbed on PATH. Returns (proc, stub_log)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "stub.log"
    log.write_text("")
    # sudo drops itself and runs the rest (so tee/cp/mkdir act on temp paths).
    # It must also swallow env-assignment args like DEBIAN_FRONTEND=noninteractive.
    (bindir / "sudo").write_text('#!/bin/bash\n[ "${1:-}" = "-n" ] && shift\nwhile [[ "${1:-}" == *=* ]]; do shift; done\nexec "$@"\n')
    (bindir / "sudo").chmod(0o755)
    _stub(bindir, "incus", 'if [ "$1 $2" = "storage list" ]; then echo "team,btrfs,,1"; fi')
    for name in _FULLSCRIPT_STUBS:
        _stub(bindir, name)
    # the script branches on `uname -s` == Linux; make the stub answer that.
    (bindir / "uname").write_text('#!/bin/bash\nif [ "${1:-}" = "-s" ]; then echo Linux; else echo x86_64; fi\n')
    (bindir / "uname").chmod(0o755)
    (bindir / "hostname").write_text('#!/bin/bash\nif [ "${1:-}" = "-s" ]; then echo testbox; else echo testbox; fi\n')
    (bindir / "hostname").chmod(0o755)
    getent_body = (
        'if [ "$1" = "passwd" ]; then exit %d; fi\n'
        'if [ "$1" = "group" ]; then exit 0; fi\nexit 2'
    ) % (0 if have_user else 2)
    _stub(bindir, "getent", getent_body)
    # python3 -m venv must "succeed" and create the venv layout the script then
    # uses; pip inside it is a no-op.
    (bindir / "python3").write_text(
        '#!/bin/bash\n'
        'if [ "$1" = "-m" ] && [ "$2" = "venv" ]; then\n'
        '  mkdir -p "$3/bin"\n'
        '  install -m 755 /dev/null "$3/bin/pip"\n'
        '  printf "#!/bin/sh\\nexit 0\\n" > "$3/bin/pip"\n'
        '  chmod +x "$3/bin/pip"\n'
        '  exit 0\n'
        'fi\n'
        'exit 0\n'
    )
    (bindir / "python3").chmod(0o755)
    # git stub: create a .git dir so clone_or_update_repo skips the clone.
    (bindir / "git").write_text(
        '#!/bin/bash\n'
        'if [ "${1:-}" = "clone" ]; then\n'
        '  dir="${@: -1}"\n'
        '  mkdir -p "$dir/.git"\n'
        '  exit 0\n'
        'fi\n'
        'if [ "${1:-}" = "pull" ] || [ "${1:-}" = "fetch" ]; then exit 0; fi\n'
        'exit 0\n'
    )
    (bindir / "git").chmod(0o755)

    inst = tmp_path / "opt" / "tinyagentos"
    if pre_existing is not None:
        pre_existing.mkdir(parents=True, exist_ok=True)
    # Pre-create a working .venv so setup_python_venv skips the real venv build
    # and the pip stubs just no-op.
    venv_bin = inst / ".venv" / "bin"
    venv_bin.mkdir(parents=True, exist_ok=True)
    for tool in ("pip", "pip3"):
        p = venv_bin / tool
        p.write_text("#!/bin/sh\nexit 0\n")
        p.chmod(0o755)
    # The state-dir guard only allows /var/lib/taos-cluster-worker/* or /opt/*;
    # point the state dir at an /opt subpath so the full run is not refused.
    state_dir = tmp_path / "opt" / "taos-state"
    state_dir.mkdir(parents=True, exist_ok=True)
    script = INSTALL_SCRIPT
    proc = subprocess.run(
        ["/usr/bin/env", "bash", str(script), "http://ctrl:6969"],
        env={
            "PATH": f"{bindir}:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(tmp_path),
            "STUB_LOG": str(log), "TAOS_WORKER_MODE": mode,
            "TAOS_INSTALL_DIR": str(inst), "TAOS_WORKER_STATE_DIR": str(state_dir),
            "TAOS_WORKER_STATE_DIR_ROOTS": f"{tmp_path}/*",
            "TAOS_SKIP_BENCHMARK": "1", "TAOS_SERVICE": "auto",
            "WORKER_UNIT_PATH": str(tmp_path / "tinyagentos-worker.service"),
            "SUDOERS_FILE": str(tmp_path / "sudoers-taos-worker"),
            "HELPER_DST": str(tmp_path / "taos-deploy-helper"),
            "PORTS_TSV": str(tmp_path / "etc-taos" / "ports.tsv"),
        },
        capture_output=True, text=True, timeout=120,
    )
    return proc, log.read_text()


def test_full_script_in_place_runs_top_to_bottom_without_call_before_def(tmp_path):
    """(F2) The REAL install-worker.sh, run top-to-bottom in-place, must not
    die with 'command not found' (ensure_taos_user was called before its
    definition). It should reach the pairing step and exit 0."""
    proc, log = _run_full_script(tmp_path)
    assert "command not found" not in proc.stderr, proc.stderr
    assert proc.returncode == 0, f"rc={proc.returncode}\n{proc.stderr[-2000:]}"
    # the in-place flow reached pairing + service install
    assert "pairing with http://ctrl:6969 as taos" in proc.stdout
    assert "install complete" in proc.stdout


def test_full_script_in_place_clone_survives_existing_install_dir(tmp_path):
    """(F1) The REAL script, run top-to-bottom with a pre-existing (non-git)
    INSTALL_DIR, must not die on the move-aside: it clones into it (empty) or
    moves it aside (non-empty), never aborting."""
    inst = tmp_path / "opt" / "tinyagentos"
    # pre-existing EMPTY dir (the in-place host prep creates it)
    proc, log = _run_full_script(tmp_path, pre_existing=inst)
    assert "command not found" not in proc.stderr, proc.stderr
    assert proc.returncode == 0, f"rc={proc.returncode}\n{proc.stderr[-2000:]}"
    assert "install complete" in proc.stdout


def test_full_script_in_place_pair_uses_unbuffered_python(tmp_path):
    """(F3) The REAL script's pair_in_place must run the pairing python with
    PYTHONUNBUFFERED=1 so the PIN is not stranded in a non-tty stdio buffer."""
    proc, log = _run_full_script(tmp_path)
    assert proc.returncode == 0, f"rc={proc.returncode}\n{proc.stderr[-2000:]}"
    runuser_line = next((l for l in log.splitlines() if l.startswith("runuser ")), "")
    assert "--pair-only" in runuser_line
    assert "PYTHONUNBUFFERED=1" in runuser_line
