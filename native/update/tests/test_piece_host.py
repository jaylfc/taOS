# SPDX-License-Identifier: AGPL-3.0-or-later
"""taos-piece-host with real processes: it stands in for a script, passes signals on, and never leaves one behind.
Only processes these tests started are signalled, by pid."""
import os
import runpy
import signal
import subprocess
import time
from pathlib import Path

import pieces
import pytest

REPORTER = """#!/usr/bin/env python3
import os, signal, sys, time
def note(word):
    with open(sys.argv[1], "a") as fh:
        fh.write(word + chr(10))
def seen(number, frame):
    note(signal.Signals(number).name)
    if number == signal.SIGTERM:
        sys.exit(7)
for one in (signal.SIGTERM, signal.SIGHUP, signal.SIGUSR1, signal.SIGUSR2, signal.SIGINT, signal.SIGQUIT):
    signal.signal(one, seen)
note(f"ready {os.getpid()}")
while True:
    time.sleep(60)
"""


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return pieces.build(tmp_path_factory.mktemp("built"))


@pytest.fixture
def started():
    mine = []

    def start(*command, **options):
        mine.append(subprocess.Popen([str(c) for c in command], **options))
        return mine[-1]
    yield start
    for process in mine:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def words(log: Path) -> list:
    return log.read_text().splitlines() if log.exists() else []


@pytest.fixture
def reporter(built, started, tmp_path):
    log = tmp_path / "log"
    host = started(built[0], pieces.script(tmp_path / "reporter", REPORTER), log)
    assert pieces.until(lambda: words(log)), "the script did not start"
    return host, int(words(log)[0].split()[1]), log


def test_the_script_is_a_child_and_the_host_keeps_its_own_executable(reporter, built):
    host, child, _ = reporter
    assert pieces.children(host.pid) == [child]
    assert os.readlink(f"/proc/{host.pid}/exe") == str(built[0])


@pytest.mark.parametrize("name", ["SIGHUP", "SIGUSR1", "SIGUSR2", "SIGINT", "SIGQUIT"])
def test_a_signal_reaches_the_script_and_both_stay(reporter, name):
    host, child, log = reporter
    host.send_signal(signal.Signals[name])
    assert pieces.until(lambda: words(log)[1:] == [name]), words(log)
    assert host.poll() is None and pieces.status_of(child) == "S"


def test_term_ends_the_script_and_its_status_is_passed_on(reporter):
    host, child, log = reporter
    host.terminate()
    assert host.wait(10) == 7
    assert words(log)[1:] == ["SIGTERM"] and pieces.gone(child)


def test_a_killed_host_takes_the_script_with_it(reporter):
    host, child, log = reporter
    host.kill()
    assert host.wait(10) == -signal.SIGKILL
    assert pieces.gone(child), "the script was left behind"
    assert words(log)[1:] == ["SIGTERM"], "it was asked to end, so it could tidy up"


@pytest.mark.parametrize("body, status", [
    ("exit 0", 0), ("exit 3", 3), ("exit 255", 255),
    ("kill -TERM $$", -signal.SIGTERM), ("kill -KILL $$", -signal.SIGKILL), ("kill -SEGV $$", -signal.SIGSEGV)])
def test_it_ends_as_the_script_ended(built, started, tmp_path, body, status):
    assert started(built[0], pieces.script(tmp_path / "s", f"#!/bin/sh\n{body}\n")).wait(10) == status


def test_a_parent_that_ignored_ended_children_does_not_hide_the_status(built, started, tmp_path):
    host = started(built[0], pieces.script(tmp_path / "s", "#!/bin/sh\nexit 3\n"),
                   preexec_fn=lambda: signal.signal(signal.SIGCHLD, signal.SIG_IGN))
    assert host.wait(10) == 3


def test_a_program_that_cannot_run_is_an_error_that_says_so(built, tmp_path):
    for name, code in (("absent", 127), ("plain", 126)):
        (tmp_path / "plain").write_text("")
        done = subprocess.run([built[0], tmp_path / name], capture_output=True, text=True, timeout=10)
        assert done.returncode == code and f"cannot run {tmp_path / name}" in done.stderr
    assert subprocess.run([built[0]], capture_output=True, timeout=10).returncode == 2


# ---- the wallpaper as it is shipped: script, host and swaybg


