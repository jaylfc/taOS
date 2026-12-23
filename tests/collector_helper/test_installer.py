"""The root step installs one checked file and nothing from the checkout."""
from __future__ import annotations

import hashlib
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
INSTALLER = SCRIPTS / "install-collector-helper.sh"
HELPER = SCRIPTS / "taos-collector-helper.py"
KEY = "a" * 64


@pytest.fixture(scope="module", autouse=True)
def built(tmp_path_factory):
    global PROGRAM
    PROGRAM = tmp_path_factory.mktemp("built") / "taos-session-start.pyz"
    subprocess.run([sys.executable, str(SCRIPTS / "build_session_start.py"), str(PROGRAM)], check=True, capture_output=True)


def _run(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(INSTALLER), "--root", str(root), *args], capture_output=True, text=True)


def _install(root, source=HELPER, key=KEY, worker="box", program=None):
    return _run(root, "--hub-key", key, "--worker", worker, "--source", str(source), "--program", str(program or PROGRAM))


def _files(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def test_the_checksum_in_the_installer_is_the_helpers():
    want = hashlib.sha256(HELPER.read_bytes()).hexdigest()
    assert f"\nHELPER_SHA256={want}\n" in INSTALLER.read_text()


def test_the_checksum_in_the_installer_is_the_programs():
    """After a change in coding_start: build it and put the new sum in the installer."""
    want = hashlib.sha256(PROGRAM.read_bytes()).hexdigest()
    assert f"\nPROGRAM_SHA256={want}\n" in INSTALLER.read_text()


def test_both_name_the_same_version():
    in_helper = re.search(r'^VERSION = "(\d+)"$', HELPER.read_text(), re.M)[1]
    assert re.search(r"^VERSION=(\d+)\b", INSTALLER.read_text(), re.M)[1] == in_helper


def test_a_changed_program_is_not_installed(tmp_path):
    bad = tmp_path / "bad.pyz"
    bad.write_bytes(PROGRAM.read_bytes() + b"x")
    root = tmp_path / "root"
    root.mkdir()
    done = _install(root, program=bad)
    assert done.returncode != 0 and "the program does not have the expected checksum" in done.stderr
    assert _files(root) == []


def test_it_installs_the_helper_its_key_and_two_commands(tmp_path):
    done = _install(tmp_path)
    assert done.returncode == 0, done.stderr
    assert _files(tmp_path) == [
        "etc/sudoers.d/taos-collector-helper", "etc/taos/collector/hub.pub",
        "etc/taos/collector/version", "etc/taos/collector/worker", "usr/local/libexec/taos-collector-helper",
        "usr/local/libexec/taos-session-start.pyz"]
    helper = tmp_path / "usr/local/libexec/taos-collector-helper"
    assert helper.read_bytes() == HELPER.read_bytes()
    assert stat.S_IMODE(helper.stat().st_mode) == 0o755
    assert (tmp_path / "etc/taos/collector/hub.pub").read_text() == KEY + "\n"
    assert (tmp_path / "etc/sudoers.d/taos-collector-helper").read_text() == (
        "taos ALL=(root) NOPASSWD: " + ", ".join(
            f"/usr/local/libexec/taos-collector-helper {word}" for word in ("state", "put", "setup", "address")) + "\n")
    assert _install(tmp_path).returncode == 0  # again, over itself


def test_a_changed_helper_is_not_installed(tmp_path):
    bad = tmp_path / "bad.py"
    shutil.copy(HELPER, bad)
    bad.write_text(bad.read_text() + "\n# changed\n")
    root = tmp_path / "root"
    root.mkdir()
    done = _install(root, source=bad)
    assert done.returncode != 0 and "checksum" in done.stderr
    assert _files(root) == []


@pytest.mark.parametrize("args", [
    {"key": "xyz"}, {"key": "A" * 64}, {"worker": "a b"}, {"worker": "-x"},
    {"source": "http://example.invalid/h"},
])
def test_bad_values_install_nothing(tmp_path, args):
    assert _install(tmp_path, **args).returncode != 0
    assert _files(tmp_path) == []


def test_a_folder_others_can_write_is_not_trusted(tmp_path):
    (tmp_path / "etc/taos").mkdir(parents=True)
    (tmp_path / "etc/taos").chmod(0o777)
    assert _install(tmp_path).returncode != 0
    assert _files(tmp_path) == []


@pytest.mark.parametrize("folder", ["usr/local", "usr/local/libexec"])
def test_a_program_folder_others_can_write_is_said_at_once(tmp_path, folder):
    """The helper would refuse everything later."""
    (tmp_path / "usr/local/libexec").mkdir(parents=True)
    for above in ("usr", "usr/local", "usr/local/libexec"):  # whatever the umask here is
        (tmp_path / above).chmod(0o755)
    (tmp_path / folder).chmod(0o2775)
    done = _install(tmp_path)
    assert done.returncode == 1 and f"chmod go-w {tmp_path / folder}" in done.stderr and _files(tmp_path) == []


def test_remove_takes_it_out_again(tmp_path):
    _install(tmp_path)
    done = _run(tmp_path, "--remove")
    assert done.returncode == 0, done.stderr
    assert _files(tmp_path) == []


def test_a_half_finished_sudoers_file_is_ignored_by_sudo_and_removed(tmp_path):
    # sudo skips names with a dot in sudoers.d
    assert 'put() {' in INSTALLER.read_text() and '"$3.new"' in INSTALLER.read_text()
    assert _install(tmp_path).returncode == 0
    for left in ("taos-collector-helper.new", "taos-collector-helper-new"):
        (tmp_path / "etc/sudoers.d" / left).write_text("half")
    assert _run(tmp_path, "--remove").returncode == 0
    assert _files(tmp_path) == []
