"""When a signed-out update is judged: at the failed sign-in itself by the watcher, else at the next boot."""
import json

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


def test_a_login_screen_that_does_not_come_back(cfg, updated):
    unattended.watch(cfg, [record("greeter_exited", mono=5)])
    assert version(cfg) == A[:7] and kwin(cfg) == "first"


def test_one_restart_after_a_failed_sign_in_is_enough(cfg, updated):
    assert restarts(cfg, [opened()]) == [True]
    assert version(cfg) == A[:7] and results(cfg)[0] == WENT_BACK


def test_restarts_with_a_waiting_login_screen_do_not_use_up_the_trial(cfg, updated):
    assert restarts(cfg, *[greeter_up(60)] * 5) == [False] * 5
    assert version(cfg) == B[:7]


def test_starts_where_no_login_screen_is_seen_to_work_go_back(cfg, updated):
    assert restarts(cfg, [], [], []) == [False, False, True]
    assert version(cfg) == A[:7] and kwin(cfg) == "first"


def test_at_boot_a_login_screen_that_died_goes_back_at_once(cfg, updated):
    assert restarts(cfg, [record("greeter_exited", mono=5)]) == [True]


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
