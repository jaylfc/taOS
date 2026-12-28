"""Static checks for .github/workflows/install-e2e.yml.

The workflow itself only proves anything on real GitHub runners; these checks
stop it silently losing a matrix cell, a trigger, an assertion or an action pin.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "install-e2e.yml"
SHA_USE = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
PATHS = {"scripts/install*.sh", "install.sh", ".github/workflows/install-e2e.yml"}


def _load() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _job() -> dict:
    return _load()["jobs"]["install-e2e"]


def _run_text() -> str:
    return "\n".join(s.get("run", "") for s in _job()["steps"])


def test_matrix_is_six_cells_across_both_architectures() -> None:
    cells = _job()["strategy"]["matrix"]["include"]
    got = {(c["os_name"].split(" (")[0] + " " + c["os_name"].split("(")[1].rstrip(")"), c["runner"]) for c in cells}
    assert len(cells) == 6
    assert got == {
        (f"{os_name}", runner)
        for os_name in ("Debian 13 trixie", "Debian 12 bookworm", "Ubuntu 24.04 noble")
        for runner in ("ubuntu-24.04", "ubuntu-24.04-arm")
    }
    assert _job()["strategy"]["fail-fast"] is False


def test_debian_rows_use_clean_images_and_ubuntu_runs_on_the_vm() -> None:
    images = {c["os_name"]: c["image"] for c in _job()["strategy"]["matrix"]["include"]}
    assert images["Debian 13 (trixie)"] == "debian:trixie"
    assert images["Debian 12 (bookworm)"] == "debian:bookworm"
    assert images["Ubuntu 24.04 (noble)"] == ""


def test_triggers() -> None:
    data = _load()
    on = data.get("on") or data[True]
    assert set(on["pull_request"]["paths"]) == PATHS
    assert set(on["push"]["paths"]) == PATHS
    assert set(on["push"]["branches"]) == {"dev", "master"}
    assert on["schedule"] and on["schedule"][0]["cron"]
    assert "workflow_dispatch" in on


def test_permissions_are_read_only() -> None:
    assert _load()["permissions"] == {"contents": "read"}


def test_every_action_is_sha_pinned() -> None:
    uses = [s["uses"] for s in _job()["steps"] if "uses" in s]
    assert uses, "expected at least the checkout step"
    for u in uses:
        assert SHA_USE.match(u), f"not a full 40-char SHA pin: {u}"


def test_runs_the_real_installer_against_the_checkout() -> None:
    text = _run_text()
    assert "sh scripts/install-server.sh" in text
    assert "TAOS_REPO=file://" in text
    assert "TAOS_BRANCH=e2e-under-test" in text
    assert "TAOS_SKIP_QMD=1" in text
    assert "TAOS_SERVICE=system" in text


def test_assertions_present() -> None:
    text = _run_text()
    assert "systemctl is-active tinyagentos.service" in text
    assert "http://127.0.0.1:6969/api/health" in text
    assert "seq 1 60" in text and "sleep 2" in text  # ~2 minute retry window
    assert "docker compose version" in text


def test_docker_failure_markers_are_asserted() -> None:
    text = _run_text()
    assert "docker info" in text
    assert "Docker Compose v2 is unavailable" in text
    assert "rolling back the partial repo config" in text
