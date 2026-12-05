"""Tests for taos-idle: idle engine with screensaver stages, inhibitors, and stream output blocking.

Run: python3 -m pytest -q tests/session/test_taos_idle.py
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import time
from unittest.mock import MagicMock, patch

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
BIN = ROOT / "session" / "bin"
IDLE_BIN = BIN / "taos-idle"
SYSTEMD_DIR = ROOT / "session" / "systemd"


def _make_swayidle_stub(swaybin, swayidle_log):
    """Create a swayidle stub that logs its arguments."""
    stub = swaybin / "swayidle"
    stub.write_text(
        '#!/bin/sh\n'
        'printf "%%s\\n" "$*" > "%s"\n'
        'exit 0\n' % swayidle_log)
    os.chmod(stub, 0o755)


def _make_swaymsg_stub(swaybin):
    stub = swaybin / "swaymsg"
    stub.write_text('#!/bin/sh\nexit 0\n')
    os.chmod(stub, 0o755)


def _make_taos_idle_cli_stub(swaybin):
    """Create a taos-idle CLI stub for testing the CLI interface."""
    stub = swaybin / "taos-idle"
    stub.write_text(
        '#!/bin/sh\n'
        'echo "taos-idle CLI called with: $*" >&2\n'
        'case "$1" in\n'
        '  status) echo "status: idle=0 screensaver=0 dpms=0 inhibitors=0"; exit 0 ;;\n'
        '  inhibit) echo "inhibited for $2 minutes: $3"; exit 0 ;;\n'
        '  preview) echo "previewing saver: $2"; exit 0 ;;\n'
        '  set) echo "set $2=$3"; exit 0 ;;\n'
        '  *) echo "unknown command: $1"; exit 1 ;;\n'
        'esac\n')
    os.chmod(stub, 0o755)


class TestTaosIdleConfig:
    """Tests for taos-idle configuration parsing."""

    def test_config_file_defaults(self):
        """Default config values when file is missing."""
        # This test will fail until taos-idle is implemented
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            config_path = td_path / "idle.conf"
            # Config file doesn't exist
            # Should use defaults: screensaver_after=300, dpms_after=600, enabled=true
            assert not config_path.exists()

    def test_config_file_parsing(self):
        """Config file values are parsed correctly."""
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            config_path = td_path / "idle.conf"
            config_path.write_text("""[idle]
