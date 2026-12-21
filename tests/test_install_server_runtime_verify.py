"""Pin-vs-default semantics of the installer's post-install runtime check."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from install_server_docker_harness import INSTALL_SCRIPT, _extract_func
from test_install_server_runtime import _NO_EARLIER_INSTALL


# --- pin-vs-default verify semantics (lead msg 10590) ----------------------
#
# verify_container_runtime_available must die ONLY when the runtime was
# EXPLICITLY pinned (--runtime flag or TAOS_CONTAINER_RUNTIME set by the user).
# With no pin (default lxc), a runtime still absent after install must WARN and
# CONTINUE, exactly like the pre-flag behaviour. Darwin skips verify entirely
# (Apple Containerization, no incus) so a Mac install never breaks.
#
# These tests pin that rule. They build an inline flow (the same shape the
# fresh-host tests use) with controllable os_name, pin, and env.

def _inline_flow(args: list[str], os_name: str = "Linux", env_extra: dict | None = None) -> subprocess.CompletedProcess:
    """Build and run an inline resolve -> ensure -> verify flow.

    ``os_name`` controls the Darwin skip (uname is stubbed to echo it).
    ``env_extra`` layers extra env (e.g. TAOS_CONTAINER_RUNTIME for the env-pin
    case). ``args`` are passed to resolve_container_runtime (e.g. ["--runtime",
    "docker"] to pin, [] for the default).
    """
    tmp = Path(os.environ.get("PYTEST_TMPDIR", "/tmp")) / f"inline-{os_name}-{abs(hash(tuple(args))) % 99999}"
    tmp.mkdir(parents=True, exist_ok=True)
    b = tmp / "bin"
    b.mkdir(exist_ok=True)
    for tool in ["grep", "sed", "head", "awk", "cat", "mktemp", "mv", "rm", "tr",
                 "chmod", "bash", "sh", "env", "mkdir", "rmdir", "dpkg"]:
        pth = shutil.which(tool)
        if pth:
            link = b / tool
            if not link.exists():
                os.symlink(pth, link)
    # Stub uname to echo the requested os_name (Darwin skip path).
    (b / "uname").write_text(f'#!/bin/sh\necho "{os_name}"\n')
    (b / "uname").chmod(0o755)
    (b / "sudo").write_text('#!/bin/sh\neval "$*"\n')
    (b / "sudo").chmod(0o755)
    # apt-get install is a no-op (provides nothing) so the runtime stays absent.
    (b / "apt-get").write_text('#!/bin/sh\nexit 0\n')
    (b / "apt-get").chmod(0o755)
    (b / "apt-cache").write_text('#!/bin/sh\necho "incus-base | 6.0 | http://deb"\n')
    (b / "apt-cache").chmod(0o755)

    text = INSTALL_SCRIPT.read_text()
    parts = []
    for fn in ["runtime_available", "resolve_container_runtime", "verify_container_runtime_available",
               "_start_incusd", "ensure_container_runtime", "_install_docker_engine_as_runtime"]:
        if f"{fn}() {{" in text:
            parts.append(_extract_func(fn))
    script = "\n".join([
        "set -uo pipefail",
        'log(){ echo "[log] $*"; }',
        'warn(){ echo "[warn] $*" >&2; }',
        'die(){ echo "[taos-install] FATAL: $*" >&2; exit 1; }',
        "_incus_storage_init(){ :; }",
        f"os_name={os_name}",
        "COW_FS_TYPE=ext4",
        "APT_RETRY=(-o Acquire::Retries=3)",
        _NO_EARLIER_INSTALL,
        *parts,
        'resolve_container_runtime "$@" || exit $?',
        'ensure_container_runtime || echo "ENSURE_WARNED"',
        'verify_container_runtime_available || echo "VERIFY_WARNED"',
        'echo "RESOLVED=$RESOLVED_CONTAINER_RUNTIME"',
    ])
    w = tmp / "flow.sh"
    w.write_text(script)
    env = {"PATH": str(b), "HOME": str(tmp)}
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        ["bash", str(w), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_no_flag_runtime_absent_after_install_warns_and_continues(tmp_path):
    """Lead msg 10590: with NO pin (default lxc) and the runtime still absent
    after install, the install must CONTINUE with a warning -- NOT die. The
    pre-flag behaviour (warn and continue on hosts where container setup is
    optional) must be preserved for the default."""
    os.environ["PYTEST_TMPDIR"] = str(tmp_path)
    proc = _inline_flow([], os_name="Linux")
    assert proc.returncode == 0, (
        "no-flag + runtime absent after install must CONTINUE with a warning, "
        f"not die (default is optional). stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
    assert "RESOLVED=lxc" in proc.stdout, (
        f"the flow must still resolve and report lxc; got {proc.stdout!r}"
    )
    # A warning about the unavailable runtime is expected (not a fatal die).
    combined = (proc.stdout + proc.stderr).lower()
    assert "warn" in combined or "unavailable" in combined, (
        f"expected a warning about the unavailable runtime; stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_pinned_runtime_absent_after_install_dies_clearly(tmp_path):
    """Lead msg 10590: with an EXPLICIT pin (--runtime docker) and the runtime
    still absent after install, the verify step dies with a clear capability
    error naming the runtime."""
    os.environ["PYTEST_TMPDIR"] = str(tmp_path)
    proc = _inline_flow(["--runtime", "docker"], os_name="Linux")
    assert proc.returncode != 0, (
        "pinned + runtime absent after install must die clearly; "
        f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
    assert "docker" in proc.stderr.lower(), (
        f"the capability error must name the unavailable runtime; stderr={proc.stderr!r}"
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_darwin_no_flag_continues(tmp_path):
    """Lead msg 10590: on Darwin (macOS) with no flag, verify is skipped
    entirely (Apple Containerization, no incus) so a Mac install never breaks --
    the flow continues even though incus is absent."""
    os.environ["PYTEST_TMPDIR"] = str(tmp_path)
    proc = _inline_flow([], os_name="Darwin")
    assert proc.returncode == 0, (
        "Darwin + no flag must CONTINUE (verify skipped); "
        f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
    assert "RESOLVED=lxc" in proc.stdout, (
        f"Darwin must still resolve and report lxc; got {proc.stdout!r}"
    )
