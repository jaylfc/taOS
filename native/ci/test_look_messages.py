# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run the native Messages look tests.

    python -m pytest native/ci/test_look_messages.py -q

Needs Qt 6.8 or newer with cmake and ninja; skipped where CMAKE_PREFIX_PATH is unset.
(the native CI job builds and runs the ctest programs itself).
TAOS_LOOK_BUILD names a build folder to use again; without it a temporary one is used.
"""
import os
import subprocess
from pathlib import Path

import pytest

NATIVE = Path(__file__).resolve().parents[1]
BUILD = NATIVE / "build"


def _run_cmake(build: Path, *args):  # noqa: D401
    done = subprocess.run(
        ["cmake", "-S", str(NATIVE / "apps"), "-B", str(build), "-G", "Ninja"]
        + list(args),
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, f"cmake failed:\n{done.stdout[-4000:]}\n{done.stderr[-4000:]}"


def _run_build(build: Path, *targets):  # noqa: D401
    done = subprocess.run(
        ["cmake", "--build", str(build), "--target", *targets],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, f"build failed:\n{done.stdout[-4000:]}\n{done.stderr[-4000:]}"


def _run_ctest(build: Path, *patterns):  # noqa: D401
    done = subprocess.run(
        ["ctest", "--test-dir", str(build), "--output-on-failure", "-R", "|".join(patterns)],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, f"ctest failed:\n{done.stdout[-4000:]}\n{done.stderr[-4000:]}"


def _cmake_available():
    return (
        os.environ.get("CMAKE_PREFIX_PATH")
        and __import__("shutil").which("cmake")
        and __import__("shutil").which("ninja")
    )


@pytest.fixture(autouse=True)
def skip_if_no_qt(tmp_path, request):
    if not _cmake_available():
        pytest.skip("set CMAKE_PREFIX_PATH to a Qt install (needs cmake and ninja)")
    build = Path(os.environ.get("TAOS_LOOK_BUILD") or tmp_path / "build")
    if not (build / "build.ninja").exists():
        _run_cmake(build)
    _run_build(build, "tst_look_messages")
    yield
    # no cleanup needed


@pytest.mark.order(0)
def test_build_look_messages_test_binary(tmp_path):
    """Build the tst_look_messages ctest program."""
    build = Path(os.environ.get("TAOS_LOOK_BUILD") or tmp_path / "build")
    _run_build(build, "tst_look_messages")


@pytest.mark.order(1)
def test_run_look_messages_tests(tmp_path):
    """Run the tst_look_messages tests via ctest."""
    build = Path(os.environ.get("TAOS_LOOK_BUILD") or tmp_path / "build")
    _run_ctest(build, r"^messages_.*")