#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The `oled` key of the power settings (commit 3, tsk-mkyz5b): a bool, default true, settable with
`taos-power set oled on|off`, and a missing or unreadable file reads as on. Plain Python, no pytest: run with
`python3 tests/test_power_settings_oled.py` from native/kwin/power."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from taos_power import settings  # noqa: E402


def test_oled_is_a_known_bool_key():
    assert settings.KINDS.get("oled") == "bool", "oled must be a known bool key"
    assert settings.DEFAULTS.get("oled") is True, "oled defaults to true"


def test_parse_oled_on_off():
    assert settings.parse("oled", "on") is True
    assert settings.parse("oled", "off") is False
    assert settings.parse("oled", "true") is True
    assert settings.parse("oled", "false") is False
    try:
        settings.parse("oled", "maybe")
        raise AssertionError("oled takes on or off only")
    except ValueError:
        pass


def test_load_oled_default_and_set():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "power.json")
        # A missing file reads as on.
        values, err = settings.load(path)
        assert values["oled"] is True, "a missing file reads oled as on"
        assert err is None
        # A set value is read back.
        settings.store("oled", False, path)
        values, err = settings.load(path)
        assert values["oled"] is False, "oled off is read back"
        assert err is None
        # An invalid value reads as the default (on).
        with open(path, "w") as f:
            f.write('{"oled": "not-a-bool"}')
        values, err = settings.load(path)
        assert values["oled"] is True, "an invalid oled reads as on"


def test_store_oled_keeps_other_keys():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "power.json")
        settings.store("display_off", 30, path)
        settings.store("oled", False, path)
        values, err = settings.load(path)
        assert values["display_off"] == 30, "store keeps other keys"
        assert values["oled"] is False


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for fn in fns:
        try:
            fn()
            print("PASS", fn.__name__)
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("FAIL", fn.__name__, type(e).__name__, e)
    sys.exit(1 if failed else 0)