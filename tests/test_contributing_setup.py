"""The contributor setup path in CONTRIBUTING.md must match the repo layout.

Regression test for card tsk-uhks7t: the setup block used to `cd tinyagentos`
(where there is no pyproject.toml, so `uv sync` fails) and omitted the dev
dependency group, and the stated Python floor (3.10) contradicted
pyproject.toml's requires-python (>=3.11,<3.15).
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONTRIBUTING = REPO / "CONTRIBUTING.md"
PYPROJECT = REPO / "pyproject.toml"


def _setup_block() -> str:
    text = CONTRIBUTING.read_text(encoding="utf-8")
    m = re.search(
        r"## Getting Started for Contributors.*?```bash\n(.*?)```",
        text,
        re.DOTALL,
    )
    assert m, "CONTRIBUTING.md has no 'Getting Started for Contributors' bash block"
    return m.group(1)


def test_setup_clones_and_enters_the_repo_root() -> None:
    block = _setup_block()
    assert "git clone https://github.com/jaylfc/taOS.git" in block
    assert "cd taOS" in block
    # tinyagentos/ is a package dir with no pyproject.toml; uv sync must run
    # at the repo root where pyproject.toml lives.
    assert "cd tinyagentos" not in block


def test_setup_syncs_the_dev_group() -> None:
    block = _setup_block()
    assert re.search(r"uv sync(\s|--)", block), "setup must run uv sync"
    # The dev group (pytest et al) lives in [dependency-groups], so plain
    # `uv sync` alone does not install the test tooling. `dev` is NOT an
    # optional-dependencies extra (uv sync --extra dev fails), it is a group.
    assert "uv sync --group dev" in block


def test_setup_builds_the_desktop_spa() -> None:
    block = _setup_block()
    assert "npm install" in block and "npm run build" in block


def test_python_floor_matches_pyproject() -> None:
    requires = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))[
        "project"
    ]["requires-python"]
    m = re.search(r">=(\d+)\.(\d+)", requires)
    assert m, f"cannot parse floor from requires-python {requires!r}"
    floor = f"Python {m.group(1)}.{m.group(2)}"
    text = CONTRIBUTING.read_text(encoding="utf-8")
    assert floor in text, (
        f"CONTRIBUTING.md does not state the pyproject floor {floor!r} "
        f"(requires-python is {requires!r})"
    )