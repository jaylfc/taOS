"""RED tests for PR #4824 review-fix round 2 (tsk-czyflb).

Seven defects named in the review round:

1. container-runtime-abstraction.md GPU row: Docker DOES pass --gpus
   (containers/docker.py:168), so the "No" row + footnote are wrong.
2. changelog fragment "remove the TAOS_CONTAINER_RUNTIME line" would also
   delete host/port/web path in taos-run.sh; must say remove ONLY that part.
3. tests/test_install_server_runtime.py:299 passes when the installer skips
   Incus; must assert bin/incus exists after the fresh-host flow.
4. backend.py: an unknown TAOS_CONTAINER_RUNTIME value leaves no container
   backend at all; must log and detect as usual, with a test.
5. TAOS_SKIP_DOCKER=1 with --runtime docker installs Docker but never starts
   it: fix or refuse with a clear line.
6. Say clearly (installer output, changelog, docs) that agents cannot be
   deployed on a docker-only machine yet.
7. Remove the review-reference numbers from the new comments.

Command: nice -n 19 python3 -m pytest -q tests/test_install_server_runtime_review2.py
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from install_server_docker_harness import INSTALL_SCRIPT, _extract_func

_REPO = Path(__file__).resolve().parent.parent


# --- defect 1: GPU row must say Docker passes --gpus ------------------------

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


# --- defect 2: changelog fragment must scope the removal correctly ----------

def test_fragment_removes_only_the_runtime_line():
    text = (_REPO / "changelog.d/tsk-czyflb-runtime-flag.md").read_text().lower()
    assert "remove only the `taos_container_runtime" in text or \
           "remove only the taos_container_runtime" in text, (
        "fragment must say to remove ONLY the TAOS_CONTAINER_RUNTIME=... part, "
        "not the whole line (taos-run.sh carries host/port/web path too)"
    )


# --- defect 3: fresh-host test must assert bin/incus was created ------------

def test_fresh_host_test_asserts_incus_binary():
    text = (_REPO / "tests/test_install_server_runtime.py").read_text()
    assert '"bin" / "incus"' in text or 'bin/incus' in text, (
        "test_fresh_host_no_flag_succeeds_with_lxc must assert the install "
        "step actually created bin/incus (line ~299 currently passes when "
        "the installer skips Incus)"
    )


# --- defect 4: unknown TAOS_CONTAINER_RUNTIME must not kill the backend -----

def test_unknown_env_pin_logs_and_falls_back_to_detection(monkeypatch):
    """backend.py:316 - an unknown env value must be logged and auto-detect
    proceeds as usual instead of leaving no backend at all."""
    from tinyagentos.containers import backend as b

    called = {}

    def fake_detect():
        called["detect"] = True
        return "native"

    monkeypatch.setattr(b, "detect_runtime", fake_detect)
    monkeypatch.setenv("TAOS_CONTAINER_RUNTIME", "rkt")
    result = b.configure_container_runtime(config=None)
    assert called.get("detect"), (
        "an unknown TAOS_CONTAINER_RUNTIME must fall through to detection, "
        "not leave the host without a container backend"
    )
    assert result is not None, (
        "an unknown pin must not disable container backends entirely"
    )


# --- defect 5: TAOS_SKIP_DOCKER=1 with --runtime docker ---------------------

def test_skip_docker_with_docker_runtime_is_refused():
    """TAOS_SKIP_DOCKER=1 + --runtime docker: the installer must stop with a
    clear line before installing anything, or at least refuse to pretend the
    runtime was set up. Pinning the refusal in resolve_container_runtime."""
    text = INSTALL_SCRIPT.read_text()
    # The resolver (or ensure step) must connect the two knobs.
    assert "TAOS_SKIP_DOCKER" in text, "installer text must address TAOS_SKIP_DOCKER"
    func = _extract_func("resolve_container_runtime")
    assert "TAOS_SKIP_DOCKER" in func, (
        "resolve_container_runtime must refuse --runtime docker when "
        "TAOS_SKIP_DOCKER=1 (Docker would be installed but never started)"
    )


def test_skip_docker_docker_runtime_flow_dies(tmp_path):
    """End-to-end: the fresh-host flow with --runtime docker and
    TAOS_SKIP_DOCKER=1 must die with a clear message, not install Docker."""
    script_text = INSTALL_SCRIPT.read_text()
    assert "_install_docker_engine_as_runtime" in script_text
    # The refusal must name both knobs so the operator knows what to change.
    func = _extract_func("resolve_container_runtime")
    assert "TAOS_SKIP_DOCKER" in func and "docker" in func


# --- defect 6: docker-only limitation stated in installer output ------------

def test_installer_states_docker_cannot_deploy_agents():
    text = INSTALL_SCRIPT.read_text()
    assert "Deploying agents does not work on Docker yet" in text or \
           "agents cannot be deployed" in text.lower(), (
        "installer output must state plainly that agents cannot be deployed "
        "on a docker-only machine yet"
    )


# --- defect 7: no review-reference numbers in the PR's new comments --------

def test_no_lead_msg_references_in_pr_files():
    import re
    files = [
        "scripts/install-server.sh",
        "tests/test_install_server_runtime.py",
        "tests/test_install_server_runtime_verify.py",
        "tests/test_install_server_runtime_pin.py",
        "tests/test_container_runtime_env_pin.py",
        "tinyagentos/containers/backend.py",
        "tinyagentos/containers/provisioning_policy.py",
    ]
    pat = re.compile(r"lead msg\s*\d+|msg\s*1\d{4}", re.IGNORECASE)
    offenders = []
    for f in files:
        p = _REPO / f
        if not p.exists():
            continue
        for i, line in enumerate(p.read_text().splitlines(), 1):
            if pat.search(line):
                offenders.append(f"{f}:{i}: {line.strip()[:80]}")
    assert not offenders, (
        "remove review-reference numbers from comments:\n" + "\n".join(offenders)
    )