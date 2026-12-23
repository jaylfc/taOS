"""The worker venv the installer builds must hold every package the worker
code imports.

setup_python_venv installs a hand-written package list, not the project's
dependencies. update_check.py started importing `packaging` and the list was
never updated, so every freshly installed worker crashed on start
(ModuleNotFoundError: No module named 'packaging.version') and systemd
restarted it forever. This test reads the worker package's imports and fails
when one is missing from the installer's list.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install-worker.sh"
WORKER_DIR = REPO_ROOT / "tinyagentos" / "worker"

# Import name -> pip distribution name, where they differ.
DIST_NAME = {"PIL": "pillow", "yaml": "pyyaml"}
# Modules that never run in the Linux worker venv: the macOS / desktop tray.
NOT_IN_WORKER_VENV = {"tray.py"}


def _installer_packages() -> set[str]:
    text = INSTALL_SCRIPT.read_text()
    start = text.index("setup_python_venv() {")
    body = text[start:]
    m = re.search(r"\./\.venv/bin/pip install --quiet \\\n((?:\s+\S+ ?\\?\n)+)", body)
    assert m, "setup_python_venv package list not found"
    return {line.strip().rstrip("\\").strip().lower() for line in m.group(1).splitlines() if line.strip()}


def _required_imports() -> dict[str, str]:
    """Top-level third-party imports not guarded by try/except ImportError."""
    required: dict[str, str] = {}
    for path in sorted(WORKER_DIR.rglob("*.py")):
        if path.name in NOT_IN_WORKER_VENV:
            continue
        tree = ast.parse(path.read_text())
        guarded: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Try):
                # Only the try body is optional; except/else/finally run.
                for stmt in node.body:
                    for inner in ast.walk(stmt):
                        guarded.add(id(inner))
        for node in ast.walk(tree):
            if id(node) in guarded:
                continue
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top in sys.stdlib_module_names or top == "tinyagentos":
                    continue
                required.setdefault(top, str(path.relative_to(REPO_ROOT)))
    return required


def test_installer_venv_has_every_package_the_worker_imports():
    packages = _installer_packages()
    missing = {
        mod: where
        for mod, where in _required_imports().items()
        if DIST_NAME.get(mod, mod).lower() not in packages
    }
    assert not missing, (
        "worker imports missing from install-worker.sh setup_python_venv: "
        f"{missing}"
    )


def test_installer_venv_has_websockets_for_the_worker_link():
    """link_ws.py imports websockets inside try/except only to pick the client
    API version; the worker link cannot open without it."""
    assert "websockets" in _installer_packages()


def test_installer_venv_has_cryptography_for_the_controller_pin():
    """pairing.py and link.py use tinyagentos.hub.identity, which imports it;
    the scan above does not follow our own modules."""
    assert "cryptography" in _installer_packages()


def test_imports_in_except_blocks_are_still_checked(monkeypatch, tmp_path):
    """Only the try body is optional; an import in an except/else/finally
    block runs on the normal path and must be in the venv list."""
    pkg = tmp_path / "worker"
    pkg.mkdir()
    (pkg / "m.py").write_text(
        "try:\n    import optional_mod\nexcept ImportError:\n    import fallback_mod\n"
        "else:\n    import else_mod\nfinally:\n    import finally_mod\n"
    )
    monkeypatch.setattr(sys.modules[__name__], "WORKER_DIR", pkg)
    monkeypatch.setattr(sys.modules[__name__], "REPO_ROOT", tmp_path)
    found = set(_required_imports())
    assert "optional_mod" not in found
    assert {"fallback_mod", "else_mod", "finally_mod"} <= found, found
