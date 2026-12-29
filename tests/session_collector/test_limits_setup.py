"""Putting the status line into the tools' settings and taking it out again,
all in a temporary home."""
from __future__ import annotations

import json
import logging
import os
import stat

import pytest

from tinyagentos.session_collector import limits_setup, settings_write

from .limits_rig import our_command, run_line, share, state

pytestmark = pytest.mark.usefixtures("home")

CLAUDE = ".claude/settings.json"
AGY = ".gemini/antigravity-cli/settings.json"
THEIRS = {"type": "command", "command": "printf theirs", "padding": 2}
OTHER = {"env": {"A": "ü", "n": 1.0}, "big": 12345678901234567890, "list": [None, True, "x\ud800"]}


def _write(home, name, data, mode=0o640):
    path = home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    path.chmod(mode)
    return path


def _read(path):
    return json.loads(path.read_text())


def _files(home):
    return sorted(str(p.relative_to(home)) for p in home.rglob("*") if not p.is_dir())


def test_no_tool_installed_makes_nothing(home):
    limits_setup.set_up(home)
    limits_setup.take_away(home)
    assert list(home.iterdir()) == []


def test_no_settings_file(home):
    (home / ".claude").mkdir()
    limits_setup.set_up(home)
    path = home / CLAUDE
    assert _read(path) == {"statusLine": {"type": "command",
                                          "command": our_command(home, "claude")}}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert (share(home) / "limits_line.py").read_bytes() == limits_setup.SCRIPT.read_bytes()
    assert stat.S_IMODE(share(home).stat().st_mode) == 0o700
    assert not (home / ".gemini").exists()
    limits_setup.take_away(home)
    assert _read(path) == {}


@pytest.mark.parametrize("before", [
    OTHER, {**OTHER, "statusLine": THEIRS}, {**OTHER, "statusLine": None},
])
def test_set_up_and_back(home, before):
    path = _write(home, CLAUDE, before)
    limits_setup.set_up(home)
    now = _read(path)
    line = now.pop("statusLine")
    assert line["command"] == our_command(home, "claude")
    assert line.get("padding") == (before.get("statusLine") or {}).get("padding")
    assert now == {k: v for k, v in before.items() if k != "statusLine"}
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    limits_setup.take_away(home)
    assert _read(path) == before
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert _files(home) == [CLAUDE]  # and our files are gone


def test_set_up_twice_never_chains_to_itself(home):
    path = _write(home, CLAUDE, {"statusLine": THEIRS})
    limits_setup.set_up(home)
    first = path.stat().st_mtime_ns
    limits_setup.set_up(home)
    assert path.stat().st_mtime_ns == first
    assert _read(share(home) / "before-claude.json") == {"statusLine": THEIRS}


def test_the_line_set_up_runs_theirs(home):
    path = _write(home, CLAUDE, {"statusLine": THEIRS})
    limits_setup.set_up(home)
    done = run_line(home, script=share(home) / "limits_line.py")
    assert done.stdout == b"theirs" and state(home).is_dir()
    assert _read(path)["statusLine"]["command"].startswith("python3 ")
    limits_setup.take_away(home)
    assert not list(state(home).glob("*"))


@pytest.mark.parametrize("before,stack", [
    ({}, True), ({"statusLine": {"type": "command", "command": ""}}, True),
    ({"statusLine": {"command": "printf x"}}, None),
    ({"statusLine": {"command": "printf x", "stack_with_default": False}}, False),
    ({"statusLine": {"command": "printf x", "stack_with_default": True}}, True),
])
def test_antigravity_keeps_its_own_stacking(home, before, stack):
    path = _write(home, AGY, before)
    limits_setup.set_up(home)
    line = _read(path)["statusLine"]
    assert line["command"] == our_command(home, "antigravity")
    assert line.get("stack_with_default") is stack
    limits_setup.take_away(home)
    assert _read(path) == before


def test_antigravity_line_switched_off_stays_off(home):
    off = {"statusLine": {"command": "printf x", "enabled": False}}
    path = _write(home, AGY, off)
    limits_setup.set_up(home)
    line = _read(path)["statusLine"]
    assert (line["enabled"], line["stack_with_default"]) == (True, True)
    assert run_line(home, "antigravity", script=share(home) / "limits_line.py").stdout == b""
    limits_setup.take_away(home)
    assert _read(path) == off


