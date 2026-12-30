import asyncio
import os
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from tinyagentos import memory_update
from tinyagentos.routes import settings as settings_mod


def _git(cwd: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=cwd, capture_output=True, text=True, check=True,
    )
    return r.stdout.strip()


def _init_repo(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "master")
    (path / "pyproject.toml").write_text('[project]\nname = "taosmd"\nversion = "0.0.1"\n')
    pkg = path / "src" / "taosmd"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("__version__='0.0.1'\n")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "init")
    return _git(path, "rev-parse", "HEAD")


def _clone(origin: Path, dest: Path) -> Path:
    subprocess.run(["git", "clone", "-q", str(origin), str(dest)], check=True, capture_output=True)
    return dest


def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(lambda req: handler(str(req.url))))


class _Notes:
    def __init__(self):
        self.items = []

    async def add(self, **kw):
        self.items.append(kw)

    async def archive_by_source_ref(self, source, ref):
        self.items = [i for i in self.items if not (i.get("source") == source and (i.get("data") or {}).get("request_id") == ref)]
        return 0


def _write_exe(path: Path, content: str) -> Path:
    path.write_text(content)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


@pytest.fixture(autouse=True)
def _no_real_bus(monkeypatch):
    monkeypatch.setattr(memory_update, "_announce_restart", AsyncMock(return_value=True))


def _make_request(*, memory_url, taosmd_dir="", taosmd_restart_cmd="", handler=None, notifications=None):
    config = SimpleNamespace(memory_url=memory_url, taosmd_dir=taosmd_dir, taosmd_restart_cmd=taosmd_restart_cmd)
    http_client = _client(handler) if handler else None
    state = SimpleNamespace(config=config, http_client=http_client, notifications=notifications or _Notes())
    return SimpleNamespace(app=SimpleNamespace(state=state))


@pytest.mark.asyncio
async def test_find_local_remote_url_skips():
    cfg = SimpleNamespace(memory_url="http://192.168.1.50:7900", taosmd_dir="", taosmd_restart_cmd="")
    res = await memory_update.find_local(cfg)
    assert isinstance(res, memory_update.Skip)
    assert "another machine" in res.reason
    assert res.notify is False


@pytest.mark.asyncio
async def test_find_local_no_systemctl_skips(tmp_path, monkeypatch):
    cfg = SimpleNamespace(memory_url="http://127.0.0.1:7900", taosmd_dir="", taosmd_restart_cmd="")
    monkeypatch.setenv("PATH", str(tmp_path))  # no systemctl
    res = await memory_update.find_local(cfg)
    assert isinstance(res, memory_update.Skip)
    assert res.notify is False


