"""The program tuiui starts: opens the folder, applies the rules again, becomes the tool."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import pytest

from tinyagentos.coding_start import launch
from tinyagentos.coding_start.launch import NotStarted, Place, look

FLAG = "hasTrustDialogAccepted"
VERSION = "2.1.356"


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / "code/app/src").mkdir(parents=True)
    (h / ".claude.json").write_text(json.dumps({"projects": {}}))
    tool = h / ".local/share/claude/versions" / VERSION
    tool.parent.mkdir(parents=True)
    tool.write_text(f"""#!{sys.executable} -I
import json, os, sys
print(json.dumps({{"args": sys.argv[1:], "cwd": os.getcwd(), "env": dict(os.environ), "fds": sorted(int(f) for f in os.listdir('/proc/self/fd'))[:-1]}}))
""")
    tool.chmod(0o755)
    return h


@pytest.fixture
def place(home, tmp_path):
    fixed = tmp_path / "place.json"
    fixed.write_text(json.dumps({"home": str(home), "roots": {"home": str(home)}}))
    fixed.chmod(0o644)
    return fixed


def trusted(home):
    return {k for k, v in json.loads((home / ".claude.json").read_text())["projects"].items() if v.get(FLAG)}


def know(home, *folders):
    (home / ".claude.json").write_text(json.dumps({"projects": {str(f): {FLAG: True} for f in folders}}))


# -- what the device is told before it asks for the PIN ----------------------


def seen(place, path, made=None):
    return look(Place.read(place, owner=os.getuid()), "home", path, made)


def test_an_unknown_folder_asks(place):
    assert seen(place, "code/app") == {"trust": "ask", "folder": "code/app"}


def test_in_a_git_project_the_top_is_named(place, home):
    (home / "code/app/.git").mkdir()
    assert seen(place, "code/app/src") == {"trust": "ask", "folder": "code/app"}


def test_already_trusted(place, home):
    know(home, home / "code/app")
    assert seen(place, "code/app") == {"trust": "known", "folder": "code/app"}
    assert seen(place, "code/app/src") == {"trust": "known", "folder": "code/app"}


def test_trust_from_above_ends_at_a_git_project(place, home):
    know(home, home / "code")
    assert seen(place, "code/app/src") == {"trust": "known", "folder": "code"}
    (home / "code/app/.git").mkdir()
    assert seen(place, "code/app/src") == {"trust": "ask", "folder": "code/app"}


def test_only_at_the_computer(place, home):
    (home / "code/app/.git").mkdir()
    for path in ("", "code"):
        assert seen(place, path)["trust"] == "computer"
    (home / ".git").mkdir()  # home itself under git: the top would be home
    (home / "plain").mkdir()
    assert seen(place, "plain")["trust"] == "computer"


def test_the_rules_look_at_the_top_not_at_the_folder_chosen(place, home):
    (home / "code/app/.git").mkdir()
    (home / "code/app/other/.git").mkdir(parents=True)
    assert seen(place, "code/app/src")["trust"] == "computer"


def test_a_project_that_holds_an_added_root(place, home):
    (home / "code/app/.git").mkdir()
    place.write_text(json.dumps({"home": str(home), "roots": {"home": str(home), "r1": str(home / "code/app/src")}}))
    assert seen(place, "code/app")["trust"] == "computer"
    assert look(Place.read(place, owner=os.getuid()), "r1", "", None)["trust"] == "computer"


def test_a_new_folder_asks_nothing(place, home):
    (home / "code/new").mkdir()
    info = (home / "code/new").stat()
    assert seen(place, "code/new", (info.st_dev, info.st_ino)) == {"trust": "new", "folder": "code/new"}


def test_a_new_folder_in_an_added_root_inside_a_project(place, home, tmp_path):
    """The new folder is empty, but a yes would cover the whole project around the root."""
    (home / "code/app/.git").mkdir()
    place.write_text(json.dumps({"home": str(home), "roots": {"home": str(home), "r1": str(home / "code/app/src")}}))
    (home / "code/app/src/new").mkdir()
    info = (home / "code/app/src/new").stat()
    made = (info.st_dev, info.st_ino)
    assert look(Place.read(place, owner=os.getuid()), "r1", "new", made)["trust"] == "computer"
    _, done = start(place, home, tmp_path, root="r1", path="new", made=list(made))
    assert done == {"trust": "computer"} and trusted(home) == set()


@pytest.mark.parametrize("mark", [".claude", ".mcp.json", "CLAUDE.md"])
def test_a_new_folder_below_settings_outside_of_the_root(place, home, mark):
    (home / "code/app" / mark).write_text("")
    place.write_text(json.dumps({"home": str(home), "roots": {"r1": str(home / "code/app/src")}}))
    (home / "code/app/src/new").mkdir()
    info = (home / "code/app/src/new").stat()
    assert look(Place.read(place, owner=os.getuid()), "r1", "new", (info.st_dev, info.st_ino))["trust"] == "ask"


def test_trusted_through_a_folder_outside_is_told_apart(place, home):
    know(home, home / "code")
    place.write_text(json.dumps({"home": str(home), "roots": {"r1": str(home / "code/app")}}))
    p = Place.read(place, owner=os.getuid())
    assert look(p, "r1", "src", None) == {"trust": "known", "folder": None}
    know(home, home / "code/app")
    assert look(p, "r1", "src", None) == {"trust": "known", "folder": ""}


@pytest.mark.parametrize("name", ["\0", "/\0", "\ud800"])
def test_odd_names_in_the_tools_own_list(place, home, name):
    odd = f"{home}/code/app/{name}"
    (home / ".claude.json").write_text(json.dumps({"projects": {odd: {}}}))
    assert seen(place, "code/app")["trust"] == "computer"


def test_signals_are_as_a_shell_leaves_them(place, home, tmp_path):
    tool = home / ".local/share/claude/versions" / VERSION
    tool.write_text("#!/bin/sh\ngrep SigIgn /proc/self/status | sed 's/.*\\t/\"/; s/$/\"/'\n")
    out, _ = start(place, home, tmp_path)
    assert int(out, 16) & ((1 << 12) | (1 << 24)) == 0  # SIGPIPE, SIGXFSZ


def test_settings_that_cannot_be_read_mean_the_computer(place, home):
    (home / ".claude.json").write_text("{")
    assert seen(place, "code/app")["trust"] == "computer"
    (home / ".claude.json").unlink()  # never used here yet
    assert seen(place, "code/app")["trust"] == "computer"


# -- starting ----------------------------------------------------------------


def start(place, home, tmp_path, **order):
    order = {"root": "home", "path": "code/app", "tool": "claude-code", "mode": "ask", "trust": False, "made": None, **order}
    pending = tmp_path / "pending"
    pending.mkdir(mode=0o700, exist_ok=True)
    (pending / ("a" * 32)).write_text(json.dumps(order))
    code = ("import os, sys; from pathlib import Path; from tinyagentos.coding_start import launch; "
            "launch.main(sys.argv[3], fixed=Path(sys.argv[1]), pending=Path(sys.argv[2]), owner=os.getuid())")
    env = {**os.environ, "SECRET_KEY": "x", "LD_PRELOAD": "", "NODE_OPTIONS": "--inspect", "TERM": "xterm-256color", "PYTHONPATH": os.getcwd()}
    r = subprocess.run([sys.executable, "-c", code, str(place), str(pending), "a" * 32], capture_output=True, text=True, env=env, timeout=30)
    assert list(pending.glob("a*")) == [pending / f"{'a' * 32}.done"] or r.returncode
    done = pending / f"{'a' * 32}.done"
    said = json.loads(done.read_text()) if done.exists() else None
    note = tmp_path / "runs" / ("a" * 32)
    if note.exists():
        noted = json.loads(note.read_text())
        assert noted["pid"] > 0 and noted["start"] > 0 and noted["boot"] == launch.BOOT
        note.unlink()
    return (json.loads(r.stdout) if r.returncode == 0 else r), said


def test_becomes_the_tool_in_the_folder(place, home, tmp_path):
    out, done = start(place, home, tmp_path)
    assert out["args"] == ["--permission-mode", "manual"] and out["cwd"] == str(home / "code/app")
    assert set(out["env"]) - {"LC_CTYPE"} == {"HOME", "PATH", "LANG", "TERM", "PWD"} and out["env"]["HOME"] == str(home)
    assert out["fds"] == [0, 1, 2]
    assert done == {"trust": "computer"} and trusted(home) == set()  # no yes came with it: the question waits there


@pytest.mark.parametrize("old_is_there", [True, False])
def test_the_newest_tested_one_of_those_installed(place, home, tmp_path, old_is_there):
    """The tool puts new versions beside the old one and removes the old one later."""
    old = home / ".local/share/claude/versions" / VERSION
    for version in ("2.1.357", "2.1.999"):
        new = old.with_name(version)
        new.write_text(old.read_text().replace('{"args"', f'{{"version": "{version}", "args"'))
        new.chmod(0o755)
    if not old_is_there:
        old.unlink()
    assert start(place, home, tmp_path)[0]["version"] == "2.1.357"


def test_it_runs_under_the_name_of_the_tool(place, home, tmp_path):
    """Its file is only called 2.1.356, and tuiui goes by the name. A program that
    does not know our flags names itself when it says so. The shell does; sleep does not
    everywhere (on Ubuntu 26.04 it looks at its file's name instead)."""
    tool = home / ".local/share/claude/versions" / VERSION
    shutil.copy("/bin/sh", tool)
    failed, _done = start(place, home, tmp_path)
    assert failed.stderr.startswith("claude: ")


def test_a_yes_is_stored_for_what_was_shown(place, home, tmp_path):
    (home / "code/app/.git").mkdir()
    out, done = start(place, home, tmp_path, path="code/app/src", trust=True, trusts="code/app")
    assert out["cwd"] == str(home / "code/app/src") and done == {"trust": "stored"}
    assert trusted(home) == {str(home / "code/app")}


def test_a_yes_for_something_else_is_not_used(place, home, tmp_path):
    (home / "code/app/.git").mkdir()  # became a project after the question
    out, done = start(place, home, tmp_path, path="code/app/src", trust=True, trusts="code/app/src")
    assert out["cwd"] and done == {"trust": "computer"} and trusted(home) == set()


def test_a_yes_never_beats_the_rules(place, home, tmp_path):
    (home / "code/app/.git").mkdir()
    out, done = start(place, home, tmp_path, path="code", trust=True, trusts="code")
    assert out["cwd"] and done == {"trust": "computer"} and trusted(home) == set()


def test_a_new_folder_is_trusted_without_a_yes(place, home, tmp_path):
    (home / "code/new").mkdir()
    info = (home / "code/new").stat()
    _, done = start(place, home, tmp_path, path="code/new", made=[info.st_dev, info.st_ino])
    assert done == {"trust": "stored"} and trusted(home) == {str(home / "code/new")}


def test_an_id_works_once(place, home, tmp_path):
    start(place, home, tmp_path)
    pending = tmp_path / "pending"
    with pytest.raises(NotStarted):
        launch.main("a" * 32, fixed=place, pending=pending, owner=os.getuid())


@pytest.mark.parametrize("order", [{"tool": "codex"}, {"mode": "yolo"}, {"path": ".."}, {"path": "missing"}, {"root": "other"}])
def test_nothing_starts(place, home, tmp_path, order):
    r, said = start(place, home, tmp_path, **order)
    assert r.returncode != 0 and r.stdout == "" and said.keys() == {"error"}


def test_the_tested_version_itself_not_a_link(place, home, tmp_path):
    tool = home / ".local/share/claude/versions" / VERSION
    tool.rename(tool.with_name("2.1.400"))
    r, _ = start(place, home, tmp_path)
    assert r.returncode != 0
    (tmp_path / "pending" / f"{'a' * 32}.done").unlink()
    tool.symlink_to(tool.with_name("2.1.400"))
    r, _ = start(place, home, tmp_path)
    assert r.returncode != 0


@pytest.mark.parametrize("bad", ["a" * 31, "../" + "a" * 29, "A" * 32, "", "a" * 32 + "\n"])
def test_odd_ids(place, tmp_path, bad):
    with pytest.raises(NotStarted):
        launch.main(bad, fixed=place, pending=tmp_path, owner=os.getuid())


def test_the_fixed_file_belongs_to_root(place, tmp_path):
    with pytest.raises(NotStarted, match="fixed"):
        Place.read(place)  # ours, not root's
    place.chmod(0o666)
    with pytest.raises(NotStarted, match="fixed"):
        Place.read(place, owner=os.getuid())
    place.chmod(0o644)
    place.rename(tmp_path / "x")
    place.symlink_to(tmp_path / "x")
    with pytest.raises(NotStarted, match="fixed"):
        Place.read(place, owner=os.getuid())


def test_a_file_in_the_way_of_the_notes_is_said(place, home, tmp_path):
    (tmp_path / "runs").write_text("")
    out, done = start(place, home, tmp_path)
    assert out.returncode != 0 and done == {"error": "it could not be noted"}
