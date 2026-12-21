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
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from helpers.nvidia_install_harness import (
    CANDIDATE_VERSION,
    FEDORA_OS_RELEASE,
    INSTALL_SCRIPT,
    KERNEL_RELEASE,
    _extract_function,
    _licence_lines,
    _run,
    _stubs,
)

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None, reason="bash required to exercise the installer"
)


def test_secure_boot_enabled_does_not_install(tmp_path: Path) -> None:
    result = _run(tmp_path, sb_state="SecureBoot enabled",
                  env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    assert "RC=0" in result.stdout, result.stdout
    assert "INSTALLED=0" in result.stdout, result.stdout
    stub = (tmp_path / "stub.log").read_text()
    assert "apt-get install" not in stub, f"installed under Secure Boot:\n{stub}"
    combined = result.stdout + result.stderr
    assert "signed" in combined or "Secure Boot" in combined, combined


SB_VAR = "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"


def _efi(tmp_path: Path, value: int | None) -> Path:
    """An EFI sysfs tree; ``value`` is the SecureBoot byte, None = no variable."""
    efi = tmp_path / "efi"
    (efi / "efivars").mkdir(parents=True)
    if value is not None:
        (efi / "efivars" / SB_VAR).write_bytes(b"\x06\x00\x00\x00" + bytes([value]))
    return efi


@pytest.mark.parametrize(
    ("value", "installs"),
    [(1, False), (0, True), (None, False)],
    ids=["efivar-enabled", "efivar-disabled", "efi-state-unknown"],
)
def test_secure_boot_without_mokutil_reads_efivars(tmp_path: Path, value, installs) -> None:
    # mokutil is not on every Debian host; the EFI variable decides, and an
    # unknown state on an EFI machine installs nothing.
    result = _run(tmp_path, sb_state=None, efi_dir=_efi(tmp_path, value),
                  env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    assert "RC=0" in result.stdout, result.stdout
    stub = (tmp_path / "stub.log").read_text()
    assert ("apt-get install" in stub) is installs, stub
    if not installs:
        assert "INSTALLED=0" in result.stdout, result.stdout
        assert _licence_lines(tmp_path) == [], "licence recorded although nothing installs"


def test_firmware_without_secure_boot_installs(tmp_path: Path) -> None:
    # mokutil on EFI firmware that has no Secure Boot: nothing to refuse.
    result = _run(tmp_path, sb_state="This system doesn't support Secure Boot",
                  efi_dir=_efi(tmp_path, None), env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    assert "RC=0" in result.stdout, result.stdout
    assert "apt-get install" in (tmp_path / "stub.log").read_text()


def test_legacy_boot_without_mokutil_installs(tmp_path: Path) -> None:
    # No /sys/firmware/efi: a legacy BIOS boot has no Secure Boot.
    result = _run(tmp_path, sb_state=None, env={"TAOS_ACCEPT_NVIDIA_LICENCE": "1"})
    assert "RC=0" in result.stdout, result.stdout
    assert "apt-get install" in (tmp_path / "stub.log").read_text()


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


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores the read-only folder mode")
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