# SPDX-License-Identifier: AGPL-3.0-or-later
"""The shared parts of the native look: build their ctest programs and fail when they fail.

    python -m pytest native/ci/test_look_parts.py -q

Needs Qt 6.8 or newer with cmake and ninja; skipped where CMAKE_PREFIX_PATH is unset
(the native CI job builds and runs the same ctest programs itself). TAOS_LOOK_BUILD
names a build folder to use again; without it a temporary one is used.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

NATIVE = Path(__file__).resolve().parents[1]
# the programs that hold the shared parts to their behaviour
PROGRAMS = ["tst_look_parts", "tst_kit", "tst_glyphs", "tst_touch_kit", "tst_taosbutton", "tst_text_figures", "tst_apps_wide"]


def _run(*args, **kw):
    done = subprocess.run([str(a) for a in args], capture_output=True, text=True, **kw)
    assert done.returncode == 0, f"{args[0]} failed:\n{done.stdout[-6000:]}\n{done.stderr[-6000:]}"


def test_look_parts(tmp_path):
    prefix = os.environ.get("CMAKE_PREFIX_PATH")
    if not prefix or not shutil.which("cmake") or not shutil.which("ninja"):
        pytest.skip("set CMAKE_PREFIX_PATH to a Qt install (needs cmake and ninja)")
    build = Path(os.environ.get("TAOS_LOOK_BUILD") or tmp_path / "build")
    if not (build / "build.ninja").exists():
        _run("cmake", "-S", NATIVE / "apps", "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
             f"-DCMAKE_PREFIX_PATH={prefix}")
    _run("cmake", "--build", build, "--target", *PROGRAMS)
    _run("ctest", "--test-dir", build, "--output-on-failure", "-R", "^apps_(" + "|".join(PROGRAMS) + ")$")


def test_no_fixed_colour_in_native_qml():
    _run("python3", NATIVE / "ci" / "check_tokens.py")
