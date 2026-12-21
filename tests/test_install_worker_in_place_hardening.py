"""Round-2 hardening tests for scripts/install-worker.sh in-place mode.

Card tsk-4dfk6e, lead fix-round round 2 (bus 12901). These target the eight
round-2 items with RED-FIRST tests that fail on the round-1 head 2da290a77:

  1. the state-dir guard must run right after variable setup, BEFORE anything
     touches disk (not after in_place_host_setup already mkdir/chowned);
  2. the state-dir guard must canonicalise (realpath -m), refuse any path with
     "..", require a level below the root, and ensure_taos_user must never
     chown a dirname;
  4. TAOS_INSTALL_DIR gets the same canonical guard in in-place mode;
  6. the re-run restart happens only when the stop actually ran (a flag), and
     the installer ends with `systemctl is-active`, failing loudly if the unit
     is not active;
  7. a failed foreground pairing (the 600 s TimeoutError) is caught in the
     script: it tells the user to re-run install-worker.sh and exits non-zero.

The harness is self-contained (its own function extraction + PATH stubs) so the
suite can run red-first against the round-1 product without touching the other
installer test files.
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


def _run(
    tmp_path: Path,
    names: list[str],
    body: str,
    *,
    extra_env: str = "",
    inst: str | None = None,
    state: str | None = None,
    unit: str | None = None,
    systemctl_body: str = "",
    getent_have_user: bool = False,
    pre_unit_text: str | None = None,
):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    log = tmp_path / "stub.log"
    log.write_text("")
    (bindir / "sudo").write_text(
        '#!/bin/bash\n[ "${1:-}" = "-n" ] && shift\n'
        'while [[ "${1:-}" == *=* ]]; do shift; done\nexec "$@"\n'
    )
    (bindir / "sudo").chmod(0o755)
    _stub(bindir, "incus", 'if [ "$1 $2" = "storage list" ]; then echo "team,btrfs,,1"; fi')
    for name in ("nft", "useradd", "usermod", "chown", "chmod", "runuser", "curl", "mkdir"):
        _stub(bindir, name, systemctl_body if name == "systemctl" else "")
    _stub(bindir, "systemctl", systemctl_body)
    # tee must actually write stdin to the target file (the unit install uses it).
    (bindir / "tee").write_text(
        '#!/bin/bash\nprintf "tee" >> "$STUB_LOG"\n'
        'for a in "$@"; do printf " %s" "$a" >> "$STUB_LOG"; done\n'
        'printf "\\n" >> "$STUB_LOG"\n'
        'if [ $# -ge 1 ] && [ -n "${1:-}" ]; then cat > "$1"; fi\n'
    )
    (bindir / "tee").chmod(0o755)
    getent_body = (
        'if [ "$1" = "passwd" ]; then exit %d; fi\n'
        'if [ "$1" = "group" ]; then exit 0; fi\nexit 2'
    ) % (0 if getent_have_user else 2)
    _stub(bindir, "getent", getent_body)

    funcs = "\n".join(_extract_function(INSTALL_SCRIPT, n) for n in names)
    inst_dir = Path(inst) if inst else tmp_path / "opt" / "tinyagentos"
    inst_dir.mkdir(parents=True, exist_ok=True)
    (inst_dir / "scripts").mkdir(exist_ok=True)
    (inst_dir / "scripts" / "taos-deploy-helper.sh").write_text("#!/bin/sh\n")
    unit_path = Path(unit) if unit else tmp_path / "tinyagentos-worker.service"
    if pre_unit_text is not None:
        unit_path.write_text(pre_unit_text)
    state_dir = state if state is not None else str(tmp_path / "state")

    script = f"""#!/usr/bin/env bash
