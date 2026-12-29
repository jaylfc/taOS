"""The status line command, always as a real process."""
from __future__ import annotations

import json
import shutil
import stat
import subprocess
import sys
import time

import pytest

from .limits_rig import SCRIPT, claude_input, readings, run_line, share, state

pytestmark = pytest.mark.usefixtures("home")


def _one(home):
    path, = readings(home)
    return json.loads(path.read_text())


def test_claude_input_is_kept_as_numbers_only(home):
    now = int(time.time())
    done = run_line(home, data=claude_input(five=(9, now + 100), week=(16.5, now + 200)))
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
    kept = _one(home)
    assert sorted(kept) == ["time", "tool", "windows"]
    assert kept["tool"] == "claude" and now <= kept["time"] <= time.time()
    assert kept["windows"] == [
        {"bucket": "main", "kind": "5h", "used": 9, "resets_at": now + 100},
        {"bucket": "main", "kind": "week", "used": 16.5, "resets_at": now + 200}]
    path, = readings(home)
    assert "SENTINEL" not in path.read_text() and "s-1" not in path.name
    assert path.name.startswith("claude-") and len(path.name) == len("claude-.json") + 16
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(state(home).stat().st_mode) == 0o700


def test_one_file_for_each_session(home):
    run_line(home, data=claude_input("a"))
    run_line(home, data=claude_input("a"))
    run_line(home, data=claude_input("b"))
    assert len(readings(home)) == 2
    assert not list(state(home).glob(".*"))


def test_antigravity_input(home):
    quota = {
        "gemini-5h": {"remaining_fraction": 0.37, "reset_time": "2031-01-01T00:00:00Z"},
        "gemini-weekly": {"remaining_fraction": 1, "reset_time": "2031-01-02T00:00:00+00:00"},
        "3p-5h": {"remaining_amount": 12, "reset_time": "2031-01-01T00:00:00Z"},
        "3p-weekly": {"remaining_fraction": 0.5, "reset_time": "2031-01-01T00:00:00Z",
                      "disabled": True},
        "other-thing": {"remaining_fraction": 0.5, "reset_time": "2031-01-01T00:00:00Z"},
    }
    done = run_line(home, "antigravity", {"conversation_id": "c", "session_id": "c",
                                          "quota": quota, "email": "SENTINEL"})
    assert (done.returncode, done.stdout) == (0, b"")
    windows = _one(home)["windows"]
    assert [(w["bucket"], w["kind"], round(w["used"], 6), w["resets_at"]) for w in windows] == [
        ("gemini", "5h", 63.0, 1924992000), ("gemini", "week", 0.0, 1925078400)]


@pytest.mark.parametrize("data", [
    {"session_id": "s"}, {"session_id": "s", "rate_limits": None},
    {"session_id": "s", "rate_limits": {}},
    {"session_id": "s", "rate_limits": {"five_hour": None, "seven_day": {"used_percentage": True,
                                                                        "resets_at": 1}}},
    {"session_id": "s", "rate_limits": "x"}, [1], b"{not json", b"", b"\xff\xfe",
    b"[" * 100000, b'{"rate_limits": {"five_hour": {"used_percentage": NaN, "resets_at": 1}}}',
])
def test_no_limits_writes_nothing_and_exits_0(home, data):
    done = run_line(home, data=data)
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
    assert not state(home).exists()


def test_huge_input_and_an_unknown_tool_exit_0(home):
    big = json.dumps(claude_input(pad="x" * 400_000)).encode()
    for tool, data in (("claude", big), ("nonsense", claude_input())):
        done = run_line(home, tool, data)
        assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")
    assert not state(home).exists()
    done = subprocess.run([sys.executable, "-I", str(SCRIPT)], input=b"{}", capture_output=True,
                          env={"HOME": str(home)})
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")


def test_a_folder_that_cannot_be_written_is_silent(home):
    (home / ".local").write_text("a file where a folder belongs")
    done = run_line(home)
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")


