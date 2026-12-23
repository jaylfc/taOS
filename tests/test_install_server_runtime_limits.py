"""The installer's runtime choice: what the documents promise and what a bad choice does."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from install_server_docker_harness import INSTALL_SCRIPT
from test_install_server_runtime import _run_resolution

_REPO = Path(__file__).resolve().parent.parent


# --- GPU row must say Docker passes --gpus ------------------------

def test_matrix_gpu_row_docker_supported():
    text = (_REPO / "docs/design/container-runtime-abstraction.md").read_text()
    row = "| GPU passthrough in the backend"
    assert row in text
    for line in text.splitlines():
        if line.startswith(row):
            # Docker column must not say "No"; the footnote must not claim
            # docker.py ignores devices.
            assert "No" not in line.split("|")[3], (
                f"GPU row still marks Docker unsupported: {line!r}"
            )
            return
    pytest.fail("GPU passthrough matrix row not found")


def test_matrix_gpu_footnote_matches_docker_py():
    text = (_REPO / "docs/design/container-runtime-abstraction.md").read_text()
    docker_py = (_REPO / "tinyagentos/containers/docker.py").read_text()
    assert '"--gpus"' in docker_py, "sanity: docker.py really does pass --gpus"
    assert "accepts `devices` but ignores it" not in text, (
        "footnote still claims docker.py ignores devices/never passes --gpus"
    )


# --- TAOS_SKIP_DOCKER=1 with --runtime docker ------------------------------

@pytest.mark.skipif(os.name != "posix", reason="bash-only test")
@pytest.mark.parametrize("skip, refused", [("1", True), ("0", False)])
def test_docker_runtime_with_docker_setup_skipped_is_refused(monkeypatch, skip, refused):
    """Docker would be installed and never started, so the real resolver stops."""
    monkeypatch.setenv("TAOS_SKIP_DOCKER", skip)
    proc = _run_resolution(["--runtime", "docker"], avail="docker")
    assert (proc.returncode != 0) is refused, proc.stderr
    assert ("Unset TAOS_SKIP_DOCKER" in proc.stderr) is refused


# --- docker-only limitation stated in installer output ------------

def test_installer_states_docker_cannot_deploy_agents():
    text = INSTALL_SCRIPT.read_text()
    assert "Deploying agents does not work on Docker yet" in text or \
           "agents cannot be deployed" in text.lower(), (
        "installer output must state plainly that agents cannot be deployed "
        "on a docker-only machine yet"
    )
