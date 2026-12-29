"""tsk-giybp5: the window list carries what the dock's window previews need.

`taos-window list --json` gives short numeric ids; KWin's ScreenShot2 is asked by the window's whole uuid. A window
that asks not to be captured (KWin's excludeFromCapture, where KWin has it) says so in the list.
"""
from __future__ import annotations

from importlib.machinery import SourceFileLoader
from pathlib import Path

NATIVE = Path(__file__).resolve().parents[1] / "native" / "kwin" / "bridge"


def contract_list(window):
    bridge = SourceFileLoader("taos_kwin_bridge_previews", str(NATIVE / "taos-kwin-bridge")).load_module()
    return bridge.contract_list({"windows": [window], "spaces": []})[0]


def test_the_list_carries_kwins_own_window_id():
    uuid = "{0a1b2c3d-1111-2222-3333-444455556666}"
    assert contract_list({"uuid": uuid})["uuid"] == uuid


def test_a_window_that_asks_not_to_be_captured_says_so():
    uuid = "{0a1b2c3d-1111-2222-3333-444455556666}"
    assert contract_list({"uuid": uuid, "no_capture": True})["no_capture"] is True
    assert contract_list({"uuid": uuid})["no_capture"] is False


def test_the_kwin_script_reports_it():
    script = (NATIVE / "bridge.js").read_text(encoding="utf-8")
    assert "no_capture: !!w.excludeFromCapture" in script
    assert '"excludeFromCaptureChanged"' in script
