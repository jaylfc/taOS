"""The root step installs one checked file and nothing from the checkout."""
from __future__ import annotations

import hashlib
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
INSTALLER = SCRIPTS / "install-collector-helper.sh"
HELPER = SCRIPTS / "taos-collector-helper.py"
KEY = "a" * 64


def _run(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(INSTALLER), "--root", str(root), *args], capture_output=True, text=True)


def _install(root, source=HELPER, key=KEY, worker="box"):
    return _run(root, "--hub-key", key, "--worker", worker, "--source", str(source))


def _files(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def test_the_checksum_in_the_installer_is_the_helpers():
    want = hashlib.sha256(HELPER.read_bytes()).hexdigest()
    assert f"\nHELPER_SHA256={want}\n" in INSTALLER.read_text()


def test_it_installs_the_helper_its_key_and_two_commands(tmp_path):
    done = _install(tmp_path)
    assert done.returncode == 0, done.stderr
    assert _files(tmp_path) == [
        "etc/sudoers.d/taos-collector-helper", "etc/taos/collector/hub.pub",
        "etc/taos/collector/worker", "usr/local/libexec/taos-collector-helper"]
    helper = tmp_path / "usr/local/libexec/taos-collector-helper"
    assert helper.read_bytes() == HELPER.read_bytes()
    assert stat.S_IMODE(helper.stat().st_mode) == 0o755
    assert (tmp_path / "etc/taos/collector/hub.pub").read_text() == KEY + "\n"
    assert (tmp_path / "etc/sudoers.d/taos-collector-helper").read_text() == (
        "taos ALL=(root) NOPASSWD: /usr/local/libexec/taos-collector-helper state, "
        "/usr/local/libexec/taos-collector-helper put\n")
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
