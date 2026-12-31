#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fail when a program, library or plugin in the native bundle needs a library that will not be there.

    check-bundle-libs.py <bundle.tar.zst | unpacked root> [--system-list FILE]

Every ELF file is read with readelf. Each NEEDED name must be found through the file's own RUNPATH
INSIDE the bundle, or be listed in runtime-libs.list (a package the installer requires). The machine
the check runs on is never searched: a library that only the build runner has does not count. A
RUNPATH that points outside the bundle (a build tree) is an error as well. Libraries opened by name at
run time (dlopen) are not visible to this check.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

INSTALL_PREFIX = "/opt/taos/"  # the only absolute RUNPATH that means "inside the bundle"
# Plugins under opt/taos/shell/kwin-qml/ are loaded by KWin itself (which links Debian's system Qt),
# never by the taOS shell's private Qt in /opt/taos/qt.
KWIN_QML_PREFIX = "opt/taos/shell/kwin-qml/"
KWIN_SYSTEM_QT_LIBS = {"libQt6Core.so.6", "libQt6Gui.so.6", "libQt6Qml.so.6"}
# An effect also uses KWin's own libraries, which are there wherever KWin runs.
KWIN_EFFECT_PREFIX = "opt/taos/shell/kwin-effects/"
KWIN_EFFECT_LIBS = KWIN_SYSTEM_QT_LIBS | {"libkwin.so.6", "libKF6CoreAddons.so.6", "libepoxy.so.0"}


def system_libs(path):
    names = set()
    for line in Path(path).read_text().splitlines():
        fields = line.split("#", 1)[0].split()
        if fields:
            names.add(fields[0])
    return names


def elf_files(root):
    for directory, _, files in os.walk(root):
        for name in files:
            path = Path(directory, name)
            if path.is_symlink():
                continue
            with path.open("rb") as handle:
                if handle.read(4) == b"\x7fELF":
                    yield path


def dynamic(path):
    out = subprocess.run(["readelf", "-d", "--wide", str(path)], capture_output=True, text=True, check=True,
                         env={**os.environ, "LC_ALL": "C"}).stdout
    needed = re.findall(r"\(NEEDED\).*\[(.*?)\]", out)
    runpath = re.findall(r"\((?:RUNPATH|RPATH)\).*\[(.*?)\]", out)
    return needed, [d for entry in runpath for d in entry.split(":") if d]


def search_dirs(root, path, runpath):
    """RUNPATH entries as directories of the unpacked bundle, and the entries that leave it."""
    inside, outside = [], []
    for entry in runpath:
        expanded = entry.replace("${ORIGIN}", "$ORIGIN")
        if expanded.startswith("$ORIGIN"):
            where = os.path.normpath(str(path.parent) + expanded[len("$ORIGIN"):])
        elif expanded.startswith(INSTALL_PREFIX):
            where = os.path.normpath(str(root) + expanded)
        else:
            outside.append(entry)
            continue
        if where == str(root) or where.startswith(str(root) + os.sep):
            inside.append(where)
        else:
            outside.append(entry)
    return inside, outside


def check(root, allowed):
    root = Path(os.path.realpath(root))
    problems, count = [], 0
    for path in sorted(elf_files(root)):
        count += 1
        rel = path.relative_to(root)
        rel_str = rel.as_posix()
        is_effect = rel_str.startswith(KWIN_EFFECT_PREFIX)
        is_kwin_qml = is_effect or rel_str.startswith(KWIN_QML_PREFIX)
        from_kwin = KWIN_EFFECT_LIBS if is_effect else KWIN_SYSTEM_QT_LIBS
        needed, runpath = dynamic(path)
        inside, outside = search_dirs(root, path, runpath)
        for entry in outside:
            problems.append(f"{rel}: RUNPATH leaves the bundle: {entry}")
        if is_kwin_qml:
            for entry in runpath:
                if "/opt/taos/qt" in entry:
                    problems.append(f"{rel}: a plugin of KWin must not link private Qt: {entry}")
        for name in needed:
            if is_kwin_qml and name in from_kwin:
                continue
            if name not in allowed and not any(os.path.isfile(os.path.join(d, name)) for d in inside):
                problems.append(f"{rel}: {name} => not found")
    return count, problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("bundle", help="a .tar.zst bundle or a directory it was unpacked into")
    parser.add_argument("--system-list", default=Path(__file__).with_name("runtime-libs.list"))
    args = parser.parse_args()
    allowed = system_libs(args.system_list)
    if os.path.isdir(args.bundle):
        count, problems = check(args.bundle, allowed)
    else:
        with tempfile.TemporaryDirectory(prefix="taos-bundle-libs-") as tmp:
            subprocess.run(["tar", "--zstd", "--no-same-owner", "-xf", args.bundle, "-C", tmp], check=True)
            count, problems = check(tmp, allowed)
    if count == 0:
        print("check-bundle-libs: no ELF file found: nothing was checked", file=sys.stderr)
        return 1
    if problems:
        print("\n".join(problems), file=sys.stderr)
        print(f"check-bundle-libs: {len(problems)} unresolved in {count} ELF files", file=sys.stderr)
        return 1
    print(f"check-bundle-libs: ok, {count} ELF files, every library is in the bundle or required by the installer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
