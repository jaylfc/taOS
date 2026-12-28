#!/usr/bin/env python3
"""Diff-ratchet: lint exactly the Python files changed in a pull request.

Reads changed file paths (one per line, as produced by
`git diff --name-only --diff-filter=ACMR origin/$BASE_REF...HEAD -- '*.py'`)
from stdin, filters to ``*.py`` files that still exist on disk, and runs
`ruff check` on them with the project's ``[tool.ruff.lint]`` config
(``select = ["F", "E9"]``).  Propagates ruff's exit code, and exits 0 when no
Python files changed, so a PR touching no Python files never fails the lint
job on the ratchet.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    changed = [line.strip() for line in sys.stdin if line.strip()]
    python_files = [
        REPO_ROOT / path
        for path in changed
        if path.endswith(".py") and (REPO_ROOT / path).is_file()
    ]
    if not python_files:
        return 0
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", *[str(path) for path in python_files]],
        cwd=REPO_ROOT,
    )
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