@pytest.mark.asyncio
async def test_find_local_no_such_service_skips(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_exe(bin_dir / "systemctl", "#!/bin/sh\nif [ \"$1\" = show ]; then echo 'LoadState=not-found'; echo 'ExecStart='; exit 0; fi\nexit 1\n")
    monkeypatch.setenv("PATH", str(bin_dir))
    cfg = SimpleNamespace(memory_url="http://localhost:7900", taosmd_dir="", taosmd_restart_cmd="")
    res = await memory_update.find_local(cfg)
    assert isinstance(res, memory_update.Skip)
    assert res.notify is False


@pytest.mark.asyncio
async def test_find_local_discovers_service(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    _init_repo(origin)
    checkout = tmp_path / "checkout"
    _clone(origin, checkout)
    py = tmp_path / "bin" / "python3"
    py.parent.mkdir()
    # fake python that resolves taosmd package location
    _write_exe(py, f"#!/bin/sh\nif [ \"$1\" = -I ]; then echo '{checkout}'; exit 0; fi\nexec {os.sys.executable} \"$@\"\n")
    bin_dir = tmp_path / "sbin"
    bin_dir.mkdir()
    _write_exe(bin_dir / "systemctl", f"#!/bin/sh\nif [ \"$1\" = show ]; then echo 'LoadState=loaded'; echo \"ExecStart={{ path={py} ; argv[]={py} -m taosmd ; }}\"; exit 0; fi\nexit 1\n")
    _write_exe(bin_dir / "sudo", "#!/bin/sh\nexit 0\n")
    monkeypatch.setenv("PATH", f"{bin_dir}:{py.parent}:" + os.environ.get("PATH", ""))
    cfg = SimpleNamespace(memory_url="http://127.0.0.1:7900", taosmd_dir="", taosmd_restart_cmd="")
    res = await memory_update.find_local(cfg)
    assert isinstance(res, memory_update.Found)
    assert res.folder == checkout
    assert res.python == str(py)
    assert res.restart_argv == ["sudo", "-n", "systemctl", "restart", "taosmd"]


@pytest.mark.asyncio
async def test_find_local_uses_configured_dir(tmp_path):
    origin = tmp_path / "origin"
    _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    cfg = SimpleNamespace(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd="echo restart")
    res = await memory_update.find_local(cfg)
    assert isinstance(res, memory_update.Found)
    assert res.folder == checkout
    assert res.python is None
    assert res.restart_argv == ["echo", "restart"]


@pytest.mark.asyncio
async def test_find_local_rejects_bad_auto_discovered_repo(tmp_path, monkeypatch):
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / ".git").mkdir()
    (bad / "pyproject.toml").write_text('[project]\nname = "other"\n')
    py = bad / "python3"
    _write_exe(py, "#!/bin/sh\nexit 0\n")
    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    _write_exe(bin_dir / "systemctl", f"""#!/bin/sh
if [ "$1" = show ]; then echo 'LoadState=loaded'; echo "ExecStart={{ path={py} ; argv[]={py} -m taosmd ; }}"; exit 0; fi
exit 1
""")
    _write_exe(bin_dir / "sudo", "#!/bin/sh\nexit 0\n")
    monkeypatch.setenv("PATH", str(bin_dir))
    # make python -I -c ... return bad dir
    real_py = _write_exe(tmp_path / "py2", f"#!/bin/sh\nif [ \"$1\" = -I ]; then echo '{bad}'; exit 0; fi\nexit 0\n")
    _write_exe(bin_dir / "systemctl", f"""#!/bin/sh
if [ "$1" = show ]; then echo 'LoadState=loaded'; echo "ExecStart={{ path={real_py} ; argv[]={real_py} -m taosmd ; }}"; exit 0; fi
exit 1
""")
    cfg = SimpleNamespace(memory_url="http://127.0.0.1:7900", taosmd_dir="", taosmd_restart_cmd="")
    res = await memory_update.find_local(cfg)
    assert isinstance(res, memory_update.Skip)
    assert "source folder" in res.reason


@pytest.mark.asyncio
async def test_find_local_honors_restart_cmd_without_sudo_permission(tmp_path, monkeypatch):
    """Configured restart command must be used and must not require sudo -n -l."""
    origin = tmp_path / "origin"
    _init_repo(origin)
    checkout = tmp_path / "checkout"
    _clone(origin, checkout)
    py = tmp_path / "bin" / "python3"
    py.parent.mkdir()
    _write_exe(py, f"#!/bin/sh\nif [ \"$1\" = -I ]; then echo '{checkout}'; exit 0; fi\nexec {os.sys.executable} \"$@\"\n")
    bin_dir = tmp_path / "sbin"
    bin_dir.mkdir()
    _write_exe(bin_dir / "systemctl", f"#!/bin/sh\nif [ \"$1\" = show ]; then echo 'LoadState=loaded'; echo \"ExecStart={{ path={py} ; argv[]={py} -m taosmd ; }}\"; exit 0; fi\nexit 1\n")
    # sudo would fail if asked
    _write_exe(bin_dir / "sudo", "#!/bin/sh\nexit 1\n")
    monkeypatch.setenv("PATH", f"{bin_dir}:{py.parent}:" + os.environ.get("PATH", ""))
    cfg = SimpleNamespace(memory_url="http://127.0.0.1:7900", taosmd_dir="", taosmd_restart_cmd="echo restart")
    res = await memory_update.find_local(cfg)
    assert isinstance(res, memory_update.Found)
    assert res.restart_argv == ["echo", "restart"]


@pytest.mark.asyncio
async def test_find_local_workdir_module_respects_python_I_and_P_flags(tmp_path, monkeypatch):
    """-I/-P (including combined) must not select WorkingDirectory; -E may."""
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".git").mkdir()
    (checkout / "pyproject.toml").write_text('[project]\nname = "taosmd"\n')
    (checkout / "taosmd").mkdir()
    (checkout / "taosmd" / "__init__.py").write_text("")
    svc = f"LoadState=loaded\nExecStart={{ argv[]=/usr/bin/python3 FLAGS -m taosmd ; }}\nWorkingDirectory={checkout}\n"
    # -I / -P / combined must reject
    for flags in ("-I", "-P", "-IP", "-PI", "-sI"):
        argv = ["/usr/bin/python3", flags, "-m", "taosmd"]
        assert memory_update._module_folder(argv, svc.replace("FLAGS", flags)) is None
    # -E keeps cwd on sys.path, so working folder is acceptable
    argv = ["/usr/bin/python3", "-E", "-m", "taosmd"]
    assert memory_update._module_folder(argv, svc.replace("FLAGS", "-E")) == checkout


