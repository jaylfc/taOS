"""Which tool may be started in which mode: only what was tried with that version."""
from __future__ import annotations

import pytest

from tinyagentos.coding_start import catalogue
from tinyagentos.coding_start.catalogue import HARNESSES, offer

HELP = """
  --dangerously-skip-permissions        Bypass all permission checks.
  --permission-mode <mode>              Permission mode to use for the session (choices: "acceptEdits", "auto",
                                        "bypassPermissions", "manual", "dontAsk", "plan")
  --settings <file-or-json>             Settings file or JSON string to load more settings from
"""


def ids(modes):
    return [m.id for m in modes]


@pytest.mark.parametrize("version", ["2.1.356", "2.1.357"])
def test_claude_code_in_a_tested_version(version):
    assert ids(offer("claude-code", f"{version} (Claude Code)", HELP)) == ["plan", "ask", "edits", "auto", "no-checks"]


def test_every_mode_is_an_explicit_flag():
    for h in HARNESSES.values():
        for m in h.modes:
            assert m.args and all(a.startswith("--") or a.isalnum() for a in m.args), (h.id, m.id)


def test_the_pin_is_the_yes_of_this_one_session():
    """The tool's own question about "no checks" is answered on the command line, not in the person's settings."""
    modes = {m.id: m for m in HARNESSES["claude-code"].modes}
    assert modes["no-checks"].command == ("--dangerously-skip-permissions", "--settings", '{"skipDangerousModePermissionPrompt":true}')
    assert all(m.command == m.args for m in HARNESSES["claude-code"].modes if not m.needs_pin)
    gone = HELP.replace("--settings <file-or-json>", "--config <file>")
    assert ids(offer("claude-code", "2.1.356", gone)) == ["plan", "ask", "edits", "auto"]
    assert catalogue.report("claude-code", "2.1.356", gone) == ["mode no-checks: --settings is not in --help"]


def test_every_tool_that_can_be_started_has_the_name_tuiui_knows():
    """From tuiui's own list (src/codetool.rs). Under another one the session is in no list of sessions."""
    assert {h.id: h.runs_as for h in HARNESSES.values() if h.modes} == {"claude-code": "claude"}


def test_only_without_checks_needs_the_pin():
    modes = {m.id: m for m in HARNESSES["claude-code"].modes}
    assert [i for i, m in modes.items() if m.needs_pin] == ["no-checks"]
    assert modes["ask"].args == ("--permission-mode", "manual")


@pytest.mark.parametrize("version", ["2.1.355", "2.1.358", "2.2.0", "3.0.0", "", "unknown", "2.1", "12.1.356", "2.1.3560", "2.1.356-beta.1"])
def test_another_version_is_not_offered(version):
    assert offer("claude-code", version, HELP) == ()


def test_a_mode_whose_flag_or_value_is_gone_is_not_offered():
    assert ids(offer("claude-code", "2.1.356", HELP.replace('"manual"', '"default"'))) == ["plan", "edits", "auto", "no-checks"]
    assert ids(offer("claude-code", "2.1.356", HELP.replace("--dangerously-skip-permissions", "--x"))) == ["plan", "ask", "edits", "auto"]


def test_part_of_a_word_is_no_flag():
    # "auto" is in "autofix", "--permission-mode" in "--permission-mode-file"
    text = HELP.replace('"auto"', '"autofix"')
    assert "auto" not in ids(offer("claude-code", "2.1.356", text))
    assert ids(offer("claude-code", "2.1.356", HELP.replace("--permission-mode ", "--permission-mode-file "))) == ["no-checks"]


def test_a_value_of_another_flag_does_not_count():
    text = '  --permission-mode <mode>  (choices: "plan")\n  --other <x>  (choices: "manual")\n'
    assert ids(offer("claude-code", "2.1.356", text)) == ["plan"]


def test_all_fourteen_are_known_and_only_tried_ones_are_offered():
    assert len(HARNESSES) == 14
    assert [h.id for h in HARNESSES.values() if h.tested] == ["claude-code"]
    for h in HARNESSES.values():
        if not h.tested:
            assert h.modes == () and offer(h.id, "1.0.0", HELP) == ()
    assert offer("no-such-tool", "1.0.0", HELP) == ()


def test_the_upstream_check_says_what_is_missing(capsys):
    assert catalogue.report("claude-code", "2.1.356", HELP) == []
    assert catalogue.report("claude-code", "2.1.400", HELP) == ["version 2.1.400 is not tested (tested: 2.1.356, 2.1.357)"]
    assert catalogue.report("claude-code", "2.1.356", HELP.replace('"manual"', "")) == ["mode ask: --permission-mode manual is not in --help"]