set -euo pipefail
export STUB_LOG="{log}"
os_name=Linux
PHASE=host
WORKER_MODE="in-place"
WORKER_USER=taos
INSTALL_DIR="{inst_dir}"
WORKER_STATE_DIR="{state_dir}"
WORKER_UNIT_PATH="{unit_path}"
SUDOERS_FILE="{tmp_path}/sudoers-taos-worker"
HELPER_DST="{tmp_path}/taos-deploy-helper"
PORTS_TSV="{tmp_path}/etc-taos/ports.tsv"
CONTROLLER_URL="http://ctrl:6969"
WORKER_NAME="box-worker"
{extra_env}
{funcs}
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


# --------------------------------------------------------------------------
# Item 2 / 4: canonical path guards (no prefix match, no "..", level below root)
# --------------------------------------------------------------------------

def _guard(tmp_path: Path, func: str, path: str):
    """Call a guard with `path` as $1 and also export it as the env override, so
    the test is robust to whether the guard reads the arg or the env."""
    env = {
        "validate_worker_state_dir": "TAOS_WORKER_STATE_DIR",
        "validate_install_dir": "TAOS_INSTALL_DIR",
    }[func]
    return _run(
        tmp_path,
        ["log", "warn", "die", func],
        f'export {env}="{path}"\n{func} "{path}"\n',
    )


def test_guard_state_dir_refuses_parent_traversal(tmp_path):
    """(2) /opt/../etc/x canonicalises to /etc/x and must be refused. The
    round-1 prefix match accepted it because the raw string starts with /opt/."""
    proc, _ = _guard(tmp_path, "validate_worker_state_dir", "/opt/../etc/x")
    assert proc.returncode != 0, f"traversal path accepted:\n{proc.stdout}"
    assert ".." in proc.stderr or "refus" in proc.stderr.lower()


def test_guard_state_dir_refuses_single_level_under_opt(tmp_path):
    """(2) A state dir one level under /opt (/opt/x) is refused: its dirname is
    /opt, which must never be chowned. State needs /opt/<x>/<y>."""
    proc, _ = _guard(tmp_path, "validate_worker_state_dir", "/opt/worker-state")
    assert proc.returncode != 0, f"/opt/<x> state dir accepted:\n{proc.stdout}"


def test_guard_state_dir_refuses_root_and_roots_themselves(tmp_path):
    """(2) /, /opt and /var/lib/taos-cluster-worker itself are all refused."""
    for bad in ("/", "/opt", "/var/lib/taos-cluster-worker"):
        proc, _ = _guard(tmp_path, "validate_worker_state_dir", bad)
        assert proc.returncode != 0, f"{bad} accepted:\n{proc.stdout}"


def test_guard_state_dir_accepts_default_and_deep_paths(tmp_path):
    """(2) The production default and an /opt/<x>/<y> state dir pass."""
    for good in ("/var/lib/taos-cluster-worker/state", "/opt/taos/state"):
        proc, _ = _guard(tmp_path, "validate_worker_state_dir", good)
        assert proc.returncode == 0, f"{good} refused:\n{proc.stderr}"


def test_guard_install_dir_refuses_bad_and_accepts_opt_name(tmp_path):
    """(4) TAOS_INSTALL_DIR must canonicalise to /opt/<name>: never /opt itself,
    never /, no "..", no arbitrary path. /opt/tinyagentos passes."""
    for bad in ("/opt", "/", "/opt/../etc", "/etc/x", "/var/lib/taos-cluster-worker"):
        proc, _ = _guard(tmp_path, "validate_install_dir", bad)
        assert proc.returncode != 0, f"install dir {bad} accepted:\n{proc.stdout}"
    proc, _ = _guard(tmp_path, "validate_install_dir", "/opt/tinyagentos")
    assert proc.returncode == 0, f"/opt/tinyagentos refused:\n{proc.stderr}"


