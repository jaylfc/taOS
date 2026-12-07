"""Test the taos_menu_core fake server."""

from __future__ import annotations

import pytest

REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(REPO_ROOT))


class TestMenuCoreFakeServer:
    """Tests for the menu core fake server."""

    def test_fake_server_responds_to_open(self):
        """The menu core fake server should respond to open requests."""
        from taos_menu_core import fakeserver
        result = fakeserver.open()
        assert result is True

    def test_fake_server_responds_to_close(self):
        """The menu core fake server should respond to close requests."""
        from taos_menu_core import fakeserver
        result = fakeserver.close()
        assert result is True

    def test_fake_server_responds_to_toggle(self):
        """The menu core fake server should respond to toggle requests."""
        from taos_menu_core import fakeserver
        result = fakeserver.toggle()
        assert result is True

    def test_fake_server_has_required_methods(self):
        """The menu core fake server should have required methods."""
        from taos_menu_core import fakeserver
        assert hasattr(fakeserver, "open")
        assert hasattr(fakeserver, "close")
        assert hasattr(fakeserver, "toggle")
