"""Everything in the controller that fetches into a checkout waits for its turn there."""
import asyncio
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

import tinyagentos
from tinyagentos.auto_update import AutoUpdateService
from tinyagentos.cluster_update import apply, git
from tinyagentos.routes import settings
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
    async def _memory_dir(config):
        return HERE

    monkeypatch.setattr(apply, "_memory_dir", _memory_dir)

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


# A program that leaves the work to a helper, as git does with the network. The
# helper keeps the output open and would live on when only the program is ended.
HELPER = 'sleep 60 & echo $! > "$PIDFILE"; wait'


async def _pid(file):
    for _ in range(100):
        if file.exists() and file.read_text().strip():
            return int(file.read_text())
        await asyncio.sleep(0.05)
    raise AssertionError("the helper never started")


async def _gone(pid):
    for _ in range(40):
        try:
            with open(f"/proc/{pid}/stat") as f:
                if f.read().rsplit(")", 1)[1].split()[0] == "Z":
                    return True
        except (FileNotFoundError, ProcessLookupError):
            return True
        await asyncio.sleep(0.05)
    return False


async def _by_git(folder):
    return await git.run(folder, "-c", f"alias.hang=!{HELPER}", "hang", timeout=1)


async def _by_settings(folder):
    return await settings._run_capture(["sh", "-c", HELPER], cwd=str(folder), timeout=1, helpers_too=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("start", [_by_git, _by_settings])
@pytest.mark.parametrize("how", ["too slow", "cancelled"])
async def test_what_hangs_ends_with_its_helpers_before_the_turn_is_given_back(tmp_path, monkeypatch, start, how):
    monkeypatch.setenv("PIDFILE", str(tmp_path / "pid"))
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)

    async def in_turn():
        async with git.turn(tmp_path):
            return await start(tmp_path)

    task = asyncio.create_task(in_turn())
    helper = await _pid(tmp_path / "pid")
    if how == "cancelled":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 10)
    else:
        assert (await asyncio.wait_for(task, 10))[0] == -1
    assert not git.turn(tmp_path).locked()
    assert await _gone(helper)


@pytest.mark.asyncio
async def test_the_pull_of_taosmd_waits_for_its_turn(tmp_path, monkeypatch):
    import subprocess as _sp
    _sp.run(["git", "init", "-q", "-b", "master", str(tmp_path)], check=True)
    _sp.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-q", "-m", "init"], cwd=tmp_path, check=True)
    ran = []

    async def capture(cmd, **kw):
        ran.append(cmd)
        return 1, "stopped here"

    monkeypatch.setattr("tinyagentos.memory_update._run_capture", capture)
    config = MagicMock(memory_url="http://127.0.0.1:7900", taosmd_dir=str(tmp_path), taosmd_restart_cmd="true")
    request = MagicMock()
    request.app.state.config = config
    async with git.turn(tmp_path):
        waiting = asyncio.create_task(settings._update_local_taosmd(request))
        await asyncio.wait({waiting}, timeout=0.3)
        assert not ran
    assert "stopped here" in (await asyncio.wait_for(waiting, 5))["error"]
    assert ran == [["git", "pull", "--ff-only"]]
