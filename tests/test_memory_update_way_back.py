"""The way back of the memory update, and the cases in which nothing may be touched (tsk-2i2vr3)."""
from __future__ import annotations

import asyncio
from pathlib import Path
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


@pytest.mark.asyncio
async def test_failed_pull_that_moved_head_rolls_back(tmp_path, monkeypatch):
    """A pull that exits nonzero but advanced HEAD must be rolled back."""
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")

    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout),
                        taosmd_restart_cmd="echo restart", handler=_health_handler(old))
    found = memory_update.Found(folder=checkout, python=None, restart_argv=["echo", "restart"])

    moved = []

    async def failing_pull(cmd, *, cwd=None, helpers_too=False, timeout=None, env=None):
        if cmd[:2] == ["git", "pull"]:
            # simulate fast-forward applied but command then failed (e.g. hook timeout)
            _git(cwd, "pull", "-q", "--ff-only")
            moved.append(_git(cwd, "rev-parse", "HEAD"))
            return 1, "hook failed"
        return 0, ""

    monkeypatch.setattr(memory_update, "_run_capture", failing_pull)
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    monkeypatch.setattr(memory_health, "_VERIFY_TIMEOUT", 0.05)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert moved and moved[0] != old
    assert "git pull failed" in report["error"]
    assert _git(checkout, "rev-parse", "HEAD") == old
    assert report.get("restored") is True


@pytest.mark.asyncio
async def test_announce_failure_is_reported(tmp_path, monkeypatch):
    """Announcement result must be returned, not hardcoded True."""
    origin = tmp_path / "origin"
    _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")
    new = _git(origin, "rev-parse", "HEAD")

    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout),
                        taosmd_restart_cmd=str(restart), handler=_health_handler(new))
    found = memory_update.Found(folder=checkout, python=None, restart_argv=[str(restart)])
    monkeypatch.setattr(memory_update, "_announce_restart", AsyncMock(return_value=False))
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    monkeypatch.setattr(memory_health, "_VERIFY_TIMEOUT", 1)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert report.get("updated") is True
    assert report.get("announced") is False


@pytest.mark.asyncio
async def test_freeze_failure_prevents_false_restored_claim(tmp_path, monkeypatch):
    """If pre-install freeze fails, rollback must not claim restored."""
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")
    _git(origin, "rev-parse", "HEAD")

    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    py = _write_exe(bin_dir / "python3", f"""#!/bin/sh
echo "$@" >> {log}
case "$@" in
  *"pip freeze"*) exit 1;;
  *"pip install"*) exit 0;;
  *"pip check"*) exit 0;;
esac
exit 0
""")
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")
    # The new version never comes up, the old one does: only the packages are in doubt.
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout),
                        taosmd_restart_cmd=str(restart), handler=_health_handler(old))
    found = memory_update.Found(folder=checkout, python=str(py), restart_argv=[str(restart)])
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    monkeypatch.setattr(memory_health, "_VERIFY_TIMEOUT", 0.05)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert report.get("restored") is False
    assert report["error"].count("could not be recorded, so they could not be put back.") == 1
    assert ".." not in report["error"]


@pytest.mark.asyncio
async def test_restart_failure_during_rollback_not_reported_as_restored(tmp_path, monkeypatch):
    """Failed rollback restart must not report restored."""
    # Forward update gets past restart, then verification fails -> rollback restarts.
    origin = tmp_path / "origin"
    _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")
    _git(origin, "rev-parse", "HEAD")

    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    py = _write_exe(bin_dir / "python3", f"""#!/bin/sh
echo "$@" >> {log}
case "$@" in *install*) exit 0;; *freeze*) echo "pkg==1.0"; exit 0;; *check*) exit 0;; esac
exit 0
""")
    # restart succeeds on forward, fails on rollback
    restart = _write_exe(bin_dir / "restart.sh", f"""#!/bin/sh
echo restart >> {log}
if [ -e {bin_dir}/restarted_once ]; then exit 7; fi
touch {bin_dir}/restarted_once
exit 0
""")
    # health reports a commit that is neither old nor new, so forward verify fails and rollback must restart
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout),
                        taosmd_restart_cmd=str(restart), handler=_health_handler("b" * 40))
    found = memory_update.Found(folder=checkout, python=str(py), restart_argv=[str(restart)])
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    monkeypatch.setattr(memory_health, "_VERIFY_TIMEOUT", 0.05)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert report.get("restored") is False
    assert "restart failed" in report["error"] or "does not run again" in report["error"]


