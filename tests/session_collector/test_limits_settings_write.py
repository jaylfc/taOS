"""Another program writes the same settings file: no edit of it may be lost,
with or without an atomic swap. All in a temporary home."""
from __future__ import annotations

import errno
import json
import logging
import os

import pytest

from tinyagentos.session_collector import limits_setup, settings_write

from .limits_rig import our_command
from .test_limits_setup import CLAUDE, THEIRS, _read, _write

ANTIGRAVITY = ".gemini/antigravity-cli/settings.json"

pytestmark = pytest.mark.usefixtures("home")

BEFORE = {"statusLine": THEIRS, "theme": "old"}


def _edit(path, theme, how="renamed over"):
    data = json.dumps({"statusLine": THEIRS, "theme": theme})
    if how == "written in place":
        path.write_text(data)
    else:
        (path.parent / "new").write_text(data)
        os.replace(path.parent / "new", path)


def _after_the_check(monkeypatch, then):
    real, done = settings_write._unchanged, []

    def check(target, stamp):
        same = real(target, stamp)
        if not done:
            done.append(1)
            then(target)
        return same

    monkeypatch.setattr(settings_write, "_unchanged", check)


def _no_swap(monkeypatch):
    monkeypatch.setattr(settings_write, "_exchange", lambda one, other: False)


def _swaps(folder) -> bool:
    """Whether this system can swap two files; macOS cannot."""
    one, other = folder / "probe-one", folder / "probe-other"
    one.write_text("1")
    other.write_text("2")
    try:
        return settings_write._exchange(one, other)
    finally:
        one.unlink()
        other.unlink()


def _themes(path):
    """The theme of the settings file and of every file left beside it."""
    return {p.name: json.loads(p.read_text()).get("theme") for p in path.parent.iterdir()}


def _kept(path):
    return [v for k, v in _themes(path).items() if ".taos-kept-" in k]


@pytest.mark.parametrize("how", ["renamed over", "written in place"])
def test_without_a_swap_an_edit_after_the_check_is_not_lost(home, monkeypatch, how):
    path = _write(home, CLAUDE, BEFORE)
    _no_swap(monkeypatch)
    _after_the_check(monkeypatch, lambda t: _edit(t, "edited", how))
    limits_setup.set_up(home)
    now = _read(path)
    assert now["theme"] == "edited"
    assert now["statusLine"]["command"] == our_command(home, "claude")


def test_without_a_swap_what_was_replaced_is_kept_and_named(home, monkeypatch, caplog):
    path = _write(home, CLAUDE, BEFORE)
    _no_swap(monkeypatch)
    with caplog.at_level(logging.WARNING):
        limits_setup.set_up(home)
    assert _read(path)["statusLine"]["command"] == our_command(home, "claude")
    kept, = [p for p in path.parent.iterdir() if p != path]
    assert _read(kept) == BEFORE and str(kept) in caplog.text


@pytest.mark.parametrize("swap", [True, False])
def test_a_file_made_while_we_made_one_is_not_overwritten(home, monkeypatch, swap):
    (home / ".claude").mkdir()
    if not swap:
        _no_swap(monkeypatch)
    _after_the_check(monkeypatch, lambda t: _edit(t, "theirs"))
    limits_setup.set_up(home)
    now = _read(home / CLAUDE)
    assert now["theme"] == "theirs"
    assert now["statusLine"]["command"] == our_command(home, "claude")


def test_without_a_swap_a_file_made_while_ours_was_moving_in_stays(home, monkeypatch):
    path = _write(home, CLAUDE, BEFORE)
    _no_swap(monkeypatch)
    real, done = settings_write._link, []

    def link(one, other):
        if other == path and not done:
            done.append(1)
            _edit(path, "theirs")
        real(one, other)

    monkeypatch.setattr(settings_write, "_link", link)
    limits_setup.set_up(home)
    assert _read(path)["theme"] == "theirs"
    assert _read(path)["statusLine"]["command"] == our_command(home, "claude")
    assert "old" in _kept(path)


class _Stopped(BaseException):
    pass


