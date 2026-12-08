from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER = REPO_ROOT / "scripts" / "ruff_diff_ratchet.py"

BAD_F821 = "print(undefined_variable)\n"
BAD_F401 = "import os\n"
CLEAN = "x = 1\n"


def _write_files(names: dict[str, str]) -> Path:
    sandbox = Path(tempfile.mkdtemp(prefix="ruff-ratchet-", dir=REPO_ROOT))
    for name, content in names.items():
        (sandbox / name).write_text(content)
    return sandbox


def _run_helper(files: list[Path]) -> subprocess.CompletedProcess:
    stdin = "".join(f"{file.relative_to(REPO_ROOT)}\n" for file in files)
    return subprocess.run(
        [sys.executable, str(HELPER)],
        input=stdin,
        text=True,
        cwd=REPO_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def test_ratchet_catches_f821_and_f401_in_changed_files() -> None:
    sandbox = _write_files({"bad1.py": BAD_F821, "bad2.py": BAD_F401})
    try:
        result = _run_helper([sandbox / "bad1.py", sandbox / "bad2.py"])
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "F821" in output
    assert "F401" in output


def test_ratchet_ignores_unchanged_files() -> None:
    sandbox = _write_files({"bad.py": BAD_F821, "clean.py": CLEAN})
    try:
        result = _run_helper([sandbox / "clean.py"])
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
    assert result.returncode == 0


def test_ratchet_passes_when_no_python_files_changed() -> None:
    result = _run_helper([])
    assert result.returncode == 0


def test_ratchet_passes_clean_changed_file() -> None:
    sandbox = _write_files({"clean.py": CLEAN})
    try:
        result = _run_helper([sandbox / "clean.py"])
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)
    assert result.returncode == 0
