#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Compare the desktop golden renders against the current desktop screenshots,
# pixel for pixel. Exits 1 when any image differs or is missing, so the shell
# stays pixel-identical on desktop across form-factor changes.
#   native/ci/compare_desktop_goldens.py <generated desktop dir> <baseline desktop dir>
import os
import sys
from PIL import Image, ImageChops, ImageStat

def compare(dir_a, dir_b):
    """Return (ok, problems). Compares every PNG in dir_a against the same-named
    file in dir_b. Files present in only one side are reported."""
    problems = []
    files_a = {f for f in os.listdir(dir_a) if f.lower().endswith(".png")} if os.path.isdir(dir_a) else set()
    files_b = {f for f in os.listdir(dir_b) if f.lower().endswith(".png")} if os.path.isdir(dir_b) else set()
    for name in sorted(files_a | files_b):
        a = os.path.join(dir_a, name); b = os.path.join(dir_b, name)
        if name not in files_b:
            problems.append("%s: only in generated" % name); continue
        if name not in files_a:
            problems.append("%s: only in baseline" % name); continue
        im_a = Image.open(a).convert("RGB"); im_b = Image.open(b).convert("RGB")
        if im_a.size != im_b.size:
            problems.append("%s: size %s != %s" % (name, im_a.size, im_b.size)); continue
        diff = ImageChops.difference(im_a, im_b)
        mean = sum(ImageStat.Stat(diff).mean) / 3
        if mean > 0:
            problems.append("%s: mean abs diff %.4f" % (name, mean))
    return (len(problems) == 0), problems

def main():
    if len(sys.argv) != 3:
        print("usage: compare_desktop_goldens.py <generated desktop dir> <baseline desktop dir>", file=sys.stderr)
        return 2
    ok, problems = compare(sys.argv[1], sys.argv[2])
    if ok:
        print("desktop goldens: pixel-identical")
        return 0
    print("desktop goldens: DIFFER")
    for p in problems:
        print("  " + p)
    return 1

if __name__ == "__main__":
    sys.exit(main())
