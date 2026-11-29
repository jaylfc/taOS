"""Controller startup from a read-only install tree.

Updates install the release tree read-only, so the controller must boot
without writing anything under the program directory. Every writable path
comes from the data dir (``TAOS_DATA_DIR``) or an explicit env var, and an
unwritable data dir must fail with a clear message instead of crashing
somewhere deep in startup.

This test copies the ``tinyagentos`` package to a temp dir, chmods every
dir to 0555 and every file to 0444, then runs the controller from that
copy with a separate writable data dir and asserts:

1. it serves ``GET /api/health`` with 200, and
2. nothing changed under the copy (file listing before vs after).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "tinyagentos"

_DRIVER = """import os
import sys
from pathlib import Path

# The controller package under test lives in a read-only copy; make it
# importable ahead of anything else.
sys.path.insert(0, os.environ["TAOS_PKG_ROOT"])

print(__import__("tinyagentos", fromlist=["__file__"]).__file__, file=sys.stderr)

from tinyagentos.app import create_app
from fastapi.testclient import TestClient

app = create_app(data_dir=Path(os.environ["TAOS_DATA_DIR"]))
with TestClient(app) as client:
    response = client.get("/api/health")

print(response.status_code)
sys.exit(0 if response.status_code == 200 else 1)
"""


def _snapshot(root: Path) -> dict[str, tuple[int, int, int]]:
    """Relative path -> (permission bits, mtime ns, size) for every entry."""
    entries: dict[str, tuple[int, int, int]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in (*dirnames, *filenames):
            path = Path(dirpath) / name
            stat = path.lstat()
            entries[str(path.relative_to(root))] = (
                stat.st_mode & 0o7777,
                stat.st_mtime_ns,
                stat.st_size,
            )
    return entries


def _make_read_only(root: Path) -> None:
    os.chmod(root, 0o555)
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames:
            os.chmod(Path(dirpath) / name, 0o555)
        for name in filenames:
            os.chmod(Path(dirpath) / name, 0o444)


def _run_controller_from_copy(pkg_root: Path, data_dir: Path, work: Path) -> subprocess.CompletedProcess:
    driver = work / "run_controller.py"
    driver.write_text(_DRIVER, encoding="utf-8")
    env = os.environ.copy()
    env["TAOS_DATA_DIR"] = str(data_dir)
    env["TAOS_PKG_ROOT"] = str(pkg_root)
    env.pop("TAOS_MODELS_ROOT", None)
    return subprocess.run(
        [sys.executable, str(driver)],
        env=env,
        cwd=str(work),
        capture_output=True,
        text=True,
        timeout=240,
    )


@pytest.mark.timeout(300)
def test_controller_serves_health_from_read_only_install_tree(tmp_path: Path) -> None:
    src = REPO_ROOT / PACKAGE
    pkg_root = tmp_path / "pkg"
    shutil.copytree(
        src, pkg_root / PACKAGE,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )

    _make_read_only(pkg_root)
    before = _snapshot(pkg_root)

    data_dir = tmp_path / "data"
    data_dir.mkdir()

    result = _run_controller_from_copy(pkg_root, data_dir, tmp_path)

    assert result.returncode == 0, (
        "controller did not start from the read-only install tree:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )
    assert result.stdout.strip() == "200", (
        f"unexpected /api/health status: {result.stdout!r} stderr: {result.stderr!r}"
    )

    after = _snapshot(pkg_root)
    assert after == before, "controller wrote files under the read-only install tree"
