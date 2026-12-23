"""install-server.sh without a terminal, and while an older service rebuilds."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

TEXT = (Path(__file__).resolve().parents[1] / "scripts" / "install-server.sh").read_text()


def _function(name: str) -> str:
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", TEXT, re.M | re.S)
    assert m, f"{name}() not found in install-server.sh"
    return m.group(0)


def _bash(script: str, *, cwd: Path, path: Path | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "TAOS_PORT": "7001"}
    if path:
        env["PATH"] = f"{path}:{env['PATH']}"
    return subprocess.run(["bash", str(script)], env=env, cwd=cwd, capture_output=True, text=True, timeout=30)


def _stub(directory: Path, name: str, body: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(f"#!/bin/sh\n{body}\n")
    (directory / name).chmod(0o755)


def test_the_installer_goes_on_without_a_terminal_where_sh_is_bash(tmp_path: Path) -> None:
    """Fedora and Arch link sh to bash, which then runs in POSIX mode. There a
    failed redirection on ``:`` ends the shell, so an unattended install stopped
    at the desktop question without a message."""
    gate = TEXT[TEXT.index('if [ -z "${BASH_VERSION:-}" ]; then'):]
    gate = gate[: gate.index("\nset -euo pipefail\n") + len("\nset -euo pipefail\n")]
    script = tmp_path / "i.sh"
    script.write_text(
        gate + "log() { echo \"$*\"; }\nwarn() { echo \"$*\"; }\n"
        + _function("resolve_desktop_mode") + "unset TAOS_DESKTOP\nresolve_desktop_mode\necho went-on\n"
    )
    out = subprocess.run(
        ["bash", "--posix"], stdin=script.open(), capture_output=True, text=True,
        timeout=30, start_new_session=True, check=False,
    )
    assert "went-on" in out.stdout, (out.returncode, out.stdout, out.stderr)
    assert "local desktop: headless" in out.stdout


def test_the_desktop_build_uses_the_released_lock_file(tmp_path: Path) -> None:
    """A still-running older service can rebuild the desktop during the update
    and write its own lock file over the released one. npm then refuses."""
    desktop = tmp_path / "app" / "desktop"
    desktop.mkdir(parents=True)
    lock = desktop / "package-lock.json"
    lock.write_text("released\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(tmp_path / "app")]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
        subprocess.run([*git, *args], check=True)
    lock.write_text("written by the old service\n")
    _stub(tmp_path / "bin", "npm", "cat package-lock.json")
    start = TEXT.index("        _spa_deps_ok=1\n")
    end = TEXT.index("npm ci --silent); then\n", start) + len("npm ci --silent); then\n")
    script = tmp_path / "i.sh"
    script.write_text(
        f"set -euo pipefail\nINSTALL_DIR='{tmp_path}/app'\nwarn() {{ echo \"$*\"; }}\n_spa_deps_lock() {{ :; }}\n"
        "_git_ro() { git -C \"$INSTALL_DIR\" \"$@\"; }\n" + TEXT[start:end] + "echo failed; fi\n"
    )
    out = _bash(script, cwd=tmp_path, path=tmp_path / "bin")
    assert out.stdout == "released\n", (out.stdout, out.stderr)


def test_the_qmd_install_is_tried_again_after_a_dropped_connection(tmp_path: Path) -> None:
    """One lost connection to the npm registry used to end the whole install."""
    root = tmp_path / "npm"
    left_over = root / "lib" / "node_modules" / "@jaylfc" / "qmd"
    left_over.mkdir(parents=True)
    # npm fails while the folder of the earlier attempt is there, and once more after that.
    _stub(
        tmp_path / "bin", "npm",
        f'case "$1" in config) echo "{root}"; exit;; esac\n'
        f'echo try >> "{tmp_path}/tries"\n[ -e "{left_over}" ] && {{ echo ENOENT; exit 1; }}\n'
        f'[ "$(wc -l < "{tmp_path}/tries")" -ge 2 ] && exit 0\nmkdir -p "{left_over}"; echo ECONNRESET; exit 1',
    )
    _stub(tmp_path / "bin", "sudo", 'exec env "$@"')
    _stub(tmp_path / "bin", "sleep", ":")
    start = TEXT.index('            npm_prefix=$(npm config get prefix')
    end = TEXT.index('                if grep -q "TAR_ENTRY_ERROR"', start)
    script = tmp_path / "i.sh"
    script.write_text(
        "set -euo pipefail\nlog() { :; }\nwarn() { :; }\n"
        # a qmd on the developer's machine must not count as installed
        'command() { [ "$*" = "-v qmd" ] && return 1; builtin command "$@"; }\n' + _function("retry")
        + TEXT[start:end] + "echo gave-up; fi\n"
    )
    out = _bash(script, cwd=tmp_path, path=tmp_path / "bin")
    assert (out.returncode, out.stdout) == (0, ""), (out.stdout, out.stderr)
    assert (tmp_path / "tries").read_text() == "try\ntry\n"


def test_alpine_uses_its_own_onnxruntime(tmp_path: Path) -> None:
    """PyPI has no onnxruntime for Alpine. The version pinned for the other
    systems made pip refuse the whole install there."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "install-constraints.txt").write_text("numpy==2.4.6\nonnxruntime==1.26.0\nzipp==3.23.0\n")
    _stub(
        tmp_path / ".venv" / "bin", "pip",
        'while [ $# -gt 0 ]; do [ "$1" = -c ] && cp "$2" used; shift; done',
    )
    script = tmp_path / "i.sh"
    functions = _function("_install_controller_deps")
    if "_controller_constraints() {" in TEXT:
        functions = _function("_controller_constraints") + functions
    run = "set -euo pipefail\n_taos_extras=\n" + functions + "_install_controller_deps\n"
    # an apk on an Alpine developer machine must not count for the other systems
    script.write_text('command() { [ "$*" = "-v apk" ] && return 1; builtin command "$@"; }\n' + run)

    other = _bash(script, cwd=tmp_path)
    assert other.returncode == 0, other.stderr
    assert "onnxruntime==1.26.0" in (tmp_path / "used").read_text()

    _stub(tmp_path / "bin", "apk", ":")
    script.write_text(run)
    alpine = _bash(script, cwd=tmp_path, path=tmp_path / "bin")
    assert alpine.returncode == 0, alpine.stderr
    assert (tmp_path / "used").read_text() == "numpy==2.4.6\nzipp==3.23.0\n"
