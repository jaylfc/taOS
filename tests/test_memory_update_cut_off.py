"""An update of the memory service that is cancelled while it restarts the service."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from test_memory_update import _git, _health_handler, _write_exe
from test_memory_update_way_back import _behind
from tinyagentos import memory_update


@pytest.mark.asyncio
async def test_cut_off_during_the_restart_command_starts_the_old_version_again(tmp_path, monkeypatch):
    req, found, old, log = _behind(tmp_path, "", _health_handler)

    async def cut_off(_argv, _cwd):
        raise asyncio.CancelledError

    monkeypatch.setattr(memory_update, "_restart", cut_off)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        with pytest.raises(asyncio.CancelledError):
            await memory_update.update_local_taosmd(req)
    assert _git(found.folder, "rev-parse", "HEAD") == old
    assert log.read_text().splitlines().count("restart") == 1


@pytest.mark.asyncio
async def test_a_restart_that_was_cut_off_does_nothing_after_the_way_back(tmp_path):
    """The first restart waits before it acts, in a process of its own. Cancelled there, it must not act later."""
    req, found, _old, log = _behind(tmp_path, "", _health_handler)
    began = tmp_path / "began"
    _write_exe(Path(found.restart_argv[0]),
               f"#!/bin/sh\nif [ -e {began} ]; then echo restart >> {log}; exit 0; fi\n"
               f"touch {began}\n/bin/sh -c 'sleep 1.5; echo late >> {log}'\n")
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        update = asyncio.create_task(memory_update.update_local_taosmd(req))
        for _ in range(500):
            if began.exists():
                break
            await asyncio.sleep(0.01)
        assert began.exists()
        update.cancel()
        with pytest.raises(asyncio.CancelledError):
            await update
    await asyncio.sleep(2)
    said = log.read_text().splitlines()
    assert "restart" in said and "late" not in said
