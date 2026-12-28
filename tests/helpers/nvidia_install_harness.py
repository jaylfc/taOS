"""Shared harness for the NVIDIA driver install tests (tsk-l2zvka).

Extracts shell functions from ``scripts/install-worker.sh`` and runs them with
every host command stubbed on a clean PATH (see ``_stubs``). Used by
``tests/test_install_worker_nvidia.py`` and
``tests/test_install_worker_nvidia_sources.py``.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install-worker.sh"


DEBIAN_OS_RELEASE = 'ID=debian\nVERSION_ID="12"\nPRETTY_NAME="Debian GNU/Linux 12"\n'
FEDORA_OS_RELEASE = 'ID=fedora\nVERSION_ID="41"\nPRETTY_NAME="Fedora Linux 41"\n'
CANDIDATE_VERSION = "550.127.05"
KERNEL_RELEASE = "6.1.0-27-amd64"

APT_CACHE_POLICY = f"""nvidia-driver:
  Installed: (none)
  Candidate: {CANDIDATE_VERSION}
  Version table:
     {CANDIDATE_VERSION} 500
        500 http://deb.debian.org/debian bookworm/main amd64 Packages
"""

# The production functions install_nvidia_driver_debian leans on. Extracted
# together so the tests exercise the shipped code, not a copy of it.
INSTALL_FUNCS = [
    "_os_release_value",
    "_os_release_is_debian",
    "_line_has_word",
    "_ensure_components_in_deb822",
    "_ensure_components_in_sources_list",
    "_ensure_nvidia_apt_components",
    "_advise_nvidia_driver_unloaded",
    "_secure_boot_state",
    "install_nvidia_driver_debian",
]


def _extract_function(script: Path, name: str) -> str:
    """Extract a production shell function: from its ``name() {`` header to the
    first column-0 closing brace.

    Line-based rather than brace-counting: the shipped functions contain awk
    programs and heredocs whose braces would defeat a naive counter, and every
    top-level function in install-worker.sh closes with ``}`` at column 0.
    """
    text = script.read_text()
    match = re.search(rf"^{re.escape(name)}\(\)\s*\{{", text, re.MULTILINE)
    assert match, f"{name}() not found in {script} (tsk-l2zvka not implemented yet?)"
    lines = text[match.start():].splitlines(keepends=True)
    out = [lines[0]]
    for line in lines[1:]:
        out.append(line)
        if line.rstrip("\n") == "}":
            return "".join(out)
    raise AssertionError(f"could not find the closing brace of {name}()")


def _stub(bindir: Path, name: str, body: str = "") -> None:
    path = bindir / name
    path.write_text(
        '#!/bin/bash\nprintf "%s" "' + name + '" >> "$STUB_LOG"\n'
        'for a in "$@"; do printf " %s" "$a" >> "$STUB_LOG"; done\n'
        'printf "\\n" >> "$STUB_LOG"\n' + body + "\n"
    )
    path.chmod(0o755)


CORE_TOOLS = (
    "bash", "sed", "grep", "head", "tail", "cp", "mktemp", "cat", "rm", "mkdir",
    "dirname", "date", "id", "mv", "ln", "tr", "wc", "sort", "uniq", "cut",
    "awk", "find", "ls", "stat", "env", "tee", "od",
)


def _stubs(tmp_path: Path, *, sb_state: str | None = "SecureBoot disabled",
           pms: tuple[str, ...] = ("apt-get",)) -> tuple[Path, Path]:
    """A PATH bin dir whose commands log every invocation to STUB_LOG.

    The dir is a CLEAN PATH: it symlinks only the core utilities the extracted
    functions need (sed/grep/cp/...), so a package manager that is not stubbed
    is genuinely absent from PATH. That is what makes the Fedora case honest:
    with ``pms=("dnf",)`` there is no apt-get on PATH at all, so the shared
    advice helper takes the dnf branch exactly as it would on a Fedora host
    (the test host itself is Debian-based and has a real /usr/bin/apt-get).

    ``pms`` is the set of package-manager commands that exist on the simulated
    host (default: apt-get, i.e. Debian/Ubuntu). ``sb_state=None`` leaves
    mokutil off PATH (it is not installed on every Debian host).
    """
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    log = tmp_path / "stub.log"
    log.write_text("")
    # Clean PATH: symlink the core utilities (no package managers), so an
    # unstubbed pm is truly absent.
    for tool in CORE_TOOLS:
        real = shutil.which(tool)
        if real:
            link = bindir / tool
            if not link.exists():
                link.symlink_to(real)
    # sudo: drop a leading -n and any KEY=value env assignments, log, exec.
    (bindir / "sudo").write_text(
        '#!/bin/bash\nprintf "sudo" >> "$STUB_LOG"\n'
        '[ "${1:-}" = "-n" ] && shift\n'
        'while [[ "${1:-}" == *=* && "${1:-}" != -* ]]; do shift; done\n'
        'for a in "$@"; do printf " %s" "$a" >> "$STUB_LOG"; done\n'
        'printf "\\n" >> "$STUB_LOG"\n'
        'exec "$@"\n'
    )
    (bindir / "sudo").chmod(0o755)
    _stub(bindir, "uname", f'if [ "${{1:-}}" = "-r" ]; then echo {KERNEL_RELEASE}; '
                     f'else echo x86_64; fi\n')
    _stub(bindir, "hostname", 'if [ "${1:-}" = "-s" ]; then echo testbox; fi\n')
    if sb_state is not None:
        _stub(bindir, "mokutil", f'echo "{sb_state}"\n')
    # Like a fresh host: no candidate until "apt-get update" has run.
    _stub(bindir, "apt-cache",
          'if grep -q "^apt-get update" "$STUB_LOG"; then cat <<\'EOF\'\n'
          + APT_CACHE_POLICY + 'EOF\nelse printf "nvidia-driver:\\n  Candidate: (none)\\n"; fi\n')
    for pm in pms:
        _stub(bindir, pm)
    _stub(bindir, "systemctl")
    _stub(bindir, "sleep")
    return bindir, log


def _run(
    tmp_path: Path,
    *,
    funcs: list[str] | None = None,
    call: str = "install_nvidia_driver_debian",
    os_release: str = DEBIAN_OS_RELEASE,
    sources_deb822: str | None = None,
    sources_list: str | None = None,
    sb_state: str | None = "SecureBoot disabled",
    pms: tuple[str, ...] = ("apt-get",),
    env: dict[str, str] | None = None,
    as_root: bool = False,
    licence_log: Path | None = None,
    efi_dir: Path | None = None,
) -> subprocess.CompletedProcess:
    bindir, log = _stubs(tmp_path, sb_state=sb_state, pms=pms)
    # The simulated identity never depends on who runs pytest.
    uid, name = ("0", "root") if as_root else ("1000", "tester")
    (bindir / "id").unlink()
    (bindir / "id").write_text(f'#!/bin/bash\n[ "${{1:-}}" = "-u" ] && echo {uid} || echo {name}\n')
    (bindir / "id").chmod(0o755)
    osr = tmp_path / "os-release"
    osr.write_text(os_release)
    lic = licence_log or tmp_path / "licences.jsonl"
    funcs = funcs or INSTALL_FUNCS
    seen: dict[str, str] = {}
    for n in funcs:
        seen[n] = _extract_function(INSTALL_SCRIPT, n)
    functions = "\n".join(seen.values())
    body = (
        "log() { printf '%s\\n' \"$*\"; }\n"
        "warn() { printf '%s\\n' \"$*\" >&2; }\n"
        f"TAOS_OS_RELEASE={shlex.quote(str(osr))}\n"
        f"TAOS_LICENCE_LOG={shlex.quote(str(lic))}\n"
        f"TAOS_SOURCES_DEB822={shlex.quote(str(sources_deb822 or tmp_path / 'debian.sources'))}\n"
        f"TAOS_SOURCES_LIST={shlex.quote(str(sources_list or tmp_path / 'sources.list'))}\n"
        f"TAOS_EFI_DIR={shlex.quote(str(efi_dir or tmp_path / 'no-efi'))}\n"
        + functions
        + f"\n{call}\n"
        + 'printf "RC=%s\\n" "$?"\n'
        + 'printf "PENDING=%s\\n" "${TAOS_NVIDIA_REBOOT_PENDING:-0}"\n'
        + 'printf "INSTALLED=%s\\n" "${TAOS_NVIDIA_DRIVER_INSTALLED:-0}"\n'
    )
    wrapper = tmp_path / "wrapper.sh"
    wrapper.write_text("#!/usr/bin/env bash\n" + body)
    wrapper.chmod(0o755)
    child_env = {
        "PATH": str(bindir),
        "LANG": "C.UTF-8",
        "HOME": str(tmp_path),
        "STUB_LOG": str(log),
    }
    if env:
        child_env.update(env)
    return subprocess.run(
        ["/usr/bin/env", "bash", str(wrapper)],
        env=child_env, capture_output=True, text=True, timeout=120,
    )


def _licence_lines(tmp_path: Path) -> list[dict]:
    f = tmp_path / "licences.jsonl"
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text().splitlines() if line.strip()]


# --- (a) Secure Boot enabled: refuse, no install ---------------------------
