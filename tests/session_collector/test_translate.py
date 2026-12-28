"""One ``tuiui ps`` row becomes one wire row, or nothing."""
from __future__ import annotations

import json

import pytest

from .conftest import app_line


def _translate(**over):
    from tinyagentos.session_collector.translate import wire_row

    return wire_row(app_line(**over)["app"], "inst", "run", home="/home/sentinel-user")


def test_only_the_listed_fields_leave_the_machine():
    got = _translate()
    assert got == {
        "instance": "inst", "run": "run", "id": "1", "tool": "claude", "project": "website",
        "state": "working", "state_since": "2026-12-23T04:26:40Z",
        "tool_pid": 4101, "tool_started": 812399,
    }
    assert "sentinel" not in json.dumps(got)


def test_the_tools_folder_wins_over_the_apps():
    assert _translate(tool_cwd=None)["project"] == "started-here"
    assert _translate(tool_cwd=None, cwd=None)["project"] is None


def test_blocked_is_waiting_and_zero_is_no_time():
    got = _translate(state="blocked", state_since=0)
    assert (got["state"], got["state_since"]) == ("waiting", None)
    assert _translate(state="paused")["state"] == "paused"


@pytest.mark.parametrize("folder", [
    "/home/sentinel-user", "/home/someone-else", "/Users/someone", "/root", "/",
    "/srv/~x", "/srv/two\nlines", "relative",
])
def test_a_home_directory_or_odd_folder_sends_no_project(folder):
    assert _translate(tool_cwd=folder)["project"] is None


@pytest.mark.parametrize("over", [
    {"tool": None}, {"alive": False}, {"state": "exited"}, {"tool": "Not A Tool"},
    {"id": None},
])
def test_rows_that_stay_on_the_machine(over):
    assert _translate(**over) is None


def test_three_odd_optional_fields_do_not_hold_the_row_back():
    row = _translate(tool_cwd="/srv/" + "x" * 101, tool_pid=-1, tool_started=-1)
    assert row is not None
    assert (row["project"], row["tool_pid"], row["tool_started"]) == (None, None, None)
