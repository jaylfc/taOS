"""Security floors that must be declared in pyproject.toml, not only locked.

The updater's pip fallback and the worker self-update run ``pip install -e .``
without constraints. pip keeps an installed package that still satisfies the
declared requirements, so a fix that lives only in a lock file never reaches
those installs.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    "package,last_vulnerable,first_fixed",
    [("transformers", "5.24.0", "5.25.0")],  # CVE-2026-145808
)
def test_pyproject_declares_security_floor(package, last_vulnerable, first_fixed):
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = [
        req
        for req in map(Requirement, project["project"]["dependencies"])
        if canonicalize_name(req.name) == package and req.marker is None
    ]
    assert declared, f"{package} has no floor in [project].dependencies"
    assert any(last_vulnerable not in req.specifier for req in declared)
    assert all(first_fixed in req.specifier for req in declared)
