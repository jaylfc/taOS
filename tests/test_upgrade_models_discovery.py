"""Upgrade: models left under the old install-tree models dir stay discoverable.

Before the models_root move, models_root() defaulted to <tree>/models under the
install tree (Path(__file__).parents[2] of tinyagentos/installers/model_paths.py).
Models now live under the data dir (or ~/models via TAOS_MODELS_ROOT), but model
files placed at <tree>/models by a previous install must still surface in
GET /api/models downloaded_files. The legacy location is scanned read-only: it
is never created and never written to, so read-only release trees stay untouched.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "tinyagentos"

_MODEL_FILENAME = "old-install-tree-model.gguf"

_DRIVER = """import json
import os
import sys
from pathlib import Path

# The controller package under test lives in the fake install tree; make it
# importable ahead of anything else so model_paths.__file__ resolves into the
# tree and its legacy <tree>/models dir is the one scanned.
sys.path.insert(0, os.environ["TAOS_PKG_ROOT"])

from tinyagentos.app import create_app
from fastapi.testclient import TestClient

app = create_app(data_dir=Path(os.environ["TAOS_DATA_DIR"]))
app.state.auth.setup_user("admin", "Test Admin", "", "testpass")
_rec = app.state.auth.find_user("admin")
_token = app.state.auth.create_session(user_id=_rec["id"], long_lived=True)

with TestClient(app, cookies={"taos_session": _token}) as client:
    response = client.get("/api/models")
    print(json.dumps({
        "status_code": response.status_code,
        "files": [f["filename"] for f in response.json().get("downloaded_files", [])],
    }))
"""


def _copy_package(tree: Path) -> None:
    shutil.copytree(
        REPO_ROOT / PACKAGE, tree / PACKAGE,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )


def _run_controller_from_tree(tree: Path, data_dir: Path) -> subprocess.CompletedProcess:
    driver = tree / "scan_models.py"
    driver.write_text(_DRIVER, encoding="utf-8")
    env = os.environ.copy()
    env["TAOS_DATA_DIR"] = str(data_dir)
    env["TAOS_PKG_ROOT"] = str(tree)
    env.pop("TAOS_MODELS_ROOT", None)
    return subprocess.run(
        [sys.executable, str(driver)],
        env=env,
        cwd=str(tree),
        capture_output=True,
        text=True,
        timeout=240,
    )


@pytest.mark.timeout(300)
def test_models_under_legacy_install_tree_location_are_discovered(tmp_path: Path) -> None:
    tree = tmp_path / "install"
    _copy_package(tree)

    # A model placed under the old install-tree models root by a previous
    # install (models_root() used to default to <tree>/models).
    legacy_models = tree / "models"
    legacy_models.mkdir()
    (legacy_models / _MODEL_FILENAME).write_bytes(b"x" * 100)

    data_dir = tmp_path / "data"
    data_dir.mkdir()

    result = _run_controller_from_tree(tree, data_dir)

    assert result.returncode == 0, (
        "controller did not start from the fake install tree:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )
    payload = json.loads(result.stdout)
    assert payload["status_code"] == 200, payload
    assert _MODEL_FILENAME in payload["files"], (
        f"model under the legacy install-tree location was not discovered: {payload['files']}"
    )
