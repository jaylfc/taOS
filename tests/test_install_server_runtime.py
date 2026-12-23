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


# The resolver reads earlier pins from the host; these tests give it none.
_NO_EARLIER_INSTALL = "runtime_pin_files() { :; }\nread_persisted_runtime_pin() { :; }"
_PREAMBLE += _NO_EARLIER_INSTALL + "\n"


def _env(**extra: str) -> dict:
    """The test process's env without any ambient runtime pin."""
    env = {k: v for k, v in os.environ.items() if k != "TAOS_CONTAINER_RUNTIME"}
    return {**env, **extra}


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
        env=_env(AVAIL=avail),
        timeout=30,
    )


def _run_verify(runtime: str, avail: str, pinned: bool = True) -> subprocess.CompletedProcess:
    """Extract the real verify function and run it for the given runtime.

    ``runtime`` is the resolved runtime name (lxc|docker) the verify step probes;
    ``avail`` is the space-separated list of runtimes the stubbed host has.
    ``pinned`` mirrors RUNTIME_PINNED: True = the user explicitly pinned the
    runtime (verify dies when absent); False = default (verify warns and
    continues when absent).
    """
    func = _extract_func("verify_container_runtime_available")
    script = "\n".join([
        _PREAMBLE,
        func,
        f"RESOLVED_CONTAINER_RUNTIME={runtime}",
        f"RUNTIME_PINNED={1 if pinned else 0}",
        "verify_container_runtime_available",
    ])
    return subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        env=_env(AVAIL=avail),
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

    # (3) An unavailable runtime produces the clear capability error. The
    # capability check lives in verify_container_runtime_available (AFTER the
    # install attempt), NOT in resolve -- resolve validates the name only so a
    # fresh host with no flag can still get incus installed.
    proc = _run_verify("docker", avail="lxc")
    assert proc.returncode != 0, (
        "requesting docker on a host without docker must fail the post-install "
        f"verify, not silently fall through; stdout={proc.stdout!r}"
    )
    assert "docker" in proc.stderr.lower(), (
        f"capability error must name the unavailable runtime; stderr={proc.stderr!r}"
    )
    # And resolve itself accepts the name without capability-checking.
    proc = _run_resolution(["--runtime", "docker"], avail="lxc")
    assert proc.returncode == 0, (
        "resolve must validate the name only (capability is checked post-install); "
        f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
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
        env=_env(AVAIL="lxc docker", TAOS_CONTAINER_RUNTIME="docker"),
        timeout=30,
    )
    assert proc.returncode == 0, f"env fallback failed: {proc.stderr}"
    assert proc.stdout.strip().splitlines()[-1] == "docker"


# --- fresh-host ordering tests ------------------------------------------
#
# The resolution function must NOT capability-check: on a fresh host with no
# flag the default is lxc, but incus is not installed YET (ensure_container_
# runtime installs it). A capability check up front would die on every fresh
# install. The capability check belongs AFTER the install attempt, in a separate
# verify step. These tests pin that ordering with a fresh-host simulation that
# follows the test_install_server_incus_pkg.py harness pattern: stub the package
# manager so `install` creates the runtime binary, run with a controlled PATH
# that has NO incus/docker, and assert the flow succeeds with lxc.

import shutil
from pathlib import Path


