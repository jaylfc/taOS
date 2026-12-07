"""Test the taos_menu_core client."""

from __future__ import annotations

import pytest

REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(REPO_ROOT))


class TestMenuCoreClient:
    """Tests for the menu core client."""

    def test_client_can_open_menu(self):
        """The menu core client should be able to open a menu."""
        from taos_menu_core import client
        result = client.open_menu()
        assert result is True

    def test_client_can_close_menu(self):
        """The menu core client should be able to close a menu."""
        from taos_menu_core import client
        result = client.close_menu()
        assert result is True

    def test_client_can_toggle_menu(self):
        """The menu core client should be able to toggle a menu."""
        from taos_menu_core import client
        result = client.toggle_menu()
        assert result is True

    def test_client_has_required_attributes(self):
        """The menu core client should have required attributes."""
        from taos_menu_core import client
        assert hasattr(client, "open_menu")
        assert hasattr(client, "close_menu")
        assert hasattr(client, "toggle_menu")
