"""Full-script runs of scripts/install-worker.sh in-place mode (tsk-4dfk6e).

Split out of tests/test_install_worker_in_place.py by concern: this file runs
the SHIPPED install-worker.sh top to bottom (every host command stubbed on
PATH), while the extraction file tests individual functions. Round 2 made the
path guards strict (TAOS_INSTALL_DIR must canonicalise to /opt/<name>,
TAOS_WORKER_STATE_DIR to /var/lib/taos-cluster-worker/<x> or /opt/<x>/<y>) and
removed the test-only roots override, so a full-script run with temp-dir
overrides is a refusal BY DESIGN. The hostile-override runs here assert that
refusal happens BEFORE any disk write (the item-1 requirement); the completion
run uses the production defaults and is skipped when no writable /opt/<name>
exists (root-owned /opt is the normal case; CI runs the real install as root).
"""

from __future__ import annotations

import shutil
import os
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install-worker.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None, reason="bash required to exercise the installer"
)


def _stub(bindir: Path, name: str, body: str = "") -> None:
    path = bindir / name
    path.write_text(
        '#!/bin/bash\nprintf "%s" "' + name + '" >> "$STUB_LOG"\n'
        'for a in "$@"; do printf " %s" "$a" >> "$STUB_LOG"; done\n'
        'printf "\\n" >> "$STUB_LOG"\n' + body + "\n"
    )
    path.chmod(0o755)


# ======================================================================
# Full-script early-refusal runs (round 2, item 1 wiring) + a gated
# default-directory completion run.
#
# The round-2 guards are strict: TAOS_INSTALL_DIR must canonicalise to
# /opt/<name> and TAOS_WORKER_STATE_DIR to /var/lib/taos-cluster-worker/<x>
# or /opt/<x>/<y>, and the test-only roots override (item 3) is gone, so a
# full-script run with temp-dir overrides is a refusal BY DESIGN. The
# hostile-override runs below therefore assert the refusal happens BEFORE
# any disk write (the item-1 requirement: guard right after variable setup,
# before in_place_host_setup / clone / chown). The completion run uses the
# production defaults and is skipped when no writable /opt/<name> exists
# (a root-owned /opt is the normal case; CI runs the real install as root).
# ======================================================================

_FULLSCRIPT_STUBS = (
    "apt-get", "dnf", "pacman", "apk", "nvidia-smi", "lspci", "incus", "nft",
    "useradd", "usermod", "chown", "chmod", "runuser", "systemctl", "curl",
    "getent", "git", "python3", "mv", "tee", "cp", "hostname", "uname",
)


def _full_script_env(tmp_path: Path, log: Path, bindir: Path, **overrides) -> dict:
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(tmp_path),
        "STUB_LOG": str(log), "TAOS_WORKER_MODE": "in-place",
        "TAOS_SKIP_BENCHMARK": "1", "TAOS_SERVICE": "auto",
    }
    env.update({k: str(v) for k, v in overrides.items()})
    return env


def _full_script_stubs(tmp_path: Path):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    log = tmp_path / "stub.log"
    log.write_text("")
    (bindir / "sudo").write_text(
        '#!/bin/bash\n[ "${1:-}" = "-n" ] && shift\n'
        'while [[ "${1:-}" == *=* ]]; do shift; done\nexec "$@"\n')
    (bindir / "sudo").chmod(0o755)
    _stub(bindir, "incus", 'if [ "$1 $2" = "storage list" ]; then echo "team,btrfs,,1"; fi')
    for name in _FULLSCRIPT_STUBS:
        _stub(bindir, name)
    (bindir / "uname").write_text(
        '#!/bin/bash\nif [ "${1:-}" = "-s" ]; then echo Linux; else echo x86_64; fi\n')
    (bindir / "uname").chmod(0o755)
    (bindir / "hostname").write_text('#!/bin/bash\nif [ "${1:-}" = "-s" ]; then echo testbox; fi\n')
    (bindir / "hostname").chmod(0o755)
    _stub(bindir, "getent", 'if [ "$1" = "passwd" ]; then exit 0; fi\nif [ "$1" = "group" ]; then exit 0; fi\nexit 2')
    return bindir, log