def _fresh_host_flow(args: list[str], pm: str, provide: str) -> subprocess.CompletedProcess:
    """Simulate a fresh host: controlled PATH with no incus/docker, the package
    manager stubbed so `install` creates the ``provide`` runtime binary, and the
    real resolve + ensure + verify functions extracted from install-server.sh.

    ``args`` are passed to resolve_container_runtime (e.g. [] for no flag).
    ``pm`` is the package manager to stub (apt-get / apk / pacman / dnf).
    ``provide`` is the runtime binary the stubbed install creates (incus/docker).
    """
    tmp = Path(os.environ.get("PYTEST_TMPDIR", "/tmp")) / f"fresh-{provide}-{pm}"
    tmp.mkdir(parents=True, exist_ok=True)
    b = tmp / "bin"
    b.mkdir(exist_ok=True)
    # Symlink the basic tools the installer functions need, but NOT incus/docker.
    for tool in ["grep", "sed", "head", "awk", "cat", "mktemp", "mv", "rm", "tr",
                 "chmod", "bash", "sh", "env", "mkdir", "rmdir", "uname", "dpkg"]:
        p = shutil.which(tool)
        if p:
            link = b / tool
            if not link.exists():
                os.symlink(p, link)

    # The stubbed package manager: `install`/`add`/`-S` creates the runtime binary
    # on PATH (so the post-install verify step finds it); probes return a candidate.
    make_rt = (
        f"echo '#!/bin/sh' > {b}/{provide} && "
        f"echo 'exit 0' >> {b}/{provide} && "
        f"chmod +x {b}/{provide}"
    )
    def stub(name, body):
        (b / name).write_text(f'#!/bin/sh\n{body}\n')
        (b / name).chmod(0o755)

    stub("sudo", 'eval "$*"')
    if pm == "apt-get":
        stub("apt-get", f'case "$*" in *install*) {make_rt} ;; esac')
        stub("apt-cache", 'echo "incus-base | 6.0 | http://deb"')
    elif pm == "apk":
        stub("apk", f'case "$1" in search) echo "incus-7.0.1-r1" ;; add) {make_rt} ;; esac')
    elif pm == "pacman":
        stub("pacman", f'case "$1" in -Si) exit 0 ;; -S) {make_rt} ;; esac')
    elif pm == "dnf":
        stub("dnf", make_rt)

    text = INSTALL_SCRIPT.read_text()
    parts = []
    for fn in ["runtime_available", "resolve_container_runtime", "verify_container_runtime_available",
               "_start_incusd", "ensure_container_runtime", "_install_docker_engine_as_runtime"]:
        if f"{fn}() {{" not in text:
            continue
        parts.append(_extract_func(fn))
    script = "\n".join([
        "set -uo pipefail",
        'log(){ echo "[log] $*"; }',
        'warn(){ echo "[warn] $*" >&2; }',
        'die(){ echo "[taos-install] FATAL: $*" >&2; exit 1; }',
        "_incus_storage_init(){ :; }",
        "os_name=Linux",
        "COW_FS_TYPE=ext4",
        "APT_RETRY=(-o Acquire::Retries=3)",
        _NO_EARLIER_INSTALL,
        *parts,
        'resolve_container_runtime "$@" || exit $?',
        'ensure_container_runtime || echo "ENSURE_WARNED"',
        'verify_container_runtime_available || exit $?',
        'echo "RESOLVED=$RESOLVED_CONTAINER_RUNTIME"',
    ])
    w = tmp / "flow.sh"
    w.write_text(script)
    return subprocess.run(
        ["bash", str(w), *args],
        env={"PATH": str(b), "HOME": str(tmp)},
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_fresh_host_no_flag_succeeds_with_lxc(tmp_path):
    """RED: a fresh host (no incus, no docker on PATH) with NO
    flag must SUCCEED with lxc -- the install step provides incus, and the
    capability check must run AFTER it, not before."""
    # Point the harness at this test's tmp_path
    os.environ["PYTEST_TMPDIR"] = str(tmp_path)
    proc = _fresh_host_flow([], pm="apt-get", provide="incus")
    assert proc.returncode == 0, (
        "fresh host with no flag must succeed (lxc); the capability check must "
        f"not die before the install step. stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
    assert "RESOLVED=lxc" in proc.stdout, (
        f"fresh host with no flag must resolve lxc; got {proc.stdout!r}"
    )
    # The install step actually ran and provided incus (bin/incus exists).
    assert (tmp_path / "fresh-incus-apt-get" / "bin" / "incus").exists(), (
        f"the install step must have created bin/incus; stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_fresh_host_runtime_docker_installs_docker(tmp_path):
    """--runtime docker on a fresh host installs docker (not incus) and the
    post-install capability check passes."""
    os.environ["PYTEST_TMPDIR"] = str(tmp_path)
    proc = _fresh_host_flow(["--runtime", "docker"], pm="apt-get", provide="docker")
    assert proc.returncode == 0, (
        f"--runtime docker on a fresh host must install docker and succeed; "
        f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
    assert "RESOLVED=docker" in proc.stdout, (
        f"--runtime docker must resolve docker; got {proc.stdout!r}"
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
def test_fresh_host_runtime_absent_after_install_dies_clearly(tmp_path):
    """If the chosen runtime is STILL absent after the install attempt, the
    verify step dies with a clear capability error naming the runtime."""
    os.environ["PYTEST_TMPDIR"] = str(tmp_path)
    # apt-get stub that does NOT provide the runtime (install is a no-op).
    tmp = Path(os.environ["PYTEST_TMPDIR"]) / "fresh-absent"
    # Re-run with a stub whose install provides nothing: emulate by using a
    # provide name that never gets created -> pass an empty provide via a custom
    # flow. Simplest: build the script inline with a no-op install stub.
    b = tmp / "bin"
    b.mkdir(parents=True, exist_ok=True)
    for tool in ["grep", "sed", "head", "awk", "cat", "mktemp", "mv", "rm", "tr",
                 "chmod", "bash", "sh", "env", "mkdir", "rmdir", "uname", "dpkg"]:
        p = shutil.which(tool)
        if p:
            link = b / tool
            if not link.exists():
                os.symlink(p, link)
    (b / "sudo").write_text('#!/bin/sh\neval "$*"\n')
    (b / "sudo").chmod(0o755)
    # apt-get install is a no-op (provides nothing)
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
        "os_name=Linux",
        "COW_FS_TYPE=ext4",
        "APT_RETRY=(-o Acquire::Retries=3)",
        _NO_EARLIER_INSTALL,
        *parts,
        'resolve_container_runtime "$@" || exit $?',
        'ensure_container_runtime || echo "ENSURE_WARNED"',
        'verify_container_runtime_available || exit $?',
        'echo "RESOLVED=$RESOLVED_CONTAINER_RUNTIME"',
    ])
    w = tmp / "flow.sh"
    w.write_text(script)
    proc = subprocess.run(
        ["bash", str(w), "--runtime", "docker"],
        env={"PATH": str(b), "HOME": str(tmp)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode != 0, (
        "a runtime still absent after the install attempt must die; "
        f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
    assert "docker" in proc.stderr.lower(), (
        f"the capability error must name the unavailable runtime; stderr={proc.stderr!r}"
    )


@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
@pytest.mark.parametrize("apt_leaves_docker,repo_works,asked,installed", [
    (False, True, True, True),    # no docker.io package: Docker's own repo provides it
    (True, True, False, True),    # apt reported an error but docker is there: left alone
    (False, False, True, False),  # neither works: the caller's check then stops the install
])
def test_docker_pin_falls_back_to_the_official_repo(
    tmp_path, apt_leaves_docker, repo_works, asked, installed,
):
    b = tmp_path / "bin"
    b.mkdir()
    put = f"printf '#!/bin/sh\\n' > {b}/docker; /bin/chmod +x {b}/docker"
    for name, body in {
        "sudo": 'eval "$*"',
        "apt-get": (put if apt_leaves_docker else ":") + "\nexit 100",
    }.items():
        (b / name).write_text(f"#!/bin/sh\n{body}\n")
        (b / name).chmod(0o755)
    script = "\n".join([
        "set -uo pipefail",
        "log(){ :; }",
        "warn(){ :; }",
        "APT_RETRY=(-o Acquire::Retries=3)",
        f"_apt_install_docker_official_repo(){{ echo ASKED; {put if repo_works else 'return 1'}; }}",
        _extract_func("_install_docker_engine_as_runtime"),
        "_install_docker_engine_as_runtime",
        "command -v docker >/dev/null && echo DOCKER",
        "true",
    ])
    proc = subprocess.run(
        [shutil.which("bash"), "-c", script], env={"PATH": str(b)},
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.split() == ["ASKED"] * asked + ["DOCKER"] * installed
