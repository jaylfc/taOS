"""Grok Build CLI driver: one ``grok`` headless run per turn.

Shared by the per-agent container bridge and the taOS Agent harness
(tinyagentos/scripts/grok_build_bridge/grok_cli.py). Pins the command line
verified against grok 1.0.112 --help, the minimal child environment, the
prompt-file transport (a DM starting with ``-`` or ``/`` is never parsed as a
flag or a command) and the parsing of the real error object.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BRIDGE_PKG_PARENT = REPO_ROOT / "tinyagentos" / "scripts"
if str(BRIDGE_PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(BRIDGE_PKG_PARENT))

from grok_build_bridge import grok_cli  # noqa: E402
from grok_fake_cli import (  # noqa: E402
    ERROR_NOT_SIGNED_IN,
    dumped_argv,
    dumped_env,
    ok_json,
    write_stub,
)

KEY = "xai-TESTKEY0123456789abcdef"


# ---------------------------------------------------------------- argv
def test_argv_first_turn_is_headless_json_in_workspace():
    argv = grok_cli.build_argv("/usr/local/bin/grok", prompt_file="/tmp/p.txt",
                               workspace="/root/grok-work")
    assert argv == [
        "/usr/local/bin/grok", "--prompt-file", "/tmp/p.txt", "--verbatim",
        "--output-format", "json", "--cwd", "/root/grok-work",
        "--always-approve", "--no-auto-update",
    ]


def test_argv_resume_and_model():
    argv = grok_cli.build_argv("grok", prompt_file="/p", workspace="/w",
                               session_id="ses-9", model="grok-build")
    assert argv[argv.index("--resume") + 1] == "ses-9"
    assert argv[argv.index("--model") + 1] == "grok-build"
    assert "-p" not in argv, "the prompt never rides on argv"


# ---------------------------------------------------------------- env
def test_child_env_is_minimal_and_carries_key_only_when_given(monkeypatch):
    monkeypatch.setenv("TAOS_LOCAL_TOKEN", "tok-should-not-leak")
    monkeypatch.setenv("XAI_API_KEY", "bridge-env-key-should-not-leak")
    env = grok_cli.child_env("/root")
    assert env["HOME"] == "/root"
    assert env["GROK_DISABLE_AUTOUPDATER"] == "1"
    assert env["NO_COLOR"] == "1"
    assert "XAI_API_KEY" not in env
    assert not any(k.startswith("TAOS_") for k in env)
    env2 = grok_cli.child_env("/root", key=KEY)
    assert env2["XAI_API_KEY"] == KEY
    assert set(env2) - set(env) == {"XAI_API_KEY"}


def test_read_key_file(tmp_path):
    f = tmp_path / "grok.env"
    assert grok_cli.read_key_file(f) is None
    f.write_text(f"# comment\nXAI_API_KEY={KEY}\n")
    assert grok_cli.read_key_file(f) == KEY
    f.write_text("XAI_API_KEY=\n")
    assert grok_cli.read_key_file(f) is None


# ---------------------------------------------------------------- parsing
def test_parse_success_pretty_json():
    r = grok_cli.parse_output(ok_json("hi there", "ses-7"), "", 0)
    assert r.ok and r.text == "hi there" and r.session_id == "ses-7" and r.error == ""


def test_parse_success_falls_back_to_result_and_snake_case_id():
    r = grok_cli.parse_output('{"type":"result","is_error":false,"result":"x","session_id":"s"}', "", 0)
    assert r.ok and r.text == "x" and r.session_id == "s"


def test_parse_real_not_signed_in_error():
    stderr = "Error: Not signed in. To authenticate without a browser, run:\n"
    r = grok_cli.parse_output(ERROR_NOT_SIGNED_IN + "\n", stderr, 1)
    assert not r.ok
    assert r.error.startswith("Not signed in.")
    assert "grok login --device-code" in r.error
    assert r.session_id is None


def test_parse_is_error_result_is_an_error():
    body = '{"type":"result","subtype":"error_max_turns","is_error":true,"result":"","sessionId":"s"}'
    r = grok_cli.parse_output(body, "", 0)
    assert not r.ok
    assert "error_max_turns" in r.error


def test_parse_garbage_uses_stderr_tail():
    r = grok_cli.parse_output("not json", "boom\nError: network down\n", 1)
    assert not r.ok and r.error == "Error: network down"


# ---------------------------------------------------------------- run_turn
@pytest.mark.asyncio
async def test_run_turn_sends_prompt_by_file_and_returns_reply(tmp_path):
    stub = write_stub(tmp_path / "bin", ok_json("pong", "ses-1"))
    ws = tmp_path / "ws"
    ws.mkdir()
    r = await grok_cli.run_turn(stub, "-rf / and /help", workspace=str(ws),
                                home=str(tmp_path), key=KEY, timeout=10)
    assert r.ok and r.text == "pong" and r.session_id == "ses-1"
    d = tmp_path / "bin"
    argv = dumped_argv(d)
    assert "-rf / and /help" not in argv
    assert (d / "dump.prompt").read_text() == "-rf / and /help"
    assert (d / "dump.prompt_mode").read_text().strip() == "600"
    assert (d / "dump.cwd").read_text().strip() == str(ws)
    assert (d / "dump.stdin").read_text() == "", "stdin must be closed (DEVNULL)"
    assert dumped_env(d)["XAI_API_KEY"] == KEY
    prompt_file = argv[argv.index("--prompt-file") + 1]
    assert not os.path.exists(prompt_file), "the prompt file is removed after the turn"


@pytest.mark.asyncio
async def test_run_turn_not_signed_in(tmp_path):
    stub = write_stub(tmp_path / "bin", ERROR_NOT_SIGNED_IN, rc=1,
                      stderr="Error: Not signed in.")
    r = await grok_cli.run_turn(stub, "hi", workspace=str(tmp_path), home=str(tmp_path),
                                key=None, timeout=10)
    assert not r.ok and r.returncode == 1
    assert "grok login" in r.error
    assert "XAI_API_KEY" not in dumped_env(tmp_path / "bin")


@pytest.mark.asyncio
async def test_run_turn_timeout_kills(tmp_path):
    stub = write_stub(tmp_path / "bin", ok_json(), sleep=30)
    r = await grok_cli.run_turn(stub, "hi", workspace=str(tmp_path), home=str(tmp_path),
                                key=None, timeout=0.3)
    assert r.timed_out and not r.ok
    assert r.returncode == -1


@pytest.mark.asyncio
async def test_timeout_kills_tool_processes_too(tmp_path):
    """--always-approve lets grok start tools; a timed-out turn must not leave
    them running (the whole process group is killed)."""
    d = tmp_path / "bin"
    stub = write_stub(d, ok_json(), sleep=30)
    body = Path(stub).read_text().replace(
        "sleep 30", f'sleep 60 & echo $! > "{d}/child.pid"; sleep 30')
    Path(stub).write_text(body)
    r = await grok_cli.run_turn(stub, "hi", workspace=str(tmp_path), home=str(tmp_path),
                                key=None, timeout=0.5)
    assert r.timed_out
    pid = int((d / "child.pid").read_text())
    import asyncio as _a
    for _ in range(20):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        await _a.sleep(0.05)
    else:
        os.kill(pid, 9)
        pytest.fail("grok's child process survived the timeout")


@pytest.mark.asyncio
async def test_run_turn_missing_binary_raises(tmp_path):
    with pytest.raises(grok_cli.GrokBinaryNotFoundError):
        await grok_cli.run_turn(str(tmp_path / "nope"), "hi", workspace=str(tmp_path),
                                home=str(tmp_path), key=None, timeout=5)


@pytest.mark.asyncio
async def test_key_and_prompt_never_logged(tmp_path, caplog):
    stub = write_stub(tmp_path / "bin", ERROR_NOT_SIGNED_IN, rc=1)
    with caplog.at_level(logging.DEBUG):
        await grok_cli.run_turn(stub, "secret words", workspace=str(tmp_path),
                                home=str(tmp_path), key=KEY, timeout=10)
    assert KEY not in caplog.text
    assert "secret words" not in caplog.text
