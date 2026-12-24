# SPDX-License-Identifier: AGPL-3.0-or-later
"""The bundle carries every component its KWin session starts, the overview desktop among them.

Drives the real chain the native-bundle CI job runs: install-desktop.sh into a fake root, the
bundle packer, then native/ci/check-bundle-components.py on the archive. The build directories hold
stand-in scripts, so no Qt is needed.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NATIVE = REPO / "native"
CHECK = NATIVE / "ci" / "check-bundle-components.py"

PIECES = (
    "taos-bar taos-dock taos-window taos-display taos-theme taos-launcher taos-search taos-notifyd "
    "taos-appgroups taos-desktop-icons taos-toasts"
).split()
APPS = (
    "taos-dashboard taos-notifications taos-decisions taos-settings taos-agents taos-messages "
    "taos-projects taos-task taos-store taos-setup"
).split()

def _stand_in(path: Path) -> None:
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)


def _bundle(tmp_path: Path, pieces: list[str]) -> Path:
    """Install the given shell pieces with the real installer and pack the root with the real packer."""
    shell, apps, root, out = (tmp_path / n for n in ("shell", "apps", "root", "out"))
    for d in (shell, apps, root / "usr" / "bin"):
        d.mkdir(parents=True)
    for name in pieces:
        _stand_in(shell / name)
    for name in APPS:
        _stand_in(apps / name)
    _stand_in(root / "usr" / "bin" / "spectacle")
    for command in (
        ["sh", NATIVE / "install-desktop.sh", "--root", root, "--shell-build", shell, "--apps-build", apps],
        ["sh", NATIVE / "ci" / "build-native-bundle.sh", "--root", root, "--out", out],
    ):
        r = subprocess.run([str(c) for c in command], capture_output=True, text=True, umask=0o022)
        assert r.returncode == 0, r.stdout + r.stderr
    (archive,) = out.glob("taos-native-*-amd64.tar.zst")
    return archive


def _check(archive: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["python3", str(CHECK), str(archive)], capture_output=True, text=True)


def test_bundle_with_the_overview_desktop_passes(tmp_path):
    archive = _bundle(tmp_path, [*PIECES, "taos-overview-desktop"])
    listing = subprocess.run(
        ["tar", "--zstd", "-tf", str(archive)], capture_output=True, text=True, check=True
    ).stdout.split()
    assert "opt/taos/shell/bin/taos-overview-desktop" in listing
    assert "usr/local/bin/taos-overview-desktop" in listing
    r = _check(archive)
    assert r.returncode == 0, r.stdout + r.stderr


def test_bundle_without_the_overview_desktop_fails(tmp_path):
    # The installer takes the piece only when the build has it, so this install and pack succeed.
    r = _check(_bundle(tmp_path, PIECES))
    assert r.returncode == 1, r.stdout + r.stderr
    assert "opt/taos/shell/bin/taos-overview-desktop" in r.stderr
    assert "usr/local/bin/taos-overview-desktop" in r.stderr


def test_programs_built_for_tests_stay_out_of_the_bundle(tmp_path):
    # They lie in the same build folder as the shipped ones; the installer takes programs by name.
    for_tests = ["taos-appgroups-for-tests", "taos-survival-cli-for-tests"]
    archive = _bundle(tmp_path, [*PIECES, "taos-overview-desktop", *for_tests])
    r = _check(archive)
    assert r.returncode == 0, r.stdout + r.stderr
    root = tmp_path / "unpacked"
    root.mkdir()
    subprocess.run(["tar", "--zstd", "-xf", str(archive), "-C", str(root)], check=True)
    _stand_in(root / "opt/taos/shell/bin" / for_tests[0])
    r = subprocess.run(["python3", str(CHECK), str(root)], capture_output=True, text=True)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "opt/taos/shell/bin/taos-appgroups-for-tests is for tests only" in r.stderr


def test_ci_checks_the_packed_bundle():
    workflow = (REPO / ".github" / "workflows" / "native.yml").read_text()
    assert "native/ci/check-bundle-components.py" in workflow
