"""run_cmd must stop and reap the child on timeout, before the caller cleans up.

CodeRabbit (PR #4878, npm_installer.py:250): on a timeout ``run_cmd`` raised from
``wait_for`` without terminating or reaping the subprocess, so the installer's
outer handler removed the app directory while npm could still be writing in it.
``--die-with-parent`` does not help because the controller that runs the command
stays alive. These tests run a real child and require that it is gone by the time
``run_cmd`` gives up.
"""

from __future__ import annotations

import asyncio
import os

import pytest

from tinyagentos.installers.base import run_cmd


@pytest.mark.asyncio
async def test_run_cmd_timeout_terminates_and_reaps_the_child(tmp_path):
    pidfile = tmp_path / "pid"
    # ``exec sleep`` replaces the shell, so the recorded PID is the direct child
    # run_cmd created, and it outlives any timeout shorter than 30 s.
    cmd = ["sh", "-c", f"echo $$ > {pidfile}; exec sleep 30"]
    with pytest.raises(asyncio.TimeoutError):
        await run_cmd(cmd, timeout=1)
    pid = int(pidfile.read_text().strip())
    # The reaper must finish before run_cmd returns; poll briefly so a slow box
    # cannot make this flaky, then require the child to be gone.
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return  # terminated and reaped
        await asyncio.sleep(0.1)
    pytest.fail(f"child {pid} still running after run_cmd timed out")


@pytest.mark.asyncio
async def test_run_cmd_returns_output_and_code_on_success(tmp_path):
    code, output = await run_cmd(["sh", "-c", "echo hello"])
    assert code == 0
    assert output.strip() == "hello"