def test_ensure_taos_user_never_chowns_a_dirname(tmp_path):
    """(2) ensure_taos_user chowns the state dir itself, never its dirname. For a
    /opt/<x>/<y> state dir the dirname /opt/<x> must NOT be chowned (round 1 did
    `chown taos "$(dirname ...)"`)."""
    state = str(tmp_path / "opt-root" / "taos" / "state")
    proc, log = _run(
        tmp_path,
        ["log", "warn", "die", "ensure_taos_user"],
        f"WORKER_STATE_DIR=\"{state}\"\nensure_taos_user\n",
        getent_have_user=True,
    )
    assert proc.returncode == 0, proc.stderr
    chown_targets = [
        line.split(" taos ", 1)[1].strip()
        for line in log.splitlines()
        if line.startswith("chown ")
    ]
    dirname_of_state = str(tmp_path / "opt-root" / "taos")
    assert dirname_of_state not in chown_targets, (
        f"chowned a dirname:\n{log}"
    )
    # the state dir itself is chowned
    assert any(state in t for t in chown_targets), f"state dir not chowned:\n{log}"


# --------------------------------------------------------------------------
# Item 1: the guard runs before anything touches disk
# --------------------------------------------------------------------------

def _first_call_line(text: str, name: str) -> int | None:
    """First line where `name` is invoked as a command (not its definition)."""
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        if re.match(rf"^{re.escape(name)}\(\)", s):
            continue  # definition
        if re.match(rf"^{re.escape(name)}(\s|$)", s):
            return i
    return None


def test_guard_runs_before_dispatch_and_clone(tmp_path):
    """(1) The state-dir (and install-dir) guard is called right after variable
    setup, before dispatch_phase (which mkdir/chowns) and before the clone. On
    the round-1 head the guard call sat far below dispatch_phase."""
    text = INSTALL_SCRIPT.read_text()
    guard = _first_call_line(text, "validate_worker_state_dir")
    dispatch = _first_call_line(text, "dispatch_phase")
    clone = _first_call_line(text, "clone_or_update_repo")
    assert guard is not None, "no top-level guard call found"
    assert dispatch is not None and clone is not None
    assert guard < dispatch, f"guard at {guard} runs after dispatch_phase at {dispatch}"
    assert guard < clone, f"guard at {guard} runs after clone at {clone}"


# --------------------------------------------------------------------------
# Item 6: restart only when the stop ran; fail loudly if not active
# --------------------------------------------------------------------------

def test_fresh_install_does_not_restart_the_unit(tmp_path):
    """(6) A fresh install (nothing was stopped) must not issue a restart. The
    round-1 block keyed off `is-enabled`, which is true straight after
    `enable --now`, so even a fresh install restarted."""
    proc, log = _run(
        tmp_path,
        ["log", "warn", "die", "validate_incus_port", "record_incus_port",
         "install_linux_systemd_in_place"],
        "install_linux_systemd_in_place\n",
    )
    assert proc.returncode == 0, proc.stderr
    assert "systemctl restart" not in log, f"fresh install restarted:\n{log}"


def test_rerun_restarts_because_it_stopped(tmp_path):
    """(6) When in_place_host_setup stopped the unit, the end of the install
    restarts it (stop before restart). Guard: passes on both heads."""
    unit = tmp_path / "tinyagentos-worker.service"
    proc, log = _run(
        tmp_path,
        ["log", "warn", "die", "have_root_or_sudo", "in_place_host_setup",
         "validate_incus_port", "record_incus_port", "install_linux_systemd_in_place",
         "in_place_exit_warning"],
        "check_state_dir_on_disk() { :; }  # stubbed: it has its own tests below\n"
        "check_install_dir_not_shared() { :; }  # stubbed: own tests in state_dir_guards\n"
        "in_place_host_setup\ninstall_linux_systemd_in_place\n",
        unit=str(unit),
        pre_unit_text="[Unit]\nDescription=old\n",
        systemctl_body='if [ "$1" = "is-active" ]; then exit 0; fi\nif [ "$1" = "is-enabled" ]; then exit 0; fi\n',
    )
    assert proc.returncode == 0, proc.stderr
    stop = log.find("systemctl stop tinyagentos-worker")
    restart = log.find("systemctl restart tinyagentos-worker")
    assert stop != -1 and restart != -1 and stop < restart, f"no stop->restart:\n{log}"


