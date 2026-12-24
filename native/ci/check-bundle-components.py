#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fail when the native bundle lacks a component its own KWin session profile starts.

    check-bundle-components.py <bundle.tar.zst | unpacked root>

The installer takes some shell pieces only when the build has them, and its static check reads the
installer's lists, not what was built: without this check a bundle that lost a piece still packs, and
the next desktop update takes that piece off every machine. Every name in TAOS_SHELL_COMPONENTS of
opt/taos/kwin/shell.env must be in the bundle: as a shell piece (opt/taos/shell/bin, with its wrapper in
usr/local/bin) or as a program of the KWin component (opt/taos/kwin/bin).

A program built for the tests only (its name ends in -for-tests) must not be in the bundle: such a program
takes settings from its caller that the shipped one refuses.
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PROFILE = "opt/taos/kwin/shell.env"


def missing_components(root):
    profile = root / PROFILE
    if not profile.is_file():
        return [f"{PROFILE} (the session profile)"]
    lines = re.findall(r'^TAOS_SHELL_COMPONENTS="([^"]*)"', profile.read_text(), re.M)
    if not lines or not lines[-1].split():
        return [f"TAOS_SHELL_COMPONENTS in {PROFILE}"]
    missing = []
    for name in lines[-1].split():
        if (root / "opt/taos/kwin/bin" / name).is_file():
            continue
        for path in (f"opt/taos/shell/bin/{name}", f"usr/local/bin/{name}"):
            if not (root / path).is_file():
                missing.append(path)
    return missing


def test_programs(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*-for-tests"))


def main(argv):
    if len(argv) != 2:
        print("usage: check-bundle-components.py <bundle.tar.zst | unpacked root>", file=sys.stderr)
        return 2
    source = Path(argv[1])
    with tempfile.TemporaryDirectory(prefix="taos-bundle-components-") as tmp:
        if source.is_dir():
            root = source
        else:
            root = Path(tmp)
            subprocess.run(["tar", "--zstd", "-xf", str(source), "-C", tmp], check=True)
        missing = missing_components(root)
        unwanted = test_programs(root)
    for path in missing:
        print(f"check-bundle-components: the bundle lacks {path}", file=sys.stderr)
    for path in unwanted:
        print(f"check-bundle-components: {path} is for tests only and must not be in the bundle", file=sys.stderr)
    if missing or unwanted:
        return 1
    print("check-bundle-components: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