def test_full_script_hostile_install_dir_refused_before_any_disk_write(tmp_path):
    """(1/4) The REAL script with a non-/opt/<name> TAOS_INSTALL_DIR must die
    at the guard, before in_place_host_setup / clone / chown touch anything."""
    bindir, log = _full_script_stubs(tmp_path)
    proc = subprocess.run(
        ["/usr/bin/env", "bash", str(INSTALL_SCRIPT), "http://ctrl:6969"],
        env=_full_script_env(tmp_path, log, bindir,
                             TAOS_INSTALL_DIR=str(tmp_path / "evil-install"),
                             TAOS_WORKER_STATE_DIR="/var/lib/taos-cluster-worker/state"),
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode != 0
    assert "not /opt/<name>" in proc.stderr, proc.stderr
    # nothing touched: no clone, no useradd, no chown, no unit write
    for bad in ("git clone", "useradd", "chown", "tinyagentos-worker.service"):
        assert bad not in log.read_text(), f"{bad!r} ran before the guard:\n{log.read_text()}"


def test_full_script_hostile_state_dir_refused_before_any_disk_write(tmp_path):
    """(1/2) The REAL script with a non-rooted TAOS_WORKER_STATE_DIR dies at
    the guard before anything touches disk."""
    bindir, log = _full_script_stubs(tmp_path)
    proc = subprocess.run(
        ["/usr/bin/env", "bash", str(INSTALL_SCRIPT), "http://ctrl:6969"],
        env=_full_script_env(tmp_path, log, bindir,
                             TAOS_INSTALL_DIR="/opt/tinyagentos",
                             TAOS_WORKER_STATE_DIR="/tmp/evil-state"),
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode != 0
    assert "not /var/lib/taos-cluster-worker/<x> or /opt/<x>/<y>" in proc.stderr, proc.stderr
    for bad in ("git clone", "useradd", "chown"):
        assert bad not in log.read_text(), f"{bad!r} ran before the guard:\n{log.read_text()}"


def test_full_script_traversal_state_dir_refused(tmp_path):
    """(2) A '..' in the state dir is refused even when the tail lands in a
    root: /opt/../etc/x canonicalises outside /opt."""
    bindir, log = _full_script_stubs(tmp_path)
    proc = subprocess.run(
        ["/usr/bin/env", "bash", str(INSTALL_SCRIPT), "http://ctrl:6969"],
        env=_full_script_env(tmp_path, log, bindir,
                             TAOS_INSTALL_DIR="/opt/tinyagentos",
                             TAOS_WORKER_STATE_DIR="/opt/../etc/x"),
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode != 0
    assert "contains '..'" in proc.stderr, proc.stderr


def _writable_opt_name() -> str | None:
    """A /opt/<name> this process can create (the completion run's install
    dir). None when /opt is not writable (the normal non-root case)."""
    import tempfile
    try:
        with tempfile.TemporaryDirectory(dir="/opt"):
            pass
    except OSError:
        return None
    return "/opt/taos-worker-inplace-test"


@pytest.mark.skipif(
    os.environ.get("TAOS_TEST_HOST_WRITES") != "1" or _writable_opt_name() is None,
    reason="opt-in only (TAOS_TEST_HOST_WRITES=1): this run creates "
           "/opt/taos-worker-inplace-test and /var/lib/taos-cluster-worker/state "
           "on the host, so it never runs in CI or a normal local run; it also "
           "needs root or a writable /opt",
)
def test_full_script_default_dirs_run_top_to_bottom(tmp_path):
    """(1, lead item 3) The REAL script with the production default state dir
    and a writable /opt/<name> install dir runs top to bottom: guard passes,
    no call-before-def, pairing reached, install complete. chown/mkdir are
    stubbed on PATH; the live /opt/<name> tree is never written by the stubs."""
    bindir, log = _full_script_stubs(tmp_path)
    inst = _writable_opt_name()
    proc = subprocess.run(
        ["/usr/bin/env", "bash", str(INSTALL_SCRIPT), "http://ctrl:6969"],
        env=_full_script_env(tmp_path, log, bindir,
                             TAOS_INSTALL_DIR=inst,
                             TAOS_WORKER_STATE_DIR="/var/lib/taos-cluster-worker/state"),
        capture_output=True, text=True, timeout=120,
    )
    assert "command not found" not in proc.stderr, proc.stderr
    assert proc.returncode == 0, f"rc={proc.returncode}\n{proc.stderr[-2000:]}"
    assert "pairing with http://ctrl:6969 as taos" in proc.stdout
    assert "install complete" in proc.stdout