@pytest.mark.asyncio
async def test_find_local_execstart_space_and_semicolon_no_shell(tmp_path, monkeypatch):
    # Craft ExecStart with space and semicolon; ensure we don't execute shell.
    # Use a python path that does not exist -> Skip, but must not create file.
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "pwned"
    bad_python = f"/tmp/notreal; touch {marker}; #"
    _write_exe(bin_dir / "systemctl", f"#!/bin/sh\nif [ \"$1\" = show ]; then echo 'LoadState=loaded'; echo \"ExecStart={{ path={bad_python} ; argv[]={bad_python} -m taosmd ; }}\"; exit 0; fi\nexit 1\n")
    monkeypatch.setenv("PATH", str(bin_dir))
    cfg = SimpleNamespace(memory_url="http://127.0.0.1:7900", taosmd_dir="", taosmd_restart_cmd="")
    res = await memory_update.find_local(cfg)
    assert isinstance(res, memory_update.Skip)
    assert not marker.exists()


def _health_handler(commit: str, *, fail_times: int = 0, a2a_fail: bool = False, commit_header: bool = True):
    state = {"health": 0}

    def handler(url: str):
        if url.endswith("/health"):
            state["health"] += 1
            if state["health"] <= fail_times:
                return httpx.Response(503, json={"status": "down"})
            body = {"status": "ok", "capabilities": sorted(settings_mod.REQUIRED_TAOSMD_CAPABILITIES)}
            if commit_header:
                body["commit"] = commit
            return httpx.Response(200, json=body)
        if "/a2a/messages" in url:
            if a2a_fail:
                return httpx.Response(500, json={"error": "x"})
            return httpx.Response(200, json={"messages": []})
        return httpx.Response(404, json={})

    return handler


@pytest.mark.asyncio
async def test_update_installs_restarts_and_verifies(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    # add new commit to origin
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")
    new = _git(origin, "rev-parse", "HEAD")

    # fake python/pip recorder
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    py = _write_exe(bin_dir / "python3", f"#!/bin/sh\necho \"PY={bin_dir / 'python3'};$@\" >> {log}\nexit 0\n")
    # restart command records
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")

    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd=str(restart),
                        handler=_health_handler(new))
    monkeypatch.setattr("tinyagentos.memory_health._VERIFY_DELAY", 0)
    monkeypatch.setattr("tinyagentos.memory_health._VERIFY_TIMEOUT", 5)

    # monkeypatch find_local to return our Found with python
    found = memory_update.Found(folder=checkout, python=str(py), restart_argv=[str(restart)])
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)

    assert report.get("updated") is True, report
    assert _git(checkout, "rev-parse", "HEAD") == new
    calls = log.read_text().splitlines()
    # pip install then pip check then restart
    pip_lines = [c for c in calls if " pip install " in f" {c} "]
    check_lines = [c for c in calls if " pip check" in f" {c} "]
    assert pip_lines and check_lines
    assert pip_lines[0].startswith(f"PY={py};")
    assert check_lines[0].startswith(f"PY={py};")
    pip_idx = next(i for i, c in enumerate(calls) if " pip install " in f" {c} ")
    # one check before the install (to compare with), one after it
    check_idx = max(i for i, c in enumerate(calls) if " pip check" in f" {c} ")
    restart_idx = next(i for i, c in enumerate(calls) if c.strip() == "restart")
    assert pip_idx < check_idx < restart_idx


@pytest.mark.asyncio
async def test_pip_failure_rolls_back_no_restart(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")
    _git(origin, "rev-parse", "HEAD")

    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    py = _write_exe(bin_dir / "python3", f"#!/bin/sh\necho \"$@\" >> {log}\nif echo \"$@\" | grep -q install && [ ! -e {bin_dir}/failed ]; then touch {bin_dir}/failed; exit 1; fi\nexit 0\n")
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd=str(restart),
                        handler=_health_handler(old))
    monkeypatch.setattr("tinyagentos.memory_health._VERIFY_DELAY", 0)
    found = memory_update.Found(folder=checkout, python=str(py), restart_argv=[str(restart)])
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)

    assert "error" in report
    assert report.get("restored") is True
    assert _git(checkout, "rev-parse", "HEAD") == old
    calls = log.read_text().splitlines() if log.exists() else []
    assert "restart" not in calls