@pytest.mark.asyncio
async def test_rollback_restarts_when_service_already_runs_new_code(tmp_path, monkeypatch):
    """If new code is already running, rollback must restart to old and verify."""
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")
    new = _git(origin, "rev-parse", "HEAD")

    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    # pip check fails after install to force give_up path, but packages were "started"
    py = _write_exe(bin_dir / "python3", f"""#!/bin/sh
echo "$@" >> {log}
case "$@" in *install*) echo boom; exit 1;; *freeze*) echo "pkg==1.0"; exit 0;; *check*) exit 0;; esac
exit 0
""")
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")
    # health always reports NEW commit (simulating service auto-restarted on new files)
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout),
                        taosmd_restart_cmd=str(restart), handler=_health_handler(new))
    found = memory_update.Found(folder=checkout, python=str(py), restart_argv=[str(restart)])
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    monkeypatch.setattr(memory_health, "_VERIFY_TIMEOUT", 0.05)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    # Should NOT claim restored; it restarted but health still shows new commit
    assert report.get("restored") is False
    assert log.read_text().splitlines().count("restart") == 1  # at once, without waiting for the old version first
    assert _git(checkout, "rev-parse", "HEAD") == old


@pytest.mark.asyncio
async def test_rollback_restores_dependency_versions(tmp_path, monkeypatch):
    """Rollback must restore dependency versions captured before install."""
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")
    _git(origin, "rev-parse", "HEAD")

    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")
    # The check after the install fails once, so the update goes back.
    py2 = _write_exe(bin_dir / "python3b", f"""#!/bin/sh
echo "$@" >> {log}
case "$@" in
  *freeze*)
    if [ -e {bin_dir}/installed ]; then echo "dep==2.0"; else echo "dep==1.0"; fi
    exit 0;;
  *install*)
    if echo "$@" | grep -q "dep==1.0"; then rm -f {bin_dir}/installed; echo "$@" >> {log}; exit 0; fi
    touch {bin_dir}/installed; echo "$@" >> {log}; exit 0;;
  *check*)
    if [ -e {bin_dir}/installed ] && [ ! -e {bin_dir}/checked ]; then touch {bin_dir}/checked; echo "dep 2.0 needs old"; exit 1; fi
    exit 0;;
esac
exit 0
""")
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout),
                        taosmd_restart_cmd=str(restart), handler=_health_handler(old))
    found = memory_update.Found(folder=checkout, python=str(py2), restart_argv=[str(restart)])
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    monkeypatch.setattr(memory_health, "_VERIFY_TIMEOUT", 0.1)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        await memory_update.update_local_taosmd(req)
    calls = log.read_text()
    assert "dep==1.0" in calls
    # dep was restored (marker removed) => rollback reinstalled pinned dep
    assert not (bin_dir / "installed").exists()


@pytest.mark.asyncio
async def test_cancelled_pip_install_stops_process_group(tmp_path):
    """Cancelled package install must stop the pip process group before rollback."""
    from tinyagentos.run_command import run_capture

    child_pid = tmp_path / "child.pid"
    script = _write_exe(tmp_path / "long.sh", "#!/bin/sh\nsleep 30 &\necho $! > " + str(child_pid) + "\nwait\n")
    task = asyncio.create_task(run_capture([str(script)], helpers_too=True, timeout=60.0))
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.sleep(0.2)
    pid = int(child_pid.read_text().strip())
    alive = True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        alive = False
    assert not alive, "child process was left running after cancellation"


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


@pytest.mark.asyncio
@pytest.mark.parametrize("silence, then, works", [
    (30, "right", True),    # one missed question in a long first read
    (0, "right", False),    # silent for too long
    (30, "other", False),   # another version answers: over at once
])
async def test_a_missed_question_does_not_undo_a_good_update(monkeypatch, silence, then, works):
    monkeypatch.setattr(memory_health, "_VERIFY_DELAY", 0)
    monkeypatch.setattr(memory_health, "_VERIFY_TIMEOUT", 0)   # the first period is over at once
    monkeypatch.setattr(memory_health, "_SILENCE", silence)
    asked = []

    def handler(url):
        if "/a2a/messages" in url:
            return httpx.Response(503 if len(asked) < 4 else 200, json={})
        asked.append(url)
        if len(asked) == 3:
            raise httpx.ReadTimeout("busy")
        return _health_handler("b" * 40 if then == "other" and len(asked) > 3 else "a" * 40)(url)

    req = _make_request(memory_url="http://127.0.0.1:7900", handler=handler)
    assert (await memory_health._verify_running(req, "a" * 40) is None) is works
