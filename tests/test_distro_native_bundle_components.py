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

PIECES = ["taos-bar", "taos-dock", "taos-window", "taos-display", "taos-theme", "taos-launcher", "taos-search", "taos-notifyd", "taos-pilld", "taos-appgroups", "taos-desktop-icons", "taos-toasts", "taos-saver-host", "taos-piece-host"]
# One desktop file per app of ours; its Exec line names the program the apps build makes.
APPS = sorted(
    line.removeprefix("Exec=").split()[0]
    for entry in (NATIVE / "apps" / "desktop").glob("my.taos.*.desktop")
    for line in entry.read_text().splitlines()
    if line.startswith("Exec=")
)


def _stand_in(path: Path) -> None:
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)


def _bundle(tmp_path: Path, pieces: list[str], *, with_kwin_qml: bool = True, with_effect: bool = True,
            with_store_index: bool = True, with_sqlite: bool = True) -> Path:
    """Install the given shell pieces with the real installer and pack the root with the real packer."""
    shell, apps, kwin_qml, root, out = (tmp_path / n for n in ("shell", "apps", "kwin-qml", "root", "out"))
    for d in (shell, apps, root / "usr" / "bin"):
        d.mkdir(parents=True)
    for name in pieces:
        _stand_in(shell / name)
    for name in APPS:
        _stand_in(apps / name)
    if with_store_index:
        _stand_in(apps / "taos-store-index")
    _stand_in(root / "usr" / "bin" / "spectacle")
    install_cmd = ["sh", NATIVE / "install-desktop.sh", "--root", root, "--shell-build", shell, "--apps-build", apps]
    if with_kwin_qml:
        mod = kwin_qml / "org" / "taos" / "kwin" / "glassregion"
        mod.mkdir(parents=True)
        (mod / "qmldir").write_text("module org.taos.kwin.glassregion\nplugin taosglassregionplugin\n")
        (mod / "qt-abi").write_text("6.8\n")
        _stand_in(mod / "libtaosglassregionplugin.so")
        install_cmd.extend(["--kwin-qml-dir", kwin_qml])
    if with_effect:
        plugins = tmp_path / "effects" / "kwin" / "effects" / "plugins"
        plugins.mkdir(parents=True)
        _stand_in(plugins / "taos_accent_border.so")
        install_cmd.extend(["--kwin-effect-dir", tmp_path / "effects"])
    commands = [install_cmd]
    if with_sqlite:  # the installer takes it from Qt, which is not there in this test
        commands.append(["install", "-D", "-m", "755", apps / APPS[0], root / "opt/taos/qt/plugins/sqldrivers/libqsqlite.so"])
    for command in (
        *commands,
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
    assert "opt/taos/shell/bin/taos-pilld" in listing
    assert "usr/local/bin/taos-pilld" in listing
    r = _check(archive)
    assert r.returncode == 0, r.stdout + r.stderr


def test_bundle_without_the_overview_desktop_fails(tmp_path):
    # The installer takes the piece only when the build has it, so this install and pack succeed.
    r = _check(_bundle(tmp_path, PIECES))
    assert r.returncode == 1, r.stdout + r.stderr
    assert "opt/taos/shell/bin/taos-overview-desktop" in r.stderr
    assert "usr/local/bin/taos-overview-desktop" in r.stderr


def test_bundle_without_the_stores_search_is_refused(tmp_path):
    """The Store starts without them, and then finds no program of Flathub or Debian."""
    for part, lacks in (("with_store_index", "opt/taos/apps/bin/taos-store-index"),
                        ("with_sqlite", "opt/taos/qt/plugins/sqldrivers/libqsqlite.so")):
        r = _check(_bundle(tmp_path / part, [*PIECES, "taos-overview-desktop"], **{part: False}))
        assert r.returncode == 1, r.stdout + r.stderr
        assert r.stderr.strip() == f"check-bundle-components: the bundle lacks {lacks}"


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


def _unpacked(tmp_path: Path, archive: Path) -> Path:
    root = tmp_path / "unpacked"
    root.mkdir()
    subprocess.run(["tar", "--zstd", "-xf", str(archive), "-C", str(root)], check=True)
    return root


def _session_package(tmp_path: Path) -> Path:
    out = tmp_path / "debs"
    r = subprocess.run(["sh", str(REPO / "distro/build-debs.sh"), "--only", "taos-desktop-session", "--out", str(out)],
                       capture_output=True, text=True, umask=0o022)
    assert r.returncode == 0, r.stdout + r.stderr
    (package,) = out.glob("taos-desktop-session_*.deb")
    return package


def test_a_program_an_update_would_not_bring_is_refused(tmp_path):
    """The screensaver program was in opt/taos/kwin/bin of the bundle, which an update takes from the package alone."""
    root = _unpacked(tmp_path, _bundle(tmp_path, [*PIECES, "taos-overview-desktop"]))
    command = ["python3", str(CHECK), str(root), str(_session_package(tmp_path))]
    r = subprocess.run(command, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    _stand_in(root / "opt/taos/kwin/bin/taos-only-in-the-bundle")
    r = subprocess.run(command, capture_output=True, text=True)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "opt/taos/kwin/bin/taos-only-in-the-bundle is not in the session package" in r.stderr


def test_a_granted_program_must_be_in_the_bundle(tmp_path):
    r = _check(_bundle(tmp_path, [p for p in PIECES if p != "taos-saver-host"] + ["taos-overview-desktop"]))
    assert r.returncode == 1, r.stdout + r.stderr
    assert "opt/taos/shell/bin/taos-saver-host (granted by my.taos.saver.desktop)" in r.stderr


def test_bundle_without_the_program_the_wallpaper_runs_through_fails(tmp_path):
    archive = _bundle(tmp_path, [p for p in PIECES if p != "taos-piece-host"] + ["taos-overview-desktop"])
    r = _check(archive)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "opt/taos/shell/bin/taos-piece-host (taos-kwin-wallpaper runs through it)" in r.stderr


def test_bundle_without_kwin_glassregion_qml_fails(tmp_path):
    r = _check(_bundle(tmp_path, [*PIECES, "taos-overview-desktop"], with_kwin_qml=False))
    assert r.returncode == 1, r.stdout + r.stderr
    assert "opt/taos/shell/kwin-qml/org/taos/kwin/glassregion/qmldir" in r.stderr


def test_bundle_without_the_accent_border_effect_fails(tmp_path):
    r = _check(_bundle(tmp_path, [*PIECES, "taos-overview-desktop"], with_effect=False))
    assert r.returncode == 1, r.stdout + r.stderr
    assert "opt/taos/shell/kwin-effects/kwin/effects/plugins/taos_accent_border.so" in r.stderr


def test_bundle_without_one_of_our_apps_fails(tmp_path):
    root = _unpacked(tmp_path, _bundle(tmp_path, [*PIECES, "taos-overview-desktop"]))
    (root / "opt/taos/apps/bin/taos-cluster").unlink()
    r = subprocess.run(["python3", str(CHECK), str(root)], capture_output=True, text=True)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "opt/taos/apps/bin/taos-cluster" in r.stderr


def test_the_installer_stages_every_program_without_a_window():
    """install-apps.sh only skips a program it does not find, and install-desktop.sh decides what it can find."""
    native = Path(__file__).resolve().parent.parent / "native"
    loop = next(x for x in (native / "apps/install-apps.sh").read_text().splitlines() if x.startswith("for name in taos-webapp "))
    wanted = set(loop.removeprefix("for name in ").removesuffix("; do").split())
    line = next(x for x in (native / "install-desktop.sh").read_text().splitlines() if x.startswith("app_names="))
    staged = set(line.rsplit(")", 1)[1].rstrip('"').split())
    assert wanted and wanted <= staged, f"install-desktop.sh does not stage {sorted(wanted - staged)}"


def test_ci_checks_the_packed_bundle():
    workflow = (REPO / ".github" / "workflows" / "native.yml").read_text()
    assert '"$RUNNER_TEMP"/bundle/taos-desktop-session_*.deb' in workflow
    assert "native/ci/check-bundle-components.py" in workflow
