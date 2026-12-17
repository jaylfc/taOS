"""RED tests for the first-run setup mode (fix round item 2, lead msg 10052).

A fresh install must start the controller in a LOCAL setup mode: bound to
127.0.0.1 only, so the Setup app and the TUI can reach the API and nothing else
can. On complete: mode controller -> normal bind + enable; mode join -> stop +
disable the controller.

The mode is carried in the TAOS_SETUP_MODE environment variable. The firstboot
script (distro side) installs a systemd drop-in that sets TAOS_SETUP_MODE=local
and starts the controller in that mode; the complete route clears it.
"""
from __future__ import annotations

import importlib

import pytest


@pytest.fixture
def setup_mode():
    import tinyagentos.setup_mode as sm
    return sm


class TestSetupModeDetection:
    def test_local_when_env_set(self, setup_mode, monkeypatch):
        monkeypatch.setenv("TAOS_SETUP_MODE", "local")
        assert setup_mode.setup_mode_active() is True

    def test_not_local_when_env_unset(self, setup_mode, monkeypatch):
        monkeypatch.delenv("TAOS_SETUP_MODE", raising=False)
        assert setup_mode.setup_mode_active() is False

    def test_not_local_when_env_other(self, setup_mode, monkeypatch):
        monkeypatch.setenv("TAOS_SETUP_MODE", "normal")
        assert setup_mode.setup_mode_active() is False

    def test_local_bind_host_is_loopback(self, setup_mode):
        assert setup_mode.local_bind_host() == "127.0.0.1"

    def test_bind_host_local_is_loopback(self, setup_mode, monkeypatch):
        monkeypatch.setenv("TAOS_SETUP_MODE", "local")
        assert setup_mode.server_bind_host("0.0.0.0") == "127.0.0.1"

    def test_bind_host_normal_is_configured(self, setup_mode, monkeypatch):
        monkeypatch.delenv("TAOS_SETUP_MODE", raising=False)
        assert setup_mode.server_bind_host("0.0.0.0") == "0.0.0.0"

    def test_bind_host_normal_respects_explicit_host(self, setup_mode, monkeypatch):
        monkeypatch.delenv("TAOS_SETUP_MODE", raising=False)
        assert setup_mode.server_bind_host("192.168.1.10") == "192.168.1.10"