def test_unit_not_active_fails_loudly(tmp_path):
    """(6) The installer ends with `systemctl is-active` and fails loudly when the
    unit is not active. Round 1 swallowed the restart with `|| true` and never
    checked, so an inactive unit exited 0."""
    proc, log = _run(
        tmp_path,
        ["log", "warn", "die", "validate_incus_port", "record_incus_port",
         "install_linux_systemd_in_place"],
        "install_linux_systemd_in_place\n",
        systemctl_body='if [ "$1" = "is-active" ]; then exit 1; fi\n',
    )
    assert proc.returncode != 0, f"inactive unit exited 0:\n{proc.stdout}\n{log}"
    assert "not active" in (proc.stdout + proc.stderr).lower()


# --------------------------------------------------------------------------
# Item 7: a failed pairing tells the user to re-run the installer
# --------------------------------------------------------------------------

def test_pairing_timeout_exits_with_rerun_message(tmp_path):
    """(7) When the foreground pairing fails (timeout), the script prints the
    re-run guidance and exits non-zero. Round 1 let set -e abort with no guidance."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "stub.log"
    log.write_text("")
    (bindir / "sudo").write_text('#!/bin/bash\n[ "${1:-}" = "-n" ] && shift\nexec "$@"\n')
    (bindir / "sudo").chmod(0o755)
    # runuser fails like a 600 s pairing timeout would.
    _stub(bindir, "runuser", "exit 1")
    funcs = "\n".join(_extract_function(INSTALL_SCRIPT, n)
                      for n in ("log", "warn", "die", "pair_in_place"))
    script = f"""#!/usr/bin/env bash
set -euo pipefail
export STUB_LOG="{log}"
INSTALL_DIR="{tmp_path}/opt/tinyagentos"
WORKER_STATE_DIR="{tmp_path}/state"
CONTROLLER_URL="http://ctrl:6969"
WORKER_NAME="box-worker"
{funcs}
pair_in_place
"""
    wrapper = tmp_path / "pair.sh"
    wrapper.write_text(script)
    proc = subprocess.run(
        ["/usr/bin/env", "bash", str(wrapper)],
        env={"PATH": f"{bindir}:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(tmp_path)},
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode != 0, "failed pairing must exit non-zero"
    out = proc.stdout + proc.stderr
    assert "re-run install-worker.sh with the same settings to get a new PIN" in out, (
        f"no re-run guidance:\n{out}"
    )


# --------------------------------------------------------------------------
# Local review 12915: the state dir holds the worker signing key, so neither
# the dir nor anything the daemon writes may be group/world-readable.
# --------------------------------------------------------------------------

def test_state_dir_is_made_private_to_taos(tmp_path):
    """ensure_taos_user leaves the state dir mode 0700 (it is created by root
    with the default umask 0022, i.e. 0755)."""
    state = str(tmp_path / "state")
    proc, log = _run(
        tmp_path,
        ["log", "warn", "die", "ensure_taos_user"],
        "ensure_taos_user\n",
        getent_have_user=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert any(
        line.split() == ["chmod", "700", state] for line in log.splitlines()
    ), f"state dir not chmod 700:\n{log}"


def test_unit_sets_umask_0077(tmp_path):
    """The join-in-place unit runs the daemon with UMask=0077, so files it
    creates in the state dir are private to taos."""
    proc, _ = _run(
        tmp_path,
        ["log", "warn", "die", "validate_incus_port", "record_incus_port",
         "install_linux_systemd_in_place"],
        "install_linux_systemd_in_place\n",
    )
    assert proc.returncode == 0, proc.stderr
    unit = (tmp_path / "tinyagentos-worker.service").read_text()
    assert "UMask=0077" in unit.splitlines(), unit

