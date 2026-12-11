"""RED-FIRST tests for the installer ``--runtime lxc|docker`` flag (jaylfc/taOS#122).

Jay's decision 2026-12-09: "installer --runtime lxc|docker + capability-matrix
doc + clear capability error; LXC stays default". The container abstraction
already exists (``tinyagentos/containers/``), but ``scripts/install-server.sh``
had no ``--runtime`` flag and no capability matrix.

These tests exercise the installer-side runtime resolution through the shared
``_extract_func`` bash harness (the same pattern the Docker fallback tests use):
they pull the real ``resolve_container_runtime`` function out of
install-server.sh and run it against stubbed availability probes. They must FAIL
before the flag exists (the function is absent) and PASS after.

Command: ``nice -n 19 uv run pytest -q tests/test_install_server_runtime.py``
"""
from __future__ import annotations

import os
import subprocess

import pytest

from install_server_docker_harness import INSTALL_SCRIPT, _extract_func

# The availability probe the resolution function leans on. Stubbing it keeps the
# tests deterministic regardless of whether the CI host happens to have incus or
# docker installed: the test declares which runtimes are present.
_PREAMBLE = r"""
set -euo pipefail
log()  { printf '[log] %s\n' "$*" >&2; }
warn() { printf '[warn] %s\n' "$*" >&2; }
die()  { printf '[taos-install] FATAL: %s\n' "$*" >&2; exit 1; }

# runtime_available <name>: stub declares presence. AVAIL is a space-separated
# list of runtime names this host "has".
runtime_available() {
    case " ${AVAIL:-} " in
        *" $1 "*) return 0 ;;
        *)        return 1 ;;
    esac
}
"""


def _run_resolution(args: list[str], avail: str) -> subprocess.CompletedProcess:
    """Extract the real resolution function and run it with the given args.

    ``avail`` is the space-separated list of runtimes the stubbed host has
    (e.g. ``"lxc docker"`` or ``"docker"``). Returns the completed process so
    callers assert on stdout (the chosen runtime) and stderr/exit (the error).
    """
    func = _extract_func("resolve_container_runtime")
    script = "\n".join([
        _PREAMBLE,
        func,
        # Call the function with the test's args; echo the chosen runtime to
        # stdout so the test can assert on it. A die() exits non-zero first.
        "resolve_container_runtime \"$@\"",
    ])
    return subprocess.run(
        ["bash", "-c", script, "resolve_container_runtime", *args],
        capture_output=True,
        text=True,
        env={**os.environ, "AVAIL": avail},
        timeout=30,
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_runtime_flag_selects_backend_and_defaults_to_lxc():
    """The card's named test: --runtime docker selects docker, no flag defaults
    to lxc, and an unavailable runtime produces the clear capability error."""
    script_text = INSTALL_SCRIPT.read_text()
    assert "resolve_container_runtime() {" in script_text, (
        "install-server.sh has no resolve_container_runtime function; the "
        "--runtime lxc|docker flag (jaylfc/taOS#122) is not implemented yet"
    )

    # (1) --runtime docker selects the docker backend when docker is present.
    proc = _run_resolution(["--runtime", "docker"], avail="lxc docker")
    assert proc.returncode == 0, f"docker selection failed: {proc.stderr}"
    assert proc.stdout.strip().splitlines()[-1] == "docker", (
        f"--runtime docker did not select docker; got {proc.stdout!r}"
    )

    # (2) No flag defaults to lxc (LXC stays the default, verbatim).
    proc = _run_resolution([], avail="lxc docker")
    assert proc.returncode == 0, f"default selection failed: {proc.stderr}"
    assert proc.stdout.strip().splitlines()[-1] == "lxc", (
        f"no-flag run did not default to lxc; got {proc.stdout!r}"
    )

    # (3) An unavailable runtime produces the clear capability error.
    proc = _run_resolution(["--runtime", "docker"], avail="lxc")
    assert proc.returncode != 0, (
        "requesting docker on a host without docker must fail, not silently "
        f"fall through; stdout={proc.stdout!r}"
    )
    assert "docker" in proc.stderr.lower(), (
        f"capability error must name the unavailable runtime; stderr={proc.stderr!r}"
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_runtime_flag_rejects_unknown_value():
    """--runtime only accepts lxc|docker; anything else is a clear error."""
    script_text = INSTALL_SCRIPT.read_text()
    assert "resolve_container_runtime() {" in script_text, (
        "install-server.sh has no resolve_container_runtime function yet"
    )
    proc = _run_resolution(["--runtime", "podman"], avail="lxc docker podman")
    assert proc.returncode != 0, (
        f"--runtime podman is outside the lxc|docker contract and must be "
        f"rejected; stdout={proc.stdout!r}"
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_runtime_flag_equals_form_and_env_fallback():
    """--runtime=docker and TAOS_CONTAINER_RUNTIME both feed the resolution."""
    script_text = INSTALL_SCRIPT.read_text()
    assert "resolve_container_runtime() {" in script_text, (
        "install-server.sh has no resolve_container_runtime function yet"
    )
    # --runtime=docker (equals form)
    proc = _run_resolution(["--runtime=docker"], avail="lxc docker")
    assert proc.returncode == 0, f"--runtime=docker failed: {proc.stderr}"
    assert proc.stdout.strip().splitlines()[-1] == "docker"

    # TAOS_CONTAINER_RUNTIME env fallback (no flag)
    func = _extract_func("resolve_container_runtime")
    script = "\n".join([_PREAMBLE, func, "resolve_container_runtime"])
    proc = subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        env={**os.environ, "AVAIL": "lxc docker", "TAOS_CONTAINER_RUNTIME": "docker"},
        timeout=30,
    )
    assert proc.returncode == 0, f"env fallback failed: {proc.stderr}"
    assert proc.stdout.strip().splitlines()[-1] == "docker"