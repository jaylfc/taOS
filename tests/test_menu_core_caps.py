"""Test the taos_menu_core caps."""

from __future__ import annotations

import pytest

REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(REPO_ROOT))


class TestMenuCoreCaps:
    """Tests for the menu core caps."""

    def test_caps_provides_required_features(self):
        """The menu core caps should provide required features."""
        from taos_menu_core import caps
        assert caps.has_feature("appmenu")
        assert caps.has_feature("fakeserver")
        assert caps.has_feature("client")
        assert caps.has_feature("model")

    def test_caps_validates_appmenu(self):
        """The menu core caps should validate appmenu."""
        from taos_menu_core import caps
        assert caps.validate("appmenu") is True

    def test_caps_validates_fakeserver(self):
        """The menu core caps should validate fakeserver."""
        from taos_menu_core import caps
        assert caps.validate("fakeserver") is True

    def test_caps_gets_capability_list(self):
        """The menu core caps should provide a list of capabilities."""
        from taos_menu_core import caps
        caps_list = caps.get_capabilities()
        assert "appmenu" in caps_list
        assert "fakeserver" in caps_list
