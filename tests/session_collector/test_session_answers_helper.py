"""A helper whose file cannot be read once is not told again."""
from __future__ import annotations

import os

import pytest

from tinyagentos.session_collector.answers import Answers

from .test_answers import add, answered
from .test_read_session import ID

KEY = ("i", "r", "id")


class _Collector:
    def __init__(self, working=True):
        self.answers, self.working_now = {}, working

    def working(self, tool):
        return [(KEY, ID)] if self.working_now else []

    def listed(self, tool):
        return {ID}

    def set_answers(self, found):
        self.answers = found


def test_a_helper_that_could_not_be_read_once_is_not_told_again(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads a file without permission")
    folder = tmp_path / ".claude" / "projects" / "-srv"
    folder.mkdir(parents=True)
    (folder / f"{ID}.jsonl").write_text("")
    helper = folder / ID / "subagents" / "agent-1.jsonl"
    add(helper, answered("b", "claude-haiku-5-5"))
    collector = _Collector()
    answers = Answers(collector, home=str(tmp_path))

    answers.look()  # the session is first seen: what was is no news
    add(helper, answered("c", "claude-haiku-5-5"))
    answers.look()
    assert [a["model"] for a in collector.answers[KEY]] == ["claude-haiku-5-5"]

    os.chmod(helper, 0)
    answers.look()
    os.chmod(helper, 0o600)
    add(helper, answered("d", "claude-sonnet-5-6"))
    answers.look()
    assert [a["model"] for a in collector.answers[KEY]] == [
        "claude-haiku-5-5", "claude-sonnet-5-6"]


def test_a_helper_whose_file_is_gone_is_forgotten(tmp_path):
    folder = tmp_path / ".claude" / "projects" / "-srv"
    folder.mkdir(parents=True)
    (folder / f"{ID}.jsonl").write_text("")
    helper = folder / ID / "subagents" / "agent-1.jsonl"
    add(helper, answered("b", "claude-haiku-5-5"))
    answers = Answers(_Collector(), home=str(tmp_path))
    answers.look()
    assert str(helper) in answers._files[ID]
    helper.unlink()
    answers.look()
    assert str(helper) not in answers._files[ID]
