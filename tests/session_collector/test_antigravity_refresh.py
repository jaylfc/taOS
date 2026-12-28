"""The state of an Antigravity row is read in another thread than the one that
hears tuiui. A row that ended or was told anew meanwhile stays as tuiui said."""
from __future__ import annotations

import json

import pytest

from tinyagentos.session_collector import antigravity_session
from tinyagentos.session_collector.tuiui import Instance

from .conftest import READY, app_line, hello
from .test_antigravity_sessions import agy_line


def heard(instance, *lines):
    for line in lines:
        assert instance._take(json.dumps(line).encode())


@pytest.fixture
def instance():
    one = Instance(None, tuiui="tuiui", home=None, retry_after=1, restart_after=1, silence=1, changed=lambda: None)
    heard(one, hello(), agy_line(2), app_line(3), READY)
    assert set(one.rows) == {"2", "3"}
    return one


def while_reading(monkeypatch, happens):
    def state_of_session(session, home, now=None):
        happens()
        return "idle", None
    monkeypatch.setattr(antigravity_session, "state_of_session", state_of_session)


def test_the_state_read_reaches_the_row(instance, monkeypatch):
    while_reading(monkeypatch, lambda: None)
    assert instance.refresh() is True
    assert instance.rows["2"]["state"] == "idle"
    assert instance.refresh() is False


def test_a_session_that_ends_while_its_state_is_read_does_not_come_back(instance, monkeypatch):
    while_reading(monkeypatch, lambda: heard(instance, {"event": "gone", "id": 2}))
    assert instance.refresh() is False
    assert set(instance.rows) == {"3"}


def test_what_tuiui_says_while_the_state_is_read_wins(instance, monkeypatch):
    while_reading(monkeypatch, lambda: heard(instance, agy_line(2, state="waiting")))
    assert instance.refresh() is False
    assert instance.rows["2"]["state"] == "waiting"


def test_a_list_that_begins_again_leaves_the_last_whole_one_alone(instance, monkeypatch):
    while_reading(monkeypatch, lambda: None)
    before = dict(instance.rows)
    heard(instance, hello(), agy_line(2, tool_pid=9999))
    assert instance.refresh() is False
    assert instance.rows == before
    heard(instance, READY)
    assert instance.refresh() is True
    assert instance.rows["2"]["state"] == "idle"


@pytest.mark.parametrize("lines", [(), (agy_line(2), app_line(3), READY)], ids=["begun", "ended"])
def test_a_state_read_before_the_list_began_again_is_dropped(instance, monkeypatch, lines):
    before = dict(instance.rows)
    while_reading(monkeypatch, lambda: heard(instance, hello(), *lines))
    assert instance.refresh() is False
    assert instance.rows == before
