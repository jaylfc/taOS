# SPDX-License-Identifier: AGPL-3.0-or-later
"""The `beam_*` keys: which orbs with beams the screensaver draws. Set with `taos-power set`, read by the
screensaver (native/scene/saver/poweroled.cpp) and by the Settings app.
"""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "native" / "kwin" / "power"))
from taos_power import settings  # noqa: E402

SWITCHES = {"beam_gpu": True, "beam_ram": True, "beam_disk": True, "beam_net": False, "beam_core": True}


def test_without_a_file_the_defaults_are_those_of_the_picture(tmp_path):
    values, error = settings.load(str(tmp_path / "power.json"))
    assert error is None
    assert values["beam_cpu"] == "one"
    assert {key: values[key] for key in SWITCHES} == SWITCHES


@pytest.mark.parametrize("typed, stored", [("one", "one"), ("Cores", "cores"), ("off", "off")])
def test_the_processor_takes_three_words(tmp_path, typed, stored):
    path = str(tmp_path / "power.json")
    settings.store("display_off", 30, path)
    settings.store("beam_cpu", settings.parse("beam_cpu", typed), path)
    values, error = settings.load(path)
    assert (values["beam_cpu"], values["display_off"], error) == (stored, 30, None)


@pytest.mark.parametrize("typed", ["on", "all", "", "1"])
def test_any_other_word_is_refused(typed):
    with pytest.raises(ValueError, match="one, cores, off"):
        settings.parse("beam_cpu", typed)


@pytest.mark.parametrize("key", sorted(SWITCHES))
def test_the_others_are_switches(key):
    assert settings.parse(key, "on") is True
    assert settings.parse(key, "off") is False
    with pytest.raises(ValueError):
        settings.parse(key, "cores")


@pytest.mark.parametrize("bad", [True, 3, None, ["one"], {"a": 1}, "all"])
def test_a_value_that_is_not_understood_is_the_default_and_is_told(tmp_path, bad):
    path = tmp_path / "power.json"
    settings.write_atomic(str(path), {"beam_cpu": bad, "beam_net": True})
    values, error = settings.load(str(path))
    assert values["beam_cpu"] == "one" and values["beam_net"] is True
    assert "beam_cpu" in error
