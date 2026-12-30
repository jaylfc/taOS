"""The way back of the memory update, and the cases in which nothing may be touched (tsk-2i2vr3)."""
from __future__ import annotations

import asyncio
import os
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from test_memory_update import _clone, _git, _health_handler, _init_repo, _make_request, _write_exe
from tinyagentos import memory_health, memory_update


@pytest.fixture(autouse=True)
def _no_real_bus(monkeypatch):
    monkeypatch.setattr(memory_update, "_announce_restart", AsyncMock(return_value=True))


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


def _systemd(tmp_path, monkeypatch, *, user=False, workdir="", command="serve"):
    """A systemctl that knows one taosmd service, started with the real Python of this test run."""
    bin_dir = tmp_path / "sbin"
    bin_dir.mkdir()
    shift = 'if [ "$1" = --user ]; then shift; U=1; else U=0; fi'
    _write_exe(bin_dir / "systemctl", f"""#!/bin/sh
{shift}
[ "$1" = show ] && [ $U = {int(user)} ] || {{ echo LoadState=not-found; exit 0; }}
echo LoadState=loaded
echo "ExecStart={{ path={sys.executable} ; argv[]={sys.executable} -m taosmd {command} ; ignore_errors=no ; }}"
echo "WorkingDirectory={workdir}"
""")
    _write_exe(bin_dir / "sudo", "#!/bin/sh\nexit 0\n")
    monkeypatch.setenv("PATH", f"{bin_dir}:" + os.environ["PATH"])
    return SimpleNamespace(memory_url="http://127.0.0.1:7900", taosmd_dir="", taosmd_restart_cmd="")


def _source(tmp_path):
    _init_repo(tmp_path / "origin")
    checkout = _clone(tmp_path / "origin", tmp_path / "checkout")
    (checkout / "taosmd").mkdir(exist_ok=True)
    (checkout / "taosmd" / "__init__.py").touch()
    return checkout


@pytest.mark.asyncio
@pytest.mark.parametrize("user", [False, True])
async def test_a_service_that_runs_from_its_working_folder_is_found(tmp_path, monkeypatch, user):
    """The controller's own case: taosmd is in the working folder, not in the service's Python."""
    checkout = _source(tmp_path)

    async def not_installed(_python):
        raise AssertionError("the working folder comes first")

    monkeypatch.setattr(memory_update, "_service_python_dir", not_installed)
    res = await memory_update.find_local(_systemd(tmp_path, monkeypatch, user=user, workdir=checkout))
    assert isinstance(res, memory_update.Found), res
    assert (res.folder, res.python) == (checkout, sys.executable)
    assert res.restart_argv[-2:] == ["restart", "taosmd"]
    assert ("--user" in res.restart_argv, "sudo" in res.restart_argv) == (user, not user)


@pytest.mark.asyncio
async def test_a_working_folder_without_the_program_is_not_taken(tmp_path, monkeypatch):
    checkout = _source(tmp_path)
    (checkout / "taosmd" / "__init__.py").unlink()
    monkeypatch.setattr(memory_update, "_service_python_dir", AsyncMock(return_value=None))
    res = await memory_update.find_local(_systemd(tmp_path, monkeypatch, workdir=checkout))
    assert isinstance(res, memory_update.Skip) and res.notify


@pytest.mark.asyncio
async def test_a_service_that_answers_but_is_not_known_is_said(tmp_path):
    req = _make_request(memory_url="http://127.0.0.1:7900", handler=_health_handler("a" * 40))
    nothing = memory_update.Skip("There is no memory service on this machine.", none_found=True)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=nothing)):
        report = await memory_update.update_local_taosmd(req)
    assert "by hand" in report["skipped"]
    assert len(req.app.state.notifications.items) == 1


def _reads(statuses, commit):
    """/health always reports *commit*; the message reads answer *statuses* in turn, the last one for good."""
    left = list(statuses)
    healthy = _health_handler(commit)

    def handler(url):
        if "/a2a/messages" in url:
            return httpx.Response(left.pop(0) if len(left) > 1 else left[0], json={})
        return healthy(url)

    return _make_request(memory_url="http://127.0.0.1:7900", handler=handler)


@pytest.mark.asyncio
@pytest.mark.parametrize("before, after, works", [
    (200, 200, True), (401, 401, True), (403, 200, True), (200, 401, False), (401, 403, False)])
async def test_a_service_that_wants_a_token_is_compared_with_itself(monkeypatch, before, after, works):
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    monkeypatch.setattr(memory_health, "_VERIFY_TIMEOUT", 0.05)
    req = _reads([before, after], "a" * 40)
    reads = await memory_health.reads_expected(req.app.state.http_client, "http://127.0.0.1:7900")
    assert (await memory_health._verify_running(req, "a" * 40, reads) is None) is works


@pytest.mark.asyncio
@pytest.mark.parametrize("patience, works", [(300, True), (0, False)])
async def test_a_slow_first_read_gets_its_own_time(monkeypatch, patience, works):
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    monkeypatch.setattr(memory_health, "_VERIFY_TIMEOUT", 0)
    monkeypatch.setattr(memory_health, "_READ_TIMEOUT", patience)
    assert (await memory_health._verify_running(_reads([503, 503, 200], "a" * 40), "a" * 40) is None) is works


@pytest.mark.asyncio
@pytest.mark.parametrize("new_line, works", [("", True), ("echo b needs c", False)])
async def test_a_package_conflict_from_before_is_not_the_fault_of_the_update(tmp_path, monkeypatch, new_line, works):
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    flag = tmp_path / "installed"
    script = (f"case \"$@\" in *install*) touch {flag};; *check*) echo a needs b; "
              f"[ -e {flag} ] && {{ {new_line or ':'}; }}; exit 1;; esac")
    req, found, old, _log = _behind(tmp_path, script, lambda old: _health_handler(old, commit_header=False))
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert report.get("updated", False) is works, report
    assert works or ("b needs c" in report["error"] and "a needs b" not in report["error"])
