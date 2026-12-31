#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fail when the native bundle lacks a component its own KWin session profile starts.

    check-bundle-components.py <bundle.tar.zst | unpacked root> [taos-desktop-session.deb]

The installer takes some shell pieces only when the build has them, and its static check reads the
installer's lists, not what was built: without this check a bundle that lost a piece still packs, and
the next desktop update takes that piece off every machine. Every name in TAOS_SHELL_COMPONENTS of
opt/taos/kwin/shell.env must be in the bundle: as a shell piece (opt/taos/shell/bin, with its wrapper in
usr/local/bin) or as a program of the KWin component (opt/taos/kwin/bin).

A component that runs through taos-piece-host needs that program in the bundle: without it the installed updaters do
not see the component after a restart, and every desktop goes back to the version it had.

A program built for the tests only (its name ends in -for-tests) must not be in the bundle: such a program
takes settings from its caller that the shipped one refuses.

Every app of ours with a desktop file (native/apps/desktop) must be in the bundle: the program, its wrapper and the
desktop file. The installer only warns about an app it did not find, and Cluster was once left out that way.

A program that a grant of ours names (opt/taos/kwin/share/applications) must be in the bundle. With the session
package given, every file under opt/taos/kwin must be in that package too: a desktop update takes the folder from
the package alone, so a file that is only in the bundle never reaches a desktop that updates.
"""
import io
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

PROFILE = "opt/taos/kwin/shell.env"
PIECE_HOST = "opt/taos/shell/bin/taos-piece-host"
APP_DESKTOP_FILES = Path(__file__).resolve().parents[1] / "apps/desktop"


def missing_components(root):
    profile = root / PROFILE
    if not profile.is_file():
        return [f"{PROFILE} (the session profile)"]
    lines = re.findall(r'^TAOS_SHELL_COMPONENTS="([^"]*)"', profile.read_text(), re.MULTILINE)
    if not lines or not lines[-1].split():
        return [f"TAOS_SHELL_COMPONENTS in {PROFILE}"]
    missing = []
    for name in lines[-1].split():
        script = root / "opt/taos/kwin/bin" / name
        if script.is_file():
            if b"/taos-piece-host" in script.read_bytes() and not (root / PIECE_HOST).is_file():
                missing.append(f"{PIECE_HOST} ({name} runs through it)")
            continue
        for path in (f"opt/taos/shell/bin/{name}", f"usr/local/bin/{name}"):
            if not (root / path).is_file():
                missing.append(path)
    return missing


def missing_granted(root):
    """The programs under /opt/taos that our own grants name and the bundle lacks."""
    missing = []
    for grant in sorted((root / "opt/taos/kwin/share/applications").glob("*.desktop")):
        for program in re.findall(r"^Exec=/(opt/taos/\S+)", grant.read_text(), re.MULTILINE):
            if not (root / program).is_file():
                missing.append(f"{program} (granted by {grant.name})")
    return missing


def missing_apps(root):
    """The files of our own apps (one desktop file each in the source) that the bundle lacks."""
    entries = sorted(APP_DESKTOP_FILES.glob("my.taos.*.desktop"))
    if not entries:
        return [f"any app: there is no desktop file in {APP_DESKTOP_FILES}"]
    missing = []
    for entry in entries:
        name = re.search(r"^Exec=(\S+)", entry.read_text(), re.MULTILINE).group(1)
        for path in (f"opt/taos/apps/bin/{name}", f"usr/local/bin/{name}", f"usr/local/share/applications/{entry.name}"):
            if not (root / path).is_file():
                missing.append(path)
    return missing + missing_store_index(root)


def missing_store_index(root):
    """What the Store's search needs: the program that builds the index and Qt's SQLite driver (loaded late, so no linker names it)."""
    names = ("opt/taos/apps/bin/taos-store-index", "opt/taos/qt/plugins/sqldrivers/libqsqlite.so")
    return [name for name in names if not (root / name).is_file()]


def missing_kwin_qml(root):
    """The KWin decoration blur QML module (built against system Qt, installed outside opt/taos/kwin)."""
    base = root / "opt/taos/shell/kwin-qml/org/taos/kwin/glassregion"
    missing = []
    for name in ("qmldir", "qt-abi"):
        if not (base / name).is_file():
            missing.append(f"opt/taos/shell/kwin-qml/org/taos/kwin/glassregion/{name}")
    if not list(base.glob("*.so")):
        missing.append("opt/taos/shell/kwin-qml/org/taos/kwin/glassregion/*.so")
    return missing


def missing_kwin_effect(root):
    """The line in the accent colour around windows with their own title bar (built against Debian's KWin)."""
    name = "opt/taos/shell/kwin-effects/kwin/effects/plugins/taos_accent_border.so"
    return [] if (root / name).is_file() else [name]


def not_in_package(root, package):
    """Files under opt/taos/kwin that an update would not bring, because the session package has no such file."""
    tar = subprocess.run(["dpkg-deb", "--fsys-tarfile", str(package)], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as files:
        packaged = {m.name.removeprefix("./") for m in files if not m.isdir()}
    if PROFILE not in packaged:
        return [PROFILE]
    found = (p for p in (root / "opt/taos/kwin").rglob("*") if p.is_symlink() or not p.is_dir())
    return sorted(name for name in (str(p.relative_to(root)) for p in found) if name not in packaged)


def test_programs(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*-for-tests"))


def main(argv):
    if len(argv) not in (2, 3):
        print("usage: check-bundle-components.py <bundle.tar.zst | unpacked root> [session package]", file=sys.stderr)
        return 2
    source = Path(argv[1])
    with tempfile.TemporaryDirectory(prefix="taos-bundle-components-") as tmp:
        if source.is_dir():
            root = source
        else:
            root = Path(tmp)
            subprocess.run(["tar", "--zstd", "-xf", str(source), "-C", tmp], check=True)
        missing = missing_components(root) + missing_apps(root) + missing_granted(root) + missing_kwin_qml(root) \
            + missing_kwin_effect(root)
        unpackaged = not_in_package(root, Path(argv[2])) if len(argv) == 3 else []
        unwanted = test_programs(root)
    for path in missing:
        print(f"check-bundle-components: the bundle lacks {path}", file=sys.stderr)
    for path in unwanted:
        print(f"check-bundle-components: {path} is for tests only and must not be in the bundle", file=sys.stderr)
    for path in unpackaged:
        print(f"check-bundle-components: {path} is not in the session package, so no update brings it", file=sys.stderr)
    if missing or unwanted or unpackaged:
        return 1
    print("check-bundle-components: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