def test_killed_in_the_middle_leaves_no_half_file(home):
    """Killed at the last step before the file gets its name."""
    program = (
        "import os, runpy, signal, sys\n"
        "os.replace = os.rename = lambda *a, **k: os.kill(os.getpid(), signal.SIGKILL)\n"
        f"sys.argv = [{str(SCRIPT)!r}, 'claude']\n"
        f"runpy.run_path({str(SCRIPT)!r}, run_name='__main__')\n")
    done = subprocess.run([sys.executable, "-I", "-c", program], capture_output=True,
                          input=json.dumps(claude_input()).encode(), env={"HOME": str(home)})
    assert done.returncode == -9, done.stderr
    assert readings(home) == []
    assert [p.name.startswith(".tmp-limits-") for p in state(home).iterdir()] == [True]


def _installed(home, line) -> object:
    """The script where the collector puts it, with their line saved beside it."""
    share(home).mkdir(parents=True)
    copy = share(home) / "limits_line.py"
    shutil.copy(SCRIPT, copy)
    (share(home) / "before-claude.json").write_text(json.dumps({"statusLine": line}))
    return copy


def test_their_own_line_gets_the_same_input_and_is_passed_on(home, tmp_path):
    seen = tmp_path / "seen"
    copy = _installed(home, {"type": "command",
                             "command": f"cat > '{seen}'; printf 'their line'; echo oops >&2; exit 3"})
    sent = json.dumps(claude_input()).encode()
    done = run_line(home, data=sent, script=copy)
    assert (done.returncode, done.stdout, done.stderr) == (3, b"their line", b"oops\n")
    assert seen.read_bytes() == sent
    assert len(readings(home)) == 1


def test_input_over_the_limit_still_reaches_theirs_whole(home, tmp_path):
    seen = tmp_path / "seen"
    copy = _installed(home, {"command": f"cat > '{seen}'"})
    sent = json.dumps(claude_input(pad="x" * 900_000)).encode()
    assert run_line(home, data=sent, script=copy).returncode == 0
    assert seen.read_bytes() == sent


def test_their_line_that_does_not_read_or_is_missing(home):
    copy = _installed(home, {"command": "printf ok"})
    done = run_line(home, data=json.dumps(claude_input(pad="x" * 900_000)).encode(), script=copy)
    assert (done.returncode, done.stdout) == (0, b"ok")
    (share(home) / "before-claude.json").write_text(
        json.dumps({"statusLine": {"command": "/no/such/thing"}}))
    assert run_line(home, script=copy).returncode == 127  # theirs, as before


def test_their_line_runs_also_when_ours_cannot_write(home):
    copy = _installed(home, {"command": "printf ok"})
    state(home).parent.parent.mkdir(parents=True)
    state(home).parent.write_text("a file")
    done = run_line(home, script=copy)
    assert (done.returncode, done.stdout, done.stderr) == (0, b"ok", b"")


@pytest.mark.parametrize("before", ["not json", "{}", '{"statusLine": null}',
                                    '{"statusLine": {"command": 5}}', "[1]"])
def test_a_saved_line_that_says_nothing_runs_nothing(home, before):
    copy = _installed(home, None)
    (share(home) / "before-claude.json").write_text(before)
    done = run_line(home, script=copy)
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")


def test_it_never_runs_itself(home):
    copy = _installed(home, None)
    (share(home) / "before-claude.json").write_text(
        json.dumps({"statusLine": {"command": f"python3 {copy} claude; printf again"}}))
    assert run_line(home, script=copy).stdout == b""
    # nor through a script of theirs that calls ours
    wrapper = home / "mine.sh"
    wrapper.write_text(f"printf x; '{sys.executable}' '{copy}' claude </dev/null\n")
    (share(home) / "before-claude.json").write_text(
        json.dumps({"statusLine": {"command": f"sh '{wrapper}'"}}))
    assert run_line(home, script=copy).stdout == b"x"


def test_it_needs_nothing_of_taos():
    text = SCRIPT.read_text()
    assert "tinyagentos" not in text
    for name in ("socket", "http", "urllib"):
        assert f"import {name}" not in text
