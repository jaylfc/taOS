"""When a signed-out update is judged: at the failed sign-in itself by the watcher, else at the next boot."""
import json
import subprocess

import pytest

from journalfix import record
from outfix import (A, B, STARTED, WENT_BACK, closed, desk, greeter_up, journal, kwin, opened, restarts,  # noqa: F401
                    results, sign_in, update, version)
from taos_update import cli, signins, unattended

GONE = "error: check_children: greeter exited without creating a session"


@pytest.fixture
def updated(cfg, server, desk):  # noqa: F811
    update(cfg, server, B, 11, "second")


def test_the_failed_sign_in_goes_back_and_the_next_try_gets_in(cfg, updated):
    unattended.watch(cfg, [*greeter_up(1), opened(), closed()])
    assert version(cfg) == A[:7] and kwin(cfg) == "first" and results(cfg)[0] == WENT_BACK
    assert not (cfg.state_dir / "unconfirmed.json").exists()


def test_a_sign_in_that_worked_is_not_undone_at_log_out(cfg, updated):
    def lines():
        yield opened()
        sign_in(cfg)
        yield None
        yield closed()
    unattended.watch(cfg, lines())
    assert version(cfg) == B[:7] and results(cfg)[0] == STARTED


def test_a_wrong_password_and_the_login_screen_closing_are_no_failure(cfg, updated):
    unattended.watch(cfg, [record("auth_failure", mono=1), record("auth_error", mono=2), *greeter_up(1)])
    assert version(cfg) == B[:7] and (cfg.state_dir / "unconfirmed.json").exists()


def test_a_session_that_was_open_before_the_update_does_not_count(cfg, updated):
    unattended.watch(cfg, [closed()])
    assert version(cfg) == B[:7]


def died(seconds):
    return record("greeter_exited", mono=seconds * 1_000_000, seq=seconds)


def screen_up(seconds):
    return record("greeter_session_opened", mono=seconds * 1_000_000, seq=seconds)


class Clock:
    """Stands in for time.monotonic: every None the watch is given is a while later."""
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def lines(self, *items):
        for item in items:
            if item is None:
                self.now += unattended.SCREEN_BACK_WITHIN
            yield item


def watched(cfg, *items, stopping=False):
    clock = Clock()
    unattended.watch(cfg, clock.lines(*items), clock=clock, stopping=lambda: stopping)


def test_a_login_screen_that_does_not_come_back(cfg, updated):
    watched(cfg, died(5), None, None)
    assert version(cfg) == A[:7] and kwin(cfg) == "first" and results(cfg)[0] == WENT_BACK


def test_a_login_screen_that_comes_back_is_no_failure(cfg, updated):
    watched(cfg, died(5), screen_up(7), None, None)
    assert version(cfg) == B[:7]


def test_a_login_screen_that_dies_over_and_over(cfg, updated):
    watched(cfg, died(5), screen_up(6), died(9), screen_up(10), died(13))
    assert version(cfg) == A[:7]


def test_a_login_screen_ending_as_the_computer_goes_down_is_no_failure(cfg, updated):
    watched(cfg, died(5), None, None, stopping=True)
    assert version(cfg) == B[:7]


def test_one_restart_after_a_failed_sign_in_is_enough(cfg, updated):
    assert restarts(cfg, [opened()]) == [True]
    assert version(cfg) == A[:7] and results(cfg)[0] == WENT_BACK


def test_restarts_with_a_waiting_login_screen_do_not_use_up_the_trial(cfg, updated):
    assert restarts(cfg, *[greeter_up(60)] * 5) == [False] * 5
    assert version(cfg) == B[:7]


def test_starts_where_no_login_screen_is_seen_to_work_go_back(cfg, updated):
    assert restarts(cfg, [], [], []) == [False, False, True]
    assert version(cfg) == A[:7] and kwin(cfg) == "first"


def test_one_login_screen_exit_in_a_log_is_not_enough(cfg, updated):
    """It may be the restart itself; a screen that keeps dying still ends at the third start."""
    assert restarts(cfg, [died(5)], [died(5)], [died(5)]) == [False, False, True]