@pytest.mark.parametrize("text", ["{not json", "[1]", '{"a": NaN}', '{"statusLine": "text"}'])
def test_a_file_that_is_not_understood_is_left_alone(home, text, caplog):
    path = _write(home, CLAUDE, text)
    with caplog.at_level(logging.WARNING):
        limits_setup.set_up(home)
        limits_setup.set_up(home)
    assert path.read_text() == text
    assert len([r for r in caplog.records if "status line" in r.getMessage()]) == 1


def test_a_symbolic_link_is_left_alone(home, tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text('{"a": 1}')
    (home / ".claude").mkdir()
    (home / CLAUDE).symlink_to(target)
    limits_setup.set_up(home)
    assert (home / CLAUDE).is_symlink() and target.read_text() == '{"a": 1}'


def test_another_tool_goes_on_when_one_cannot_be_done(home):
    _write(home, CLAUDE, "{broken")
    agy = _write(home, AGY, {})
    limits_setup.set_up(home)
    assert _read(agy)["statusLine"]["command"] == our_command(home, "antigravity")


def test_never_raises(home):
    _write(home, CLAUDE, {})
    (home / ".local").write_text("a file")
    limits_setup.set_up(home)
    limits_setup.take_away(home)
    assert _read(home / CLAUDE) == {}


def _rewriting(monkeypatch, path, times):
    """The tool rewrites its file between our reading and our writing."""
    real, seen = settings_write._unchanged, []

    def check(target, stamp):
        if len(seen) < times:
            seen.append(1)
            data = _read(path)
            data["theirs"] = "x" * len(seen)  # another size: the clock may not have moved
            path.write_text(json.dumps(data))
        return real(target, stamp)

    monkeypatch.setattr(settings_write, "_unchanged", check)


def test_changed_meanwhile_is_read_again_once(home, monkeypatch):
    path = _write(home, CLAUDE, {"statusLine": THEIRS})
    _rewriting(monkeypatch, path, 1)
    limits_setup.set_up(home)
    now = _read(path)
    assert now["theirs"] == "x" and now["statusLine"]["command"] == our_command(home, "claude")


def test_changed_again_and_again_is_left_for_the_next_round(home, monkeypatch):
    path = _write(home, CLAUDE, {"statusLine": THEIRS})
    _rewriting(monkeypatch, path, 2)
    limits_setup.set_up(home)
    assert _read(path) == {"statusLine": THEIRS, "theirs": "xx"}
    assert sorted(os.listdir(path.parent)) == ["settings.json"]
    limits_setup.set_up(home)
    assert _read(path)["statusLine"]["command"] == our_command(home, "claude")


def test_changed_by_the_person_is_not_taken_back(home):
    path = _write(home, CLAUDE, {"statusLine": THEIRS})
    limits_setup.set_up(home)
    mine = {"statusLine": {"type": "command", "command": "printf new"}}
    path.write_text(json.dumps(mine))
    limits_setup.take_away(home)
    assert _read(path) == mine
    assert _files(home) == [CLAUDE]


def test_a_script_of_theirs_that_calls_ours_keeps_working(home):
    path = _write(home, CLAUDE, {})
    limits_setup.set_up(home)
    wrapped = {"statusLine": {"command": "x; " + our_command(home, "claude")}}
    path.write_text(json.dumps(wrapped))
    limits_setup.set_up(home)
    limits_setup.take_away(home)
    assert _read(path) == wrapped
    assert (share(home) / "limits_line.py").exists()


def test_a_file_broken_while_on_is_taken_back_later(home):
    path = _write(home, CLAUDE, {"statusLine": THEIRS})
    limits_setup.set_up(home)
    ours = path.read_text()
    path.write_text("{half")
    limits_setup.take_away(home)
    assert path.read_text() == "{half" and (share(home) / "limits_line.py").exists()
    path.write_text(ours)
    limits_setup.take_away(home)
    assert _read(path) == {"statusLine": THEIRS}


def test_a_home_with_a_quote_in_its_name_keeps_their_line(tmp_path):
    odd = tmp_path / "o'home"
    path = _write(odd, CLAUDE, {"statusLine": THEIRS})
    limits_setup.set_up(odd)
    limits_setup.set_up(odd)
    assert _read(share(odd) / "before-claude.json") == {"statusLine": THEIRS}
    limits_setup.take_away(odd)
    assert _read(path) == {"statusLine": THEIRS}
