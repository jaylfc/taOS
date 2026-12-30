"""The way back of the memory update, and the cases in which nothing may be touched (tsk-2i2vr3)."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from tests.test_memory_update import _clone, _git, _health_handler, _init_repo, _make_request, _write_exe
from tinyagentos import memory_update


def _behind(tmp_path, py_script: str, handler):
    """A checkout one version behind its origin, with a recording python and restart command."""
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    py = _write_exe(bin_dir / "python3", f"#!/bin/sh\necho \"$@\" >> {log}\n{py_script}\nexit 0\n")
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout),
                        taosmd_restart_cmd=str(restart), handler=handler(old))
    found = memory_update.Found(folder=checkout, python=str(py), restart_argv=[str(restart)])
    return req, found, old, log


@pytest.mark.asyncio
async def test_packages_that_failed_to_install_are_put_back(tmp_path):
    flag = tmp_path / "failed"
    req, found, old, log = _behind(
        tmp_path, f"case \"$@\" in *install*) [ -e {flag} ] || {{ touch {flag}; exit 1; }};; esac", _health_handler)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    calls = log.read_text().splitlines()
    assert sum("install" in c for c in calls) == 2   # the new ones, then the old ones again
    assert report["restored"] is True and "The old version still runs." in report["error"]


@pytest.mark.asyncio
async def test_old_packages_that_do_not_come_back_are_not_called_restored(tmp_path):
    req, found, old, log = _behind(tmp_path, "case \"$@\" in *install*) exit 1;; esac", _health_handler)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert report["restored"] is False
    assert "could not be put back" in report["error"]
    assert _git(found.folder, "rev-parse", "HEAD") == old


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
async def test_a_folder_that_cannot_be_reset_is_not_called_restored(tmp_path, monkeypatch):
    from tinyagentos import memory_health

    req, found, old, _log = _behind(tmp_path, "case \"$@\" in *check*) exit 1;; esac", _health_handler)
    real = memory_health.git.run

    async def no_reset(folder, *args, **kwargs):
        return (1, "locked") if args[0] == "reset" else await real(folder, *args, **kwargs)

    monkeypatch.setattr(memory_health.git, "run", no_reset)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert report["restored"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("give_commit", [False, True])
async def test_the_version_that_runs_already_is_left_alone(tmp_path, give_commit):
    """Also when the service does not say which version it runs: no packages, no restart."""
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd="false",
                        handler=_health_handler(old, commit_header=False))
    found = memory_update.Found(folder=checkout, python="/bin/false", restart_argv=["false"])
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req, old if give_commit else None)
    assert report == {"updated": False, "current": True, "commit": old, "restarted": False}


@pytest.mark.asyncio
async def test_already_newest_but_nobody_can_ask_the_service(tmp_path):
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd="false",
                        handler=_health_handler(old))
    req.app.state.http_client = None
    found = memory_update.Found(folder=checkout, python=None, restart_argv=["false"])
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert report == {"error": "the memory service could not be asked"}


@pytest.mark.asyncio
async def test_no_way_back_means_no_update(tmp_path, monkeypatch):
    req, found, old, log = _behind(tmp_path, "", _health_handler)
    real = memory_update.git.run

    async def no_head(folder, *args, **kwargs):
        return (128, "bad") if args == ("rev-parse", "HEAD") else await real(folder, *args, **kwargs)

    monkeypatch.setattr(memory_update.git, "run", no_head)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert "no way back" in report["error"]
    assert _git(found.folder, "rev-parse", "HEAD") == old and not log.exists()
