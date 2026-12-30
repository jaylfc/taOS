"""Where the memory service of this computer is found, and what happens when it is not."""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from test_memory_update import _clone, _init_repo, _make_request, _write_exe
from tinyagentos import memory_update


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


@pytest.mark.asyncio
@pytest.mark.parametrize("system,own,expected", [
    ("inactive", "active", True), ("active", "active", False), ("active", "inactive", False),
    ("inactive", "reloading", True), ("inactive", "failed", False)])
async def test_of_two_memory_services_the_running_one_is_meant(monkeypatch, system, own, expected):
    async def systemd(argv, **_kw):
        return 0, f"LoadState=loaded\nActiveState={own if '--user' in argv else system}\nExecStart=\n"

    monkeypatch.setattr(memory_update, "_run_capture", systemd)
    user, _out = await memory_update._service()
    assert user is expected
