"""Everything in the controller that fetches into a checkout waits for its turn there."""
import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

import tinyagentos
from tinyagentos.auto_update import AutoUpdateService
from tinyagentos.cluster_update import apply, git
from tinyagentos.update_runner import switch_to_branch

HERE = Path(tinyagentos.__file__).parent.parent


async def settings_check(client):
    await client.get("/api/settings/update-check")


async def settings_install(client):
    await client.post("/api/settings/update", json={})


async def look_in_the_background(client):
    settings = MagicMock(get_preference=AsyncMock(return_value={}))
    await AutoUpdateService(HERE, None, settings)._probe_remote()


async def branch_change(client):
    await switch_to_branch("dev", HERE)


async def memory_part(client):
    await apply.memory_target(None)


@pytest.mark.asyncio
@pytest.mark.parametrize("caller", [
    settings_check, settings_install, look_in_the_background, branch_change, memory_part])
async def test_a_fetch_waits_until_the_other_one_is_done(client, monkeypatch, caller):
    fetches = []

    async def no_program(*args, **kw):
        if "fetch" in args:
            fetches.append(args)
        failed = "fetch" in args   # nothing after the fetch runs
        out = b"dev" if "--abbrev-ref" in args else b""
        return MagicMock(returncode=1 if failed else 0, communicate=AsyncMock(return_value=(out, b"")),
                         wait=AsyncMock(return_value=0))

    monkeypatch.setattr(asyncio, "create_subprocess_exec", no_program)
    monkeypatch.setattr("tinyagentos.update_preflight.check_preflight", lambda *a: [])
    monkeypatch.setattr(apply, "_memory_dir", lambda config: HERE)

    async def call():
        try:
            await caller(client)
        except git.GitError:
            pass

    async with git.turn(HERE):
        waiting = asyncio.create_task(call())
        done, _ = await asyncio.wait({waiting}, timeout=0.5)
        assert not done and not fetches
    await asyncio.wait_for(waiting, 10)
    assert len(fetches) == 1