@pytest.mark.asyncio
async def test_server_comes_back_old_commit_rolls_back_and_restarts_twice(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")
    _git(origin, "rev-parse", "HEAD")

    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    py = _write_exe(bin_dir / "python3", "#!/bin/sh\nexit 0\n")
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")
    # handler always reports old commit
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd=str(restart),
                        handler=_health_handler(old))
    monkeypatch.setattr("tinyagentos.memory_health._VERIFY_DELAY", 0)
    monkeypatch.setattr("tinyagentos.memory_health._VERIFY_TIMEOUT", 0.1)
    found = memory_update.Found(folder=checkout, python=str(py), restart_argv=[str(restart)])
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)

    assert "error" in report
    assert report.get("restored") is True
    assert _git(checkout, "rev-parse", "HEAD") == old
    calls = log.read_text().splitlines()
    assert calls.count("restart") == 2


@pytest.mark.asyncio
async def test_server_never_answers_rolls_back(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")

    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    py = _write_exe(bin_dir / "python3", "#!/bin/sh\nexit 0\n")
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")

    def handler(url):
        if url.endswith("/health"):
            raise httpx.ConnectError("nope")
        return httpx.Response(500)

    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd=str(restart), handler=handler)
    monkeypatch.setattr("tinyagentos.memory_health._VERIFY_DELAY", 0)
    monkeypatch.setattr("tinyagentos.memory_health._VERIFY_TIMEOUT", 0.2)
    found = memory_update.Found(folder=checkout, python=str(py), restart_argv=[str(restart)])
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert "error" in report
    assert _git(checkout, "rev-parse", "HEAD") == old
    assert report.get("restored") is False


@pytest.mark.asyncio
async def test_no_restart_right_notifies_and_changes_nothing(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    notes = _Notes()
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd="echo x",
                        handler=_health_handler(old), notifications=notes)
    # find_local returns skip with notify
    skip = memory_update.Skip("The memory service could not be restarted by taOS.", notify=True)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=skip)):
        report = await memory_update.update_local_taosmd(req)
    assert report["skipped"]
    assert _git(checkout, "rev-parse", "HEAD") == old
    assert len(notes.items) == 1
    assert notes.items[0]["source"] == "system.memory-update"


@pytest.mark.asyncio
async def test_bad_configured_restart_cmd_errors_notifies(tmp_path, monkeypatch):
    """Configured restart cmd parse error is reported and notified."""
    origin = tmp_path / "origin"
    _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout),
                        taosmd_restart_cmd="systemctl restart 'oops")
    report = await memory_update.update_local_taosmd(req)
    assert "error" in report
    assert "not parseable" in report["error"]
    assert req.app.state.notifications.items  # notified


@pytest.mark.asyncio
async def test_missing_dir_with_configured_cmd_errors_notifies(tmp_path):
    """Missing configured dir is an owner-action error and notified."""
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(tmp_path / "nope"),
                        taosmd_restart_cmd="echo restart")
    report = await memory_update.update_local_taosmd(req)
    assert "error" in report
    assert "not a git checkout" in report["error"]
    assert req.app.state.notifications.items


@pytest.mark.asyncio
async def test_run_capture_default_timeout_is_600():
    """Default timeout preserved at 600s."""
    import inspect
    from tinyagentos.run_command import run_capture
    sig = inspect.signature(run_capture)
    assert sig.parameters["timeout"].default == 600.0


@pytest.mark.asyncio
async def test_already_newest_no_restart(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd=str(restart),
                        handler=_health_handler(old))
    found = memory_update.Found(folder=checkout, python=None, restart_argv=[str(restart)])
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert report.get("updated") is False
    assert report.get("current") is True
    assert not log.exists()