def test_stopped_in_the_middle_of_a_move_the_settings_come_back(home, monkeypatch):
    path = _write(home, CLAUDE, BEFORE)
    _no_swap(monkeypatch)
    real = settings_write._link

    def link(one, other):
        if other == path:
            raise _Stopped
        real(one, other)

    monkeypatch.setattr(settings_write, "_link", link)
    with pytest.raises(_Stopped):
        limits_setup.set_up(home)
    assert not path.exists()
    monkeypatch.setattr(settings_write, "_link", real)
    limits_setup.set_up(home)
    now = _read(path)
    assert now["theme"] == "old"
    assert now["statusLine"]["command"] == our_command(home, "claude")


def test_without_a_swap_or_hard_links_the_file_is_not_touched(home, monkeypatch, caplog):
    path = _write(home, CLAUDE, BEFORE)
    _no_swap(monkeypatch)

    def link(one, other):
        raise OSError(errno.EPERM, "no links here")

    monkeypatch.setattr(settings_write, "_link", link)
    with caplog.at_level(logging.WARNING):
        limits_setup.set_up(home)
    assert _read(path) == BEFORE and os.listdir(path.parent) == ["settings.json"]
    assert "cannot be changed safely" in caplog.text


@pytest.mark.parametrize("when", ["before the check of the swap", "before the swap back"])
def test_a_second_write_never_costs_the_first(home, monkeypatch, caplog, when):
    if not _swaps(home):
        pytest.skip("this system cannot swap two files; the tests without a swap cover it")
    path = _write(home, CLAUDE, BEFORE)
    _after_the_check(monkeypatch, lambda t: _edit(t, "first"))
    real, calls = settings_write._exchange, []

    def exchange(one, other):
        calls.append(1)
        if when == "before the swap back" and len(calls) == 2:
            _edit(other, "second")
        done = real(one, other)
        if when == "before the check of the swap" and len(calls) == 1:
            _edit(other, "second")
        return done

    monkeypatch.setattr(settings_write, "_exchange", exchange)
    with caplog.at_level(logging.WARNING):
        limits_setup.set_up(home)
    assert {"first", "second"} <= set(_themes(path).values())
    kept = [p for p in path.parent.iterdir() if ".taos-kept-" in p.name]
    assert len(kept) == 1 and str(kept[0]) in caplog.text


def test_a_moved_file_left_beside_a_settings_file_is_named(home, caplog):
    path = _write(home, CLAUDE, BEFORE)
    left = _write(home, ".claude/settings.json.taos-moved", {"theme": "older"})
    with caplog.at_level(logging.WARNING):
        limits_setup.set_up(home)
    assert not left.exists()
    kept, = [p for p in path.parent.iterdir() if ".taos-kept-" in p.name]
    assert _read(kept) == {"theme": "older"} and str(kept) in caplog.text


@pytest.mark.parametrize("swap", [True, False])
def test_a_second_collector_waits_for_its_next_turn(home, monkeypatch, caplog, swap):
    """Two collectors of one home would share the name the old file is moved to."""
    path = _write(home, ANTIGRAVITY, BEFORE)
    if not swap:
        _no_swap(monkeypatch)
    seen = []

    def meanwhile(target):
        # the second collector, in the middle of the write of the first
        with caplog.at_level(logging.WARNING):
            limits_setup.set_up(home)
        seen.append(_themes(target))

    _after_the_check(monkeypatch, meanwhile)
    limits_setup.set_up(home)
    during, = seen
    assert during["settings.json"] == "old"
    assert not [name for name in during if "taos-kept" in name or "taos-moved" in name]
    assert "another collector" in caplog.text
    assert _read(path)["statusLine"]["command"] == our_command(home, "antigravity")


def test_the_lock_of_the_collectors_ends_with_its_holder(home):
    folder = home / ".claude"
    folder.mkdir()
    with settings_write.one_collector(folder):
        with pytest.raises(settings_write._Leave):
            with settings_write.one_collector(folder):
                pass
    with settings_write.one_collector(folder):
        pass
    assert os.listdir(folder) == []
