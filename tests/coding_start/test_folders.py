"""Folders for a new session: only below a root, never through a link, never hidden."""
from __future__ import annotations

import os

import pytest

from tinyagentos.coding_start import folders
from tinyagentos.coding_start.folders import Refused, Root


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    for p in ("code/app/src", "code/lib", "Documents", ".ssh", "code/.hidden"):
        (h / p).mkdir(parents=True)
    (h / "notes.txt").write_text("x")
    (h / "out").symlink_to(tmp_path)
    (tmp_path / "secret").mkdir()
    return h


@pytest.fixture
def root(home):
    with Root(home) as r:
        yield r


def test_lists_folders_only(root):
    assert root.list("") == (["code", "Documents"], False)
    assert root.list("code") == (["app", "lib"], False)
    assert root.list("code/app/src") == ([], False)


def test_a_long_list_says_there_is_more(root, home, monkeypatch):
    monkeypatch.setattr(folders, "MAX_SHOWN", 3)
    for n in range(5):
        (home / "Documents" / f"d{n}").mkdir()
    names, more = root.list("Documents")
    assert len(names) == 3 and more


@pytest.mark.parametrize("path", ["..", "code/..", "code/../..", "/etc", "/", "code//app", "code/", "./code", "code/.", ".ssh",
                                  "code/.hidden", "out", "out/secret", "notes.txt", "missing", "code\0", "code\napp", "x" * 300,
                                  "/".join(["a"] * 40), "co\u202ede", "\ud800"])
def test_refused_paths(root, path):
    for call in (root.list, root.open, lambda p: root.make(p, "new")):
        with pytest.raises(Refused):
            call(path)


@pytest.mark.parametrize("name", ["", ".", "..", ".git", "a/b", "/a", "a\0", "a\n", "x" * 256, "é" * 128, "a\u202eb", " a", "a ", "-rf", "code"])
def test_refused_names(root, home, name):
    before = sorted(os.listdir(home))
    with pytest.raises(Refused):
        root.make("", name)
    assert sorted(os.listdir(home)) == before


def test_makes_one_folder(root, home):
    made = root.make("code", "Mein Projekt é")
    info = (home / "code" / "Mein Projekt é").stat()
    assert made == (info.st_dev, info.st_ino) and info.st_mode & 0o777 == 0o755


def test_a_folder_swapped_for_a_link_is_not_followed(root, home, tmp_path):
    (home / "code" / "app").rename(home / "code" / "old")
    (home / "code" / "app").symlink_to(tmp_path / "secret")
    with pytest.raises(Refused):
        root.open("code/app")


def test_an_open_folder_stays_the_same_one(root, home, tmp_path):
    with root.open("code/app") as f:
        assert f.path == str(home / "code" / "app")
        (home / "code" / "app").rename(home / "code" / "old")
        (home / "code" / "app").mkdir()
        assert not f.still_there()


@pytest.mark.parametrize("bad", ["/", "/etc", "/usr/share", "/proc", "/home"])
def test_roots_that_are_refused(bad):
    with pytest.raises(Refused):
        Root(bad)


def test_a_root_of_somebody_else(home, monkeypatch):
    monkeypatch.setattr(folders.os, "geteuid", lambda: os.getuid() + 1)
    with pytest.raises(Refused):
        Root(home)


# -- may it be trusted from a device? ----------------------------------------


def verdict(root, path, projects=()):
    with root.open(path) as f:
        return f.may_trust(projects)


def test_one_project_or_plain_files(root, home):
    assert verdict(root, "code/app") == ""
    (home / "code/app/.git").mkdir()
    (home / "code/app/src/.claude").mkdir()  # its own project: settings further down belong to it
    assert verdict(root, "code/app") == ""


def test_never_the_root_itself(root):
    assert verdict(root, "") == "root"


def test_never_above_another_project(root, home):
    (home / "code/app/.git").mkdir()
    assert verdict(root, "code") == "projects below"
    (home / "code/.git").mkdir()
    assert verdict(root, "code") == "projects below"


def test_a_submodule_is_no_other_project(root, home):
    (home / "code/app/.git").mkdir()
    (home / "code/app/src/.git").write_text("gitdir: ../.git/modules/src")
    assert verdict(root, "code/app") == ""


@pytest.mark.parametrize("mark", [".claude", ".mcp.json"])
def test_settings_below_a_plain_folder(root, home, mark):
    (home / "code/app" / mark).mkdir()
    assert verdict(root, "code") == "settings below"
    assert verdict(root, "code/app") == ""


def test_hidden_projects_count_too(root, home):
    (home / "code/.hidden/.git").mkdir()
    assert verdict(root, "code") == "projects below"


def test_a_project_the_tool_knows_further_down(root, home):
    deep = home / "code/app/src/a/b/c/d"
    (deep / ".git").mkdir(parents=True)
    assert verdict(root, "code/app") == ""
    assert verdict(root, "code/app", [str(deep)]) == "projects below"
    assert verdict(root, "code/lib", [str(deep), "/etc", "x", str(home / "code/library")]) == ""


def test_looks_three_levels_deep(root, home):
    (home / "Documents/a/b/.git").mkdir(parents=True)
    assert verdict(root, "Documents") == "projects below"


def test_too_much_to_look_through_is_a_no(root, home, monkeypatch):
    monkeypatch.setattr(folders, "MAX_LOOKED", 10)
    for n in range(12):
        (home / "Documents" / f"f{n}").write_text("")
    assert verdict(root, "Documents") == "too much to look through"


def test_a_folder_it_may_not_read_is_a_no(root, home):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    (home / "Documents/closed").mkdir(mode=0)
    assert verdict(root, "Documents") == "cannot look inside"


def test_links_are_not_followed_when_looking(root, home, tmp_path):
    (tmp_path / "secret/.git").mkdir()
    (home / "Documents/l").symlink_to(tmp_path / "secret")
    assert verdict(root, "Documents") == ""


# -- a new folder needs no question ------------------------------------------


def fresh(root, path, made):
    with root.open(path) as f:
        return f.is_new(made, root.path)


def test_new_and_empty(root, home):
    made = root.make("code", "new")
    assert fresh(root, "code/new", made)
    (home / "code/new/.env").write_text("")
    assert not fresh(root, "code/new", made)


def test_another_folder_of_the_same_name(root, home):
    made = root.make("code", "new")
    (home / "code/new").rename(home / "code/kept")
    (home / "code/new").mkdir()
    assert not fresh(root, "code/new", made)
    assert not fresh(root, "code/lib", None)


@pytest.mark.parametrize("mark", [".git", ".claude", ".mcp.json", "CLAUDE.md"])
def test_inside_a_strange_project_it_asks(root, home, mark):
    (home / "code" / mark).write_text("")
    assert not fresh(root, "code/new", root.make("code", "new"))


def test_marks_in_home_count_for_the_project_file_only(root, home):
    # home always has .claude; a CLAUDE.md or .git there would be loaded for everything below
    (home / ".claude").mkdir()
    assert fresh(root, "code/new", root.make("code", "new"))
    (home / "CLAUDE.md").write_text("")
    assert not fresh(root, "code/new2", root.make("code", "new2"))