@pytest.mark.asyncio
async def test_cancelled_during_wait_rolls_back_then_raises(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    old = _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (origin / "x.txt").write_text("new\n")
    _git(origin, "add", "x.txt")
    _git(origin, "commit", "-q", "-m", "new")

    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    log = tmp_path / "calls.log"
    py = _write_exe(bin_dir / "python3", "#!/bin/sh\nexit 0\n")
    restart = _write_exe(bin_dir / "restart.sh", f"#!/bin/sh\necho restart >> {log}\nexit 0\n")

    async def slow_sleep(_):
        raise asyncio.CancelledError()

    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd=str(restart),
                        handler=_health_handler("never-seen"))
    monkeypatch.setattr("tinyagentos.memory_health._VERIFY_DELAY", 0.01)
    monkeypatch.setattr("tinyagentos.memory_health._VERIFY_TIMEOUT", 0.1)
    monkeypatch.setattr("tinyagentos.memory_health.asyncio.sleep", slow_sleep)
    found = memory_update.Found(folder=checkout, python=str(py), restart_argv=[str(restart)])
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        with pytest.raises(asyncio.CancelledError):
            await memory_update.update_local_taosmd(req)
    assert _git(checkout, "rev-parse", "HEAD") == old
    # restarted once for new, once for rollback
    calls = log.read_text().splitlines()
    assert calls.count("restart") >= 1


@pytest.mark.asyncio
async def test_skip_other_machine_no_notification(tmp_path):
    notes = _Notes()
    req = _make_request(memory_url="http://10.0.0.5:7900", notifications=notes)
    with patch.object(memory_update, "find_local", AsyncMock(return_value=memory_update.Skip("The memory service runs on another machine and is updated there.", notify=False))):
        report = await memory_update.update_local_taosmd(req)
    assert "skipped" in report
    assert notes.items == []


@pytest.mark.asyncio
async def test_dirty_worktree_errors_without_changes(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    # make dirty
    (checkout / "dirty.txt").write_text("x")
    _git(checkout, "add", "dirty.txt")
    (checkout / "dirty.txt").write_text("changed")
    # tracked dirty state
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir=str(checkout), taosmd_restart_cmd="echo x",
                        handler=_health_handler("x"))
    found = memory_update.Found(folder=checkout, python=None, restart_argv=["echo", "x"])
    with patch.object(memory_update, "find_local", AsyncMock(return_value=found)):
        report = await memory_update.update_local_taosmd(req)
    assert "error" in report
    assert "changed" in report["error"].lower() or "local" in report["error"].lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("why", ["no folder", "no right to restart"])
async def test_a_plan_goes_on_without_the_memory_service_but_never_calls_it_current(tmp_path, monkeypatch, why):
    from tinyagentos.cluster_update import apply
    cfg = SimpleNamespace(memory_url="http://127.0.0.1:7900", taosmd_dir=str(tmp_path / "nope"), taosmd_restart_cmd="echo x")
    if why == "no right to restart":
        found = memory_update.Skip("The memory service could not be restarted by taOS.", notify=True)
        monkeypatch.setattr(memory_update, "find_local", AsyncMock(return_value=found))
    assert await apply.memory_target(cfg) is None
    assert await apply.memory_is_behind(cfg, None) is False
    with pytest.raises(memory_update.DiscoveryError):   # a version was planned for it
        await apply.memory_is_behind(cfg, "a" * 40)


@pytest.mark.asyncio
async def test_no_right_to_restart_is_told_and_does_not_fail_the_update(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    _init_repo(origin)
    checkout = _clone(origin, tmp_path / "checkout")
    (checkout / "taosmd").mkdir(exist_ok=True)
    (checkout / "taosmd" / "__init__.py").write_text("")
    said = f"LoadState=loaded\nExecStart={{ path={os.sys.executable} ; argv[]={os.sys.executable} -m taosmd ; }}\nWorkingDirectory={checkout}\n"
    monkeypatch.setattr(memory_update, "_service", AsyncMock(return_value=(False, said)))
    monkeypatch.setattr(memory_update, "_sudo_restart_allowed", AsyncMock(return_value=False))
    req = _make_request(memory_url="http://127.0.0.1:7900", taosmd_dir="", taosmd_restart_cmd="")
    report = await memory_update.update_local_taosmd(req)
    assert report == {"skipped": "The memory service could not be restarted by taOS."}
    assert req.app.state.notifications.items


@pytest.mark.parametrize("argv,uses_folder", [
    (["py", "-m", "taosmd", "serve", "-P", "7900"], True),      # the service's own option
    (["py", "-Wignore::ImportWarning", "-m", "taosmd"], True),
    (["py", "-sP", "-m", "taosmd"], False),
])
def test_only_pythons_own_flags_count(tmp_path, argv, uses_folder):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "taosmd"\n')
    (tmp_path / "taosmd").mkdir()
    (tmp_path / "taosmd" / "__init__.py").write_text("")
    folder = memory_update._module_folder(argv, f"WorkingDirectory={tmp_path}\n")
    assert folder == (tmp_path if uses_folder else None)
