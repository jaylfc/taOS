"""Test the taos_menu_core model."""

from __future__ import annotations

import pytest

REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(REPO_ROOT))


class TestMenuCoreModel:
    """Tests for the menu core model."""

    def test_model_provides_menu_items(self):
        """The menu core model should provide menu items."""
        from taos_menu_core import model
        items = model.get_menu_items()
        assert len(items) > 0

    def test_model_provides_app_menus(self):
        """The menu core model should provide application menus."""
        from taos_menu_core import model
        menus = model.get_app_menus()
        assert len(menus) > 0

    def test_model_updates_on_change(self):
        """The menu core model should update when menu state changes."""
        from taos_menu_core import model
        model.refresh()
        assert model.is_updated()