def test_the_watch_verb_over_a_real_log_reader(cfg, updated, tmp_path, monkeypatch):
    lines = tmp_path / "lines"
    lines.write_text("".join(json.dumps(r) + "\n" for r in (opened(), closed())))
    program = tmp_path / "journalctl"
    program.write_text(f"#!/bin/sh\necho \"$*\" >{tmp_path}/args\ncat {lines}\n")
    program.chmod(0o755)
    monkeypatch.setattr(signins, "JOURNAL_BIN", str(program))
    monkeypatch.setattr(cli.os, "geteuid", lambda: 0)
    assert cli.main(["watch"], cfg) == 0
    assert version(cfg) == A[:7] and results(cfg)[0] == WENT_BACK
    assert "--after-cursor=cursor-1" in (tmp_path / "args").read_text()
    assert cli.main(["watch"], cfg) == 0, "nothing left to watch"


def test_the_watch_is_started_again_when_the_log_ends_early(cfg, updated, tmp_path, monkeypatch):
    monkeypatch.setattr(signins, "JOURNAL_BIN", "/bin/true")
    monkeypatch.setattr(cli.os, "geteuid", lambda: 0)
    assert cli.main(["watch"], cfg) == 1 and version(cfg) == B[:7]


def test_a_signed_in_update_is_not_watched(cfg, server, desk):  # noqa: F811
    update(cfg, server, B, 11, "second", out=False)
    unattended.watch(cfg, [opened(), closed()])
    assert version(cfg) == B[:7] and kwin(cfg) == "second"


@pytest.mark.parametrize("state,boot,expected", [
    ({"armed": {"boot": "x", "after": "CUR"}}, "x", ["--after-cursor=CUR"]),
    ({"armed": {"boot": "x", "after": None}}, "x", ["-b", "--lines=0"]),
    ({"armed": {"boot": "x", "after": "CUR"}}, "y", ["-b", "--no-tail"])])
def test_what_the_watcher_reads(state, boot, expected):
    command = unattended.follow_command(state, boot)
    assert command[:4] == ["journalctl", "-f", "-o", "json"] and command[-2:] == ["_UID=0", "_COMM=greetd"]
    assert all(word in command for word in expected)


def test_the_following_reader_gives_lines_and_ticks_and_ends_with_its_program(tmp_path):
    lines = [opened(), record("auth_error", mono=2)]
    for number, line in enumerate(lines):
        (tmp_path / str(number)).write_text(json.dumps(line) + "\n")
    program = tmp_path / "journalctl"
    program.write_text(f"#!/bin/sh\ncat {tmp_path}/0\nsleep 1\ncat {tmp_path}/1\n")
    program.chmod(0o755)
    got = list(unattended.follow([str(program)], tick=0.2))
    assert [r for r in got if r] == lines and None in got, "a tick while a person's session is open"


def test_the_boot_unit_says_it_once(cfg, updated, monkeypatch):
    monkeypatch.setattr(cli.os, "geteuid", lambda: 0)
    monkeypatch.setattr(cli.apply, "recover", lambda c, h: None)
    monkeypatch.setattr(signins, "read_boot_id", lambda c: "boot-2")
    monkeypatch.setattr(signins, "read_journal", journal(opened()))
    assert cli.main(["recover"], cfg) == 0
    assert results(cfg)[0] == WENT_BACK and not any("session package put back" in line for line in results(cfg))


class Systemctl:
    """Stands in for subprocess.run: remembers what was asked, `is-failed` answers as told."""

    def __init__(self, failed):
        self.failed, self.asked = failed, []

    def __call__(self, command, **kwargs):
        self.asked.append(command[1:])
        return subprocess.CompletedProcess(command, 0 if command[1] != "is-failed" or self.failed else 1, "", "")


@pytest.mark.parametrize("failed", [True, False])
def test_a_login_screen_systemd_gave_up_on_is_started_again_after_going_back(cfg, updated, monkeypatch, failed):
    """greetd may restart five times in 30 s; a screen that dies at once can use them up before the way back ends."""
    systemctl = Systemctl(failed)
    monkeypatch.setattr(unattended.subprocess, "run", systemctl)
    watched(cfg, died(1), died(3), died(5))
    assert version(cfg) == A[:7]
    started = [["reset-failed", "greetd.service"], ["start", "--no-block", "greetd.service"]]
    assert systemctl.asked == [["is-failed", "--quiet", "greetd.service"], *(started if failed else [])]