@pytest.fixture
def wallpaper(cfg, tmp_path, built, started):
    """The wallpaper started by its installed path, as a supervisor does. (process, desktop)"""
    desk = pieces.Desktop(cfg, tmp_path, built)
    desk.programs(cfg.opt / "versions/one", [], host=True)
    (cfg.opt / "shell").symlink_to("versions/one/shell")
    desk.session_files(pieces.script_pieces()[pieces.WALLPAPER])
    process = started(desk.kwin / "session-bin" / pieces.WALLPAPER, env=desk.env)
    assert pieces.until(lambda: drawing(desk)), "no picture was drawn"
    return process, desk


def drawing(desk) -> list:
    """The pids of this desktop's swaybg stand-ins."""
    out = []
    for exe in Path("/proc").glob("[0-9]*/exe"):
        try:
            if os.readlink(exe).removesuffix(" (deleted)") == f"{desk.kwin}/bin/taos-kwin-swaybg":
                out.append(int(exe.parent.name))
        except OSError:
            continue
    return [p for p in out if pieces.status_of(p) not in (None, "Z")]


def the_script(process) -> int:
    (child,) = pieces.children(process.pid)
    return child


def test_the_wallpaper_is_a_program_under_opt_taos(wallpaper):
    process, desk = wallpaper
    assert os.readlink(f"/proc/{process.pid}/exe") == f"{desk.cfg.opt}/versions/one/shell/bin/taos-piece-host"


@pytest.mark.parametrize("how, status", [(signal.SIGTERM, 0), (signal.SIGKILL, -signal.SIGKILL)])
def test_ending_the_wallpaper_ends_script_and_picture(wallpaper, how, status):
    process, desk = wallpaper
    inner, picture = the_script(process), drawing(desk)
    process.send_signal(how)
    assert process.wait(10) == status
    assert pieces.gone(inner) and all(pieces.gone(p) for p in picture)
    assert drawing(desk) == []
    assert not (desk.runtime / "taos-kwin/wallpaper.pid").exists()


def test_the_bridge_still_finds_the_script_and_its_hangup_draws_again(wallpaper):
    process, desk = wallpaper
    bridge = runpy.run_path(str(pieces.script_pieces()["taos-kwin-bridge"]))     # leaves no __pycache__ beside it
    pid_file = desk.runtime / "taos-kwin/wallpaper.pid"
    assert int(pid_file.read_text()) == the_script(process)
    changed = '{"variant":"dark","mode":"dark","wallpaper":"","wallpaperFile":"/etc/hostname"}'
    for send in (lambda: bridge["signal_wallpaper_pid"](str(pid_file)),
                 lambda: process.send_signal(signal.SIGHUP) or True):
        before = drawing(desk)
        pieces.script(desk.tmp / "tools/taos-theme", f"#!/bin/sh\necho '{changed}'\n")
        assert send()
        assert pieces.until(lambda: drawing(desk) and not set(drawing(desk)) & set(before)), "no new picture"
        assert process.poll() is None
        changed = changed.replace("/etc/hostname", "/etc/passwd")


def test_without_the_host_the_wallpaper_runs_by_itself(cfg, tmp_path, built, started):
    """Session files newer than the shell programs, as on a phone or a computer set up by hand."""
    desk = pieces.Desktop(cfg, tmp_path, built)
    desk.session_files(pieces.script_pieces()[pieces.WALLPAPER])
    process = started(desk.kwin / "session-bin" / pieces.WALLPAPER, env=desk.env)
    assert pieces.until(lambda: drawing(desk)), "no picture was drawn"
    assert "python" in os.readlink(f"/proc/{process.pid}/exe")


def test_a_host_that_cannot_run_does_not_take_the_wallpaper_away(cfg, tmp_path, built, started):
    desk = pieces.Desktop(cfg, tmp_path, built)
    desk.session_files(pieces.script_pieces()[pieces.WALLPAPER])
    pieces.script(cfg.opt / "shell/bin/taos-piece-host", "not a program of this machine\n")
    process = started(desk.kwin / "session-bin" / pieces.WALLPAPER, env=desk.env)
    assert pieces.until(lambda: drawing(desk)), "no picture was drawn"
    time.sleep(0.2)
    assert process.poll() is None