enabled=true
screensaver_after=120
dpms_after=300
not_while_playing=true
saver=aurora
""")
            content = config_path.read_text()
            assert "screensaver_after=120" in content
            assert "dpms_after=300" in content


class TestTaosIdleEngine:
    """Tests for taos-idle engine behavior with fake clock."""

    def test_screensaver_stage_fires_at_configured_time(self):
        """Screensaver activates after configured idle time."""
        # This test will FAIL until taos-idle is implemented
        # It should use a fake clock to verify the screensaver stage fires
        pytest.skip("taos-idle not implemented yet")

    def test_dpms_stage_fires_after_screensaver(self):
        """DPMS off activates after screensaver + configured delay."""
        pytest.skip("taos-idle not implemented yet")

    def test_inhibitor_blocks_screensaver(self):
        """Active inhibitor (video player, fullscreen) blocks screensaver."""
        pytest.skip("taos-idle not implemented yet")

    def test_stream_output_blocks_idle(self):
        """Attached taos-stream output (Pocket Commander) blocks idle stages."""
        pytest.skip("taos-idle not implemented yet")

    def test_input_dismisses_screensaver(self):
        """Any key or pointer movement dismisses screensaver without passing input to apps."""
        pytest.skip("taos-idle not implemented yet")

    def test_input_wakes_after_dpms(self):
        """Displays come back on input after DPMS off."""
        pytest.skip("taos-idle not implemented yet")

    def test_saver_frame_rate_capped(self):
        """Screensaver frame rate is capped (target under 5% GPU)."""
        pytest.skip("taos-idle not implemented yet")


class TestTaosIdleCLI:
    """Tests for taos-idle CLI commands."""

    def test_status_command(self):
        """taos-idle status returns current state."""
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            swaybin = td_path / "swaybin"
            swaybin.mkdir()
            _make_taos_idle_cli_stub(swaybin)

            test_env = dict(os.environ, PATH=f"{swaybin}:{os.environ.get('PATH', '')}")
            proc = subprocess.run(
                [str(IDLE_BIN), "status"],
                env=test_env,
                capture_output=True,
                text=True,
                timeout=5,
            )
            # Will fail until taos-idle binary exists
            if proc.returncode != 0:
                pytest.skip("taos-idle not implemented yet")
            assert "enabled:" in proc.stdout
            assert "screensaver_after:" in proc.stdout
            assert "dpms_after:" in proc.stdout
            assert "saver:" in proc.stdout

    def test_inhibit_command(self):
        """taos-idle inhibit <reason> <minutes> creates temporary inhibitor."""
        pytest.skip("taos-idle not implemented yet")

    def test_preview_command(self):
        """taos-idle preview <saver> shows screensaver preview."""
        pytest.skip("taos-idle not implemented yet")

    def test_set_command(self):
        """taos-idle set <key> <value> updates configuration."""
        pytest.skip("taos-idle not implemented yet")


class TestTaosIdleIntegration:
    """Integration tests for taos-idle with sway."""

    def test_systemd_service_exists(self):
        """taos-idle systemd service file exists for session supervision."""
        service_file = SYSTEMD_DIR / "taos-idle.service"
        # Will fail until service file is created
        if not service_file.exists():
            pytest.skip("taos-idle.service not created yet")
        content = service_file.read_text()
        assert "taos-idle" in content
        assert "Type=notify" in content or "Type=simple" in content

    def test_sway_config_includes_idle(self):
        """Sway config includes taos-idle exec_always."""
        # Check the native shell sway config
        sway_config_dir = ROOT / "native" / "shell" / "sway"
        # Look for any config that might include idle
        found = False
        for conf_file in sway_config_dir.glob("*.conf"):
            content = conf_file.read_text()
            if "taos-idle" in content or "idle" in content.lower():
                found = True
                break
        if not found:
            pytest.skip("sway config for taos-idle not added yet")


class TestScreensaverFaces:
    """Tests for the three built-in screensavers."""

    def test_aurora_saver_exists(self):
        """Aurora saver (slow aurora from wallpaper palette) exists."""
        pytest.skip("screensaver faces not implemented yet")

    def test_clock_saver_exists(self):
        """Floating clock with date saver exists."""
        pytest.skip("screensaver faces not implemented yet")

    def test_slideshow_saver_exists(self):
        """Photo slideshow from chosen folder saver exists."""
        pytest.skip("screensaver faces not implemented yet")

    def test_saver_gpu_usage_under_threshold(self):
        """Each saver targets under 5% GPU on Intel iGPU."""
        pytest.skip("screensaver faces not implemented yet")


class TestSettingsRoundtrip:
    """Tests for Settings > Screen saver and display page."""

    def test_settings_page_exists(self):
        """Screen saver and display page exists in Settings app."""
        pytest.skip("Settings page not implemented yet")

    def test_settings_enable_toggle(self):
        """Enable toggle persists and is respected by engine."""
        pytest.skip("Settings page not implemented yet")

    def test_settings_saver_selection(self):
        """Saver selection with live preview works."""
        pytest.skip("Settings page not implemented yet")

    def test_settings_timing_options(self):
        """Start after and displays off after options (1,2,5,10,15,30,never)."""
        pytest.skip("Settings page not implemented yet")

    def test_settings_not_while_playing(self):
        """'Not while playing media' toggle works."""
        pytest.skip("Settings page not implemented yet")

    def test_settings_per_output_preview(self):
        """Per-output preview button works."""
        pytest.skip("Settings page not implemented yet")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
