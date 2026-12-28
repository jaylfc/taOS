"""When the worker stops waiting for the helper it cannot signal it (it is root
under sudo), so the helper must still get the end of its input and be reaped."""
from __future__ import annotations

import asyncio
import os
import sys

import pytest

from tinyagentos.worker import collector_provision as provision

# reads nothing at first, then everything up to the end of its input
_SLOW = f"""#!{sys.executable}
import os, sys, time
here = os.path.dirname(__file__)
with open(os.path.join(here, "pid"), "w") as f:
    f.write(str(os.getpid()))
time.sleep(1)
size = len(sys.stdin.buffer.read())
with open(os.path.join(here, "eof"), "w") as f:
    f.write(str(size))
"""


@pytest.fixture
def slow(tmp_path, monkeypatch):
    script = tmp_path / "sudo"
    script.write_text(_SLOW)
    script.chmod(0o755)
    monkeypatch.setattr(provision, "SUDO", str(script))
    return tmp_path


async def _until(condition, seconds=10):
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.05)


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [100, 1_000_000])  # fits in the pipe, or does not
@pytest.mark.parametrize("how", ["timeout", "cancel"])
async def test_a_helper_given_up_on_gets_the_end_of_its_input(slow, monkeypatch, how, size):
    payload = {"x": "a" * size}
    if how == "timeout":
        monkeypatch.setattr(provision, "_HELPER_TIMEOUT_S", 0.5)
        with pytest.raises(provision.HelperError):
            await provision.run_helper("state", payload)
    else:
        task = asyncio.ensure_future(provision.run_helper("state", payload))
        await _until((slow / "pid").exists)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    await _until((slow / "eof").exists, 5)
    pid = int((slow / "pid").read_text())
    # reaped: a child that only exited would still be listed
    await _until(lambda: not os.path.exists(f"/proc/{pid}"), 5)
