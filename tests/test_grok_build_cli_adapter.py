"""Grok Build CLI adapter for the taOS Agent chat route (mirrors the kilo one).

``grok --output-format json`` returns one object per turn, so a successful
turn is the whole reply as one ``delta`` (the chat route streams deltas only)
then the ``final``; a failed turn is one ``error``.
"""
from __future__ import annotations

import pytest
from grok_fake_cli import ERROR_NOT_SIGNED_IN, dumped_argv, ok_json, write_stub

from tinyagentos.adapters.grok_build_cli_adapter import (
    GrokBuildCliAdapter,
    GrokBuildCliConfig,
)
from tinyagentos.grok_build_runtime import GrokBuildHarness

SECRET = "xai-ADAPTERSECRET0001"


def _adapter(tmp_path, stdout, replies, *, rc=0, system="sys prompt"):
    stub = write_stub(tmp_path / "bin", stdout, rc=rc)
    h = GrokBuildHarness(home=tmp_path / "home", key=SECRET, binary=stub)
    h.write_home()
    return GrokBuildCliAdapter(GrokBuildCliConfig(harness=h, system=system), replies.append)


@pytest.mark.asyncio
async def test_prompt_emits_final_and_stores_session(tmp_path):
    replies: list[dict] = []
    a = _adapter(tmp_path, ok_json("pong", "ses-1"), replies)
    assert await a.ensure_session() is None
    await a.prompt("hello", trace_id="t1")
    assert replies == [{"kind": "delta", "trace_id": "t1", "content": "pong"},
                       {"kind": "final", "trace_id": "t1", "content": "pong"}]
    assert a.session_id == "ses-1"
    await a.close()


@pytest.mark.asyncio
async def test_attachments_give_one_error(tmp_path):
    replies: list[dict] = []
    a = _adapter(tmp_path, ok_json(), replies)
    await a.prompt("x", trace_id="t", attachments=[{"url": "u"}])
    assert [r["kind"] for r in replies] == ["error"]
    assert "not supported" in replies[0]["error"]


@pytest.mark.asyncio
async def test_failed_turn_emits_error_with_the_cli_message(tmp_path):
    replies: list[dict] = []
    a = _adapter(tmp_path, ERROR_NOT_SIGNED_IN, replies, rc=1)
    await a.prompt("x", trace_id="t")
    assert [r["kind"] for r in replies] == ["error"]
    assert "Not signed in" in replies[0]["error"]
    assert "grok-build" in replies[0]["error"]
    assert a.session_id is None, "a failed turn never stores a session"


@pytest.mark.asyncio
async def test_first_turn_prefixes_system_prompt_second_does_not(tmp_path):
    replies: list[dict] = []
    a = _adapter(tmp_path, ok_json("pong", "s2"), replies)
    await a.prompt("hello")
    assert (tmp_path / "bin" / "dump.prompt").read_text() == "sys prompt\n\nhello"
    await a.prompt("again")
    assert (tmp_path / "bin" / "dump.prompt").read_text() == "again"
    argv = dumped_argv(tmp_path / "bin")
    assert argv[argv.index("--resume") + 1] == "s2"
