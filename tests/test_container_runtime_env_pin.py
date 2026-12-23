"""The controller side of the installer's ``TAOS_CONTAINER_RUNTIME`` pin."""
from __future__ import annotations

import logging

import pytest

from tinyagentos.containers import backend as backend_mod


@pytest.fixture(autouse=True)
def _restore_backend(monkeypatch):
    monkeypatch.setattr(backend_mod, "_active_backend", None)


def test_env_pin_wins_and_missing_cli_is_reported(monkeypatch, caplog):
    monkeypatch.setenv("TAOS_CONTAINER_RUNTIME", "docker")
    monkeypatch.setattr("shutil.which", lambda name: "/x/incus" if name == "incus" else None)
    with caplog.at_level(logging.ERROR):
        assert backend_mod.configure_container_runtime(None) == "docker"
    assert backend_mod.get_backend().binary == "docker"  # no fallback to incus
    assert "container runtime 'docker' is unavailable on this host" in caplog.text


def test_env_pin_with_cli_present_is_quiet(monkeypatch, caplog):
    monkeypatch.setenv("TAOS_CONTAINER_RUNTIME", "docker")
    monkeypatch.setattr("shutil.which", lambda name: f"/x/{name}")
    with caplog.at_level(logging.ERROR):
        assert backend_mod.configure_container_runtime(None) == "docker"
    assert "unavailable" not in caplog.text


def test_no_pin_auto_detects(monkeypatch):
    monkeypatch.delenv("TAOS_CONTAINER_RUNTIME", raising=False)
    monkeypatch.setattr("shutil.which", lambda name: "/x/docker" if name == "docker" else None)
    assert backend_mod.configure_container_runtime(None) == "docker"


def test_unknown_pin_is_logged_and_detection_goes_on(monkeypatch, caplog):
    monkeypatch.setenv("TAOS_CONTAINER_RUNTIME", "rkt")
    monkeypatch.setattr("shutil.which", lambda name: "/x/docker" if name == "docker" else None)
    with caplog.at_level(logging.ERROR):
        assert backend_mod.configure_container_runtime(None) == "docker"
    assert "Unknown TAOS_CONTAINER_RUNTIME='rkt'" in caplog.text
