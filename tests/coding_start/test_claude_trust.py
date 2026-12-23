"""Writing Claude Code's own trust setting without losing anything another session writes."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time

import pytest

from tinyagentos.coding_start import claude_trust
from tinyagentos.coding_start.claude_trust import NotWritten, trust, trust_name

FLAG = "hasTrustDialogAccepted"


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / "code" / "app" / "src").mkdir(parents=True)
    (h / ".claude.json").write_text(json.dumps({"oauthAccount": {"x": "é \ud800"}, "n": 12345678901234567890,
                                                "projects": {"/other": {"a": 1, FLAG: False}}}))
    (h / ".claude.json").chmod(0o600)
    return h


def read(home):
    return json.loads((home / ".claude.json").read_text())


def test_changes_only_this_one_value(home):
    before = read(home)
    folder = str(home / "code" / "app")
    trust(home, folder)
    after = read(home)
    assert after["projects"].pop(folder) == {FLAG: True}
    assert after == before
    assert (home / ".claude.json").stat().st_mode & 0o777 == 0o600
    assert sorted(p.name for p in home.iterdir()) == [".claude.json", "code"]


def test_keeps_what_the_tool_knows_of_the_folder(home):
    folder = str(home / "code" / "app")
    data = read(home)
    data["projects"][folder] = {"allowedTools": ["x"], FLAG: False}
    (home / ".claude.json").write_text(json.dumps(data))
    trust(home, folder)
    assert read(home)["projects"][folder] == {"allowedTools": ["x"], FLAG: True}


def test_already_trusted_writes_nothing(home):
    folder = str(home / "code" / "app")
    trust(home, folder)
    ino = (home / ".claude.json").stat().st_ino
    trust(home, folder)
    assert (home / ".claude.json").stat().st_ino == ino


@pytest.mark.parametrize("content", ["", "{", "[]", '{"projects": []}', '{"projects": {"%s": 3}}', '{"a": NaN}'])
def test_a_file_it_does_not_understand_stays_as_it_is(home, content):
    folder = str(home / "code" / "app")
    content = content.replace("%s", folder)
    (home / ".claude.json").write_text(content)
    with pytest.raises(NotWritten):
        trust(home, folder)
    assert (home / ".claude.json").read_text() == content
    assert not (home / ".claude.json.lock").exists()


def test_a_number_that_would_not_come_back(home):
    content = '{"a": 1e400}'
    (home / ".claude.json").write_text(content)
    with pytest.raises(NotWritten):
        trust(home, str(home / "code" / "app"))
    assert (home / ".claude.json").read_text() == content
    assert sorted(p.name for p in home.iterdir()) == [".claude.json", "code"]


@pytest.mark.parametrize("when", ["_read", "_write_new"])
def test_a_lock_taken_over_by_another_session(home, monkeypatch, when):
    """The tool clears a lock that looks left behind. Then it is no longer ours, neither to write under nor to remove."""
    real, before = getattr(claude_trust, when), (home / ".claude.json").read_bytes()

    def slow(*a):
        out = real(*a)
        (home / ".claude.json.lock").rename(home / "gone")  # keeps the old inode in use
        (home / ".claude.json.lock").mkdir()
        return out

    monkeypatch.setattr(claude_trust, when, slow)
    with pytest.raises(NotWritten, match="lock"):
        trust(home, str(home / "code" / "app"))
    assert (home / ".claude.json").read_bytes() == before
    assert (home / ".claude.json.lock").is_dir()
    assert not list(home.glob("*.tmp.*"))


def test_a_new_lock_with_the_same_number(home, monkeypatch):
    """A file system may give the number of a removed folder again."""
    lock = home / ".claude.json.lock"
    real = claude_trust._write_new

    def slow(*a):
        out = real(*a)
        os.utime(lock, ns=(1, 1))
        return out

    monkeypatch.setattr(claude_trust, "_write_new", slow)
    with pytest.raises(NotWritten, match="lock"):
        trust(home, str(home / "code" / "app"))
    assert lock.is_dir()


def test_too_slow_writes_nothing(home, monkeypatch):
    """After about 1.6 s the tool writes past the lock (measured with 2.1.356)."""
    real, before = claude_trust._write_new, (home / ".claude.json").read_bytes()
    monkeypatch.setattr(claude_trust, "HOLD_S", 0.1)
    monkeypatch.setattr(claude_trust, "_write_new", lambda *a: (time.sleep(0.2), real(*a))[1])
    with pytest.raises(NotWritten, match="long"):
        trust(home, str(home / "code" / "app"))
    assert (home / ".claude.json").read_bytes() == before and not (home / ".claude.json.lock").exists()


def test_a_link_or_a_missing_file_is_not_written(home):
    f = home / ".claude.json"
    f.rename(home / "real.json")
    with pytest.raises(NotWritten):
        trust(home, str(home / "code" / "app"))
    f.symlink_to(home / "real.json")
    before = (home / "real.json").read_text()
    with pytest.raises(NotWritten):
        trust(home, str(home / "code" / "app"))
    assert f.is_symlink() and (home / "real.json").read_text() == before


def test_another_owner_is_not_written(home, monkeypatch):
    monkeypatch.setattr(claude_trust.os, "geteuid", lambda: os.getuid() + 1)
    with pytest.raises(NotWritten):
        trust(home, str(home / "code" / "app"))


def test_a_lock_that_stays_is_left_alone(home, monkeypatch):
    monkeypatch.setattr(claude_trust, "LOCK_WAIT_S", 0.3)
    (home / ".claude.json.lock").mkdir()
    before = (home / ".claude.json").read_bytes()
    with pytest.raises(NotWritten):
        trust(home, str(home / "code" / "app"))
    assert (home / ".claude.json").read_bytes() == before
    assert (home / ".claude.json.lock").is_dir()


def test_a_change_past_the_lock_wins(home, monkeypatch):
    real = claude_trust._write_new

    def meanwhile(*a):
        name = real(*a)
        (home / ".claude.json").write_text('{"newer": 1}')
        return name

    monkeypatch.setattr(claude_trust, "_write_new", meanwhile)
    with pytest.raises(NotWritten):
        trust(home, str(home / "code" / "app"))
    assert read(home) == {"newer": 1}
    assert sorted(p.name for p in home.iterdir()) == [".claude.json", "code"]


@pytest.mark.parametrize("folder", ["", "code/app", "/", "~", "..", "/etc"])
def test_folders_outside_or_unclear(home, folder):
    with pytest.raises(NotWritten):
        trust(home, folder)


def test_home_and_links_are_never_trusted(home):
    (home / "link").symlink_to(home / "code" / "app")
    for folder in (home, home.parent, home / "link", home / "code" / ".." / "code" / "app", home / "missing", home / ".claude.json"):
        with pytest.raises(NotWritten):
            trust(home, str(folder))


def test_the_name_is_the_top_of_the_git_project(home):
    app = home / "code" / "app"
    assert trust_name(home, str(app / "src")) == str(app / "src")
    (app / ".git").mkdir()
    assert trust_name(home, str(app / "src")) == str(app)
    assert trust_name(home, str(app)) == str(app)
    with pytest.raises(NotWritten):  # the yes was for the folder shown, and that is not the one the tool looks under
        trust(home, str(app / "src"))


def test_git_kept_elsewhere_or_in_home_is_left_to_the_computer(home):
    app = home / "code" / "app"
    (app / ".git").write_text("gitdir: /somewhere")  # a linked worktree or submodule: not measured
    with pytest.raises(NotWritten):
        trust_name(home, str(app / "src"))
    (app / ".git").unlink()
    (home / ".git").mkdir()  # home itself would be the project
    with pytest.raises(NotWritten):
        trust_name(home, str(app))


def test_twenty_writers_lose_nothing(home):
    """Writers that keep the tool's own rules: lock folder, read, new file, rename."""
    writer = textwrap.dedent("""
        import json, os, sys, time
        home, me = sys.argv[1], sys.argv[2]
        f, lock = home + '/.claude.json', home + '/.claude.json.lock'
        for i in range(15):
            while True:
                try: os.mkdir(lock); break
                except FileExistsError: time.sleep(.001)
            d = json.load(open(f)); d.setdefault('w', {})[me + '-' + str(i)] = 1
            t = f + '.tmp.' + me
            json.dump(d, open(t, 'w')); os.rename(t, f); os.rmdir(lock)
    """)
    for n in range(40):
        (home / "code" / f"p{n}").mkdir()
    procs = [subprocess.Popen([sys.executable, "-I", "-c", writer, str(home), str(n)]) for n in range(20)]
    written, n = [], 0
    while any(p.poll() is None for p in procs) and n < 40:
        folder = str(home / "code" / f"p{n}")
        try:
            trust(home, folder)
            written.append(folder)
        except NotWritten:
            pass
        n += 1
        time.sleep(0.005)
    assert [p.wait(60) for p in procs] == [0] * 20
    after = read(home)
    assert len(after["w"]) == 300
    assert written and all(after["projects"][f][FLAG] for f in written)
    assert after["projects"]["/other"] == {"a": 1, FLAG: False} and after["n"] == 12345678901234567890
