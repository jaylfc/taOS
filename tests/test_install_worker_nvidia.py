"""NVIDIA driver install for Debian workers (tsk-l2zvka).

``scripts/install-worker.sh`` used to only PRINT advice when an NVIDIA card sat
on the PCIe bus with the module unloaded. The owner's rule: the installer itself
detects the card, installs the proprietary driver, records the licence
acceptance, and reboots only when allowed. This file exercises the shipped
``install_nvidia_driver_debian`` (and its end-of-install restart helper) with the
extract-function + stub-binaries technique of ``tests/test_install_worker_macos.py``.

Every host interaction goes through a variable the function reads or a command
stubbed on PATH, so nothing here touches a real /etc, /var, /proc or /dev path
(and the tests stay valid on a host that already has the NVIDIA driver loaded).

RED-FIRST: these tests are written before the script change; at the base the
function does not exist, so extraction fails and the cases fail.
"""

from __future__ import annotations

import json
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
    "awk", "find", "ls", "stat", "env", "tee",
)


def _stubs(tmp_path: Path, *, sb_state: str = "SecureBoot disabled",
           pms: tuple[str, ...] = ("apt-get",)) -> tuple[Path, Path]:
    """A PATH bin dir whose commands log every invocation to STUB_LOG.

    The dir is a CLEAN PATH: it symlinks only the core utilities the extracted
    functions need (sed/grep/cp/...), so a package manager that is not stubbed
    is genuinely absent from PATH. That is what makes the Fedora case honest:
    with ``pms=("dnf",)`` there is no apt-get on PATH at all, so the shared
    advice helper takes the dnf branch exactly as it would on a Fedora host
    (the test host itself is Debian-based and has a real /usr/bin/apt-get).

    ``pms`` is the set of package-manager commands that exist on the simulated
    host (default: apt-get, i.e. Debian/Ubuntu).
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
    sb_state: str = "SecureBoot disabled",
    pms: tuple[str, ...] = ("apt-get",),
    env: dict[str, str] | None = None,
    as_root: bool = False,
    licence_log: Path | None = None,
) -> subprocess.CompletedProcess:
    bindir, log = _stubs(tmp_path, sb_state=sb_state, pms=pms)
    if as_root:
        (bindir / "id").unlink()
        (bindir / "id").write_text('#!/bin/bash\n[ "${1:-}" = "-u" ] && echo 0 || echo root\n')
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
        f"TAOS_OS_RELEASE={osr}\n"
        f"TAOS_LICENCE_LOG={lic}\n"
        f"TAOS_SOURCES_DEB822={sources_deb822 or tmp_path / 'debian.sources'}\n"
        f"TAOS_SOURCES_LIST={sources_list or tmp_path / 'sources.list'}\n"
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


def test_secure_boot_enabled_does_not_install(tmp_path: Path) -> None:
    result = _run(tmp_path, sb_state="SecureBoot enabled",
                  env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    assert "RC=0" in result.stdout, result.stdout
    assert "INSTALLED=0" in result.stdout, result.stdout
    stub = (tmp_path / "stub.log").read_text()
    assert "apt-get install" not in stub, f"installed under Secure Boot:\n{stub}"
    combined = result.stdout + result.stderr
    assert "signed" in combined or "Secure Boot" in combined, combined


# --- (b) non-interactive without the licence env: no install, no record -----


def test_noninteractive_without_licence_env_does_nothing(tmp_path: Path) -> None:
    result = _run(tmp_path, env={"TAOS_ACCEPT_NVIDIA_LICENCE": "0"})
    assert "RC=0" in result.stdout, result.stdout
    stub = (tmp_path / "stub.log").read_text()
    assert "apt-get install" not in stub, stub
    assert _licence_lines(tmp_path) == [], "a licence was recorded without acceptance"


def test_without_acceptance_the_apt_sources_are_untouched(tmp_path: Path) -> None:
    sources = tmp_path / "debian.sources"
    sources.write_text("Types: deb\nURIs: http://deb.debian.org/debian\nComponents: main\n")
    _run(tmp_path, sources_deb822=str(sources), env={"TAOS_ACCEPT_NVIDIA_LICENCE": "0"})
    assert sources.read_text().endswith("Components: main\n"), sources.read_text()
    assert not (tmp_path / "debian.sources.bak").exists()


def test_apt_sources_are_written_with_sudo(tmp_path: Path) -> None:
    # /etc/apt is root's: a non-root installing user must go through sudo.
    sources = tmp_path / "debian.sources"
    sources.write_text("Types: deb\nURIs: http://deb.debian.org/debian\nComponents: main\n")
    _run(tmp_path, sources_deb822=str(sources), env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    stub = (tmp_path / "stub.log").read_text()
    assert any(l.startswith("sudo tee") and "debian.sources" in l for l in stub.splitlines()), stub


# --- (c) accepted: licence recorded, components added, packages installed ----


def test_accepted_records_licence_and_installs_packages(tmp_path: Path) -> None:
    sources = tmp_path / "debian.sources"
    sources.write_text(
        "Types: deb\n"
        "URIs: http://deb.debian.org/debian\n"
        "Suites: bookworm bookworm-updates\n"
        "Components: main\n"
        "Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg\n"
    )
    result = _run(
        tmp_path,
        sources_deb822=str(sources),
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    assert "INSTALLED=1" in result.stdout, result.stdout

    lines = _licence_lines(tmp_path)
    assert len(lines) == 1, lines
    rec = lines[0]
    assert rec["licence"] == "nvidia-proprietary"
    assert rec["version"] == CANDIDATE_VERSION
    assert rec["host"] == "testbox"
    assert rec["ts"]

    text = sources.read_text()
    comp = [l for l in text.splitlines() if l.startswith("Components:")][0]
    for c in ("contrib", "non-free", "non-free-firmware"):
        assert c in comp, comp
    assert (tmp_path / "debian.sources.bak").exists(), "no .bak kept"

    stub = (tmp_path / "stub.log").read_text()
    install_lines = [l for l in stub.splitlines() if "apt-get install" in l]
    assert install_lines, stub
    joined = " ".join(install_lines)
    assert "nvidia-driver" in joined
    assert "firmware-misc-nonfree" in joined
    assert f"linux-headers-{KERNEL_RELEASE}" in joined


def test_owner_order_records_via_owner_order(tmp_path: Path) -> None:
    result = _run(
        tmp_path,
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1", "TAOS_LICENCE_ACCEPTED_BY": "Jay"},
    )
    assert "RC=0" in result.stdout, result.stdout
    lines = _licence_lines(tmp_path)
    assert len(lines) == 1, lines
    assert lines[0]["who"] == "Jay"
    assert lines[0]["via"] == "owner-order"


# --- reboot gating ----------------------------------------------------------


def test_no_reboot_without_allow_reboot(tmp_path: Path) -> None:
    result = _run(tmp_path, env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    assert "RC=0" in result.stdout, result.stdout
    assert "PENDING=0" in result.stdout, result.stdout
    stub = (tmp_path / "stub.log").read_text()
    assert "systemctl reboot" not in stub, stub
    assert "reboot this machine to load the driver" in (result.stdout + result.stderr)


def test_reboot_pending_with_allow_reboot(tmp_path: Path) -> None:
    result = _run(
        tmp_path,
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1", "TAOS_ALLOW_REBOOT": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    assert "PENDING=1" in result.stdout, result.stdout
    # The install itself must NOT reboot (the unit is not installed yet); the
    # end-of-install helper does.
    stub = (tmp_path / "stub.log").read_text()
    assert "systemctl reboot" not in stub, f"rebooted before the unit was installed:\n{stub}"


def test_end_helper_reboots_when_pending(tmp_path: Path) -> None:
    result = _run(
        tmp_path,
        funcs=["reboot_for_nvidia_if_pending"],
        call="reboot_for_nvidia_if_pending",
    )
    # Nothing pending by default: no reboot.
    assert "RC=0" in result.stdout, result.stdout
    assert "systemctl reboot" not in (tmp_path / "stub.log").read_text()

    # Now set the flags and call the helper directly.
    bindir, log = _stubs(tmp_path)
    fn = _extract_function(INSTALL_SCRIPT, "reboot_for_nvidia_if_pending")
    body = (
        "log() { printf '%s\\n' \"$*\"; }\n"
        "warn() { printf '%s\\n' \"$*\" >&2; }\n"
        + fn
        + "\nTAOS_NVIDIA_DRIVER_INSTALLED=1\nTAOS_NVIDIA_REBOOT_PENDING=1\n"
        + "reboot_for_nvidia_if_pending\n"
    )
    wrapper = tmp_path / "wrapper2.sh"
    wrapper.write_text("#!/usr/bin/env bash\n" + body)
    wrapper.chmod(0o755)
    proc = subprocess.run(
        ["/usr/bin/env", "bash", str(wrapper)],
        env={"PATH": str(bindir), "LANG": "C.UTF-8",
             "HOME": str(tmp_path), "STUB_LOG": str(log)},
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    assert "systemctl reboot" in log.read_text(), log.read_text()
    assert "rebooting now to load the NVIDIA driver" in (proc.stdout + proc.stderr)


def test_root_run_installs_without_sudo(tmp_path: Path) -> None:
    # As root sudo_cmd is empty: a bare "VAR=value apt-get" after an empty
    # expansion is run as a command named DEBIAN_FRONTEND=..., so it failed.
    result = _run(tmp_path, as_root=True, env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    assert "INSTALLED=1" in result.stdout, result.stdout + result.stderr
    stub = (tmp_path / "stub.log").read_text()
    installs = [l for l in stub.splitlines() if l.startswith("apt-get install")]
    assert installs, stub


def test_unrecorded_licence_blocks_the_install(tmp_path: Path) -> None:
    # The acceptance must be on record before the driver goes in.
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        result = _run(tmp_path, licence_log=ro / "sub" / "licences.jsonl",
                      env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    finally:
        ro.chmod(0o700)
    assert "INSTALLED=0" in result.stdout, result.stdout
    assert "apt-get install" not in (tmp_path / "stub.log").read_text()


def test_acceptor_name_cannot_break_the_record(tmp_path: Path) -> None:
    _run(tmp_path, env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1",
                        "TAOS_LICENCE_ACCEPTED_BY": 'Jay","licence":"x'})
    raw = (tmp_path / "licences.jsonl").read_text()
    assert raw.count('"licence":') == 1, raw
    assert json.loads(raw)["licence"] == "nvidia-proprietary", raw


# --- (d) idempotence --------------------------------------------------------


def test_second_run_changes_nothing(tmp_path: Path) -> None:
    sources = tmp_path / "debian.sources"
    sources.write_text(
        "Types: deb\n"
        "URIs: http://deb.debian.org/debian\n"
        "Suites: bookworm\n"
        "Components: main contrib non-free non-free-firmware\n"
        "Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg\n"
    )
    before = sources.read_text()
    result = _run(
        tmp_path,
        sources_deb822=str(sources),
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    assert sources.read_text() == before, "an idempotent run rewrote the sources file"


def test_component_only_in_a_comment_is_still_added(tmp_path: Path) -> None:
    """A 'non-free' mentioned only in a comment must not count as present: the
    deb line still gains it (the old whole-file grep would have skipped it)."""
    sources_list = tmp_path / "sources.list"
    sources_list.write_text(
        "# non-free is not enabled yet\n"
        "deb http://deb.debian.org/debian bookworm main\n"
    )
    result = _run(
        tmp_path,
        sources_deb822=str(tmp_path / "absent.sources"),
        sources_list=str(sources_list),
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    text = sources_list.read_text()
    deb = [l for l in text.splitlines() if l.startswith("deb ")][0]
    for c in ("contrib", "non-free", "non-free-firmware"):
        assert c in deb, deb
    assert (tmp_path / "sources.list.bak").exists()


def test_debian_default_non_free_firmware_still_gains_non_free(tmp_path: Path) -> None:
    """The Debian 12/13 installer default is 'main non-free-firmware'. The
    driver lives in 'non-free', which must be added as its own word: a match
    inside 'non-free-firmware' does not count as present (deb822 and classic)."""
    sources = tmp_path / "debian.sources"
    sources.write_text(
        "Types: deb\n"
        "URIs: http://deb.debian.org/debian\n"
        "Suites: trixie trixie-updates\n"
        "Components: main non-free-firmware\n"
        "Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg\n"
    )
    sources_list = tmp_path / "sources.list"
    sources_list.write_text("deb http://deb.debian.org/debian trixie main non-free-firmware\n")
    result = _run(
        tmp_path,
        sources_deb822=str(sources),
        sources_list=str(sources_list),
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    comp = [l for l in sources.read_text().splitlines() if l.startswith("Components:")][0]
    deb = [l for l in sources_list.read_text().splitlines() if l.startswith("deb ")][0]
    for line in (comp, deb):
        words = line.split()
        for c in ("contrib", "non-free", "non-free-firmware"):
            assert words.count(c) == 1, line


def test_sources_list_without_a_debian_deb_line_is_untouched(tmp_path: Path) -> None:
    sources_list = tmp_path / "sources.list"
    sources_list.write_text(
        "# a non-debian mirror only\n"
        "deb http://example.invalid/repo stable main\n"
    )
    before = sources_list.read_text()
    result = _run(
        tmp_path,
        sources_deb822=str(tmp_path / "absent.sources"),
        sources_list=str(sources_list),
        env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"},
    )
    assert "RC=0" in result.stdout, result.stdout
    assert sources_list.read_text() == before, "a non-debian sources.list was edited"
    assert not (tmp_path / "sources.list.bak").exists()


# --- (e) non-Debian keeps today's advice ------------------------------------


def test_fedora_keeps_the_printed_advice(tmp_path: Path) -> None:
    result = _run(tmp_path, os_release=FEDORA_OS_RELEASE, pms=("dnf",),
                  env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    assert "RC=0" in result.stdout, result.stdout
    assert "INSTALLED=0" in result.stdout, result.stdout
    stub = (tmp_path / "stub.log").read_text()
    assert "apt-get install" not in stub, stub
    assert _licence_lines(tmp_path) == []
    assert "dnf" in (result.stdout + result.stderr), result.stdout + result.stderr