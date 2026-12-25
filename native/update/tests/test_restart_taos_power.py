"""taos-power is system Python plus a script. An update restarts that piece and no other Python program.

The fake /proc and the fake root are the ones the other restart tests use (the cfg fixture). Nothing is signalled
for real: _term is either replaced, or pidfd_send_signal is, and the pidfd test borrows this process only as a
pid the kernel will open.
"""
import os
import signal
from pathlib import Path

from taos_update import restart


def piece(cfg, uid, name, pid, script, *, invoke=None, exe="/usr/bin/python3", mode=0o755,
          status_uid=None, cmdline=True):
    """A supervised Python piece: its pid file, a fake /proc entry, and the script the command line names."""
    script = Path(script)
    script.parent.mkdir(parents=True, exist_ok=True)
    if not script.is_symlink():
        script.write_text("#!/usr/bin/python3 -I\n")
        os.chmod(script, mode)
    shown = Path(invoke) if invoke is not None else script
    state = cfg.root / f"run/user/{uid}/taos-shell"
    state.mkdir(parents=True, exist_ok=True)
    (state / f"{name}.pid").write_text(f"{pid}\n")
    proc = cfg.proc_dir / str(pid)
    proc.mkdir(parents=True, exist_ok=True)
    owner = uid if status_uid is None else status_uid
    (proc / "status").write_text(f"Uid:\t{owner}\t{owner}\n")
    exe_link = proc / "exe"
    exe_link.unlink(missing_ok=True)
    os.symlink(exe, exe_link)
    cmd = proc / "cmdline"
    if cmd.is_dir():
        cmd.rmdir()
    if cmdline is True:
        raw = b"\0".join([os.fsencode(exe), b"-I", os.fsencode(shown), b"daemon"]) + b"\0"
        cmd.write_bytes(raw)
    elif isinstance(cmdline, bytes):
        cmd.write_bytes(cmdline)
    else:
        cmd.unlink(missing_ok=True)
    return shown


def test_taos_power_as_python_with_the_script_under_opt_is_restarted(cfg, monkeypatch, python="/usr/bin/python3"):
    """The real command line: python -I, the session-bin symlink, then `daemon`. Its supervisor starts a new pid."""
    target = cfg.opt / "kwin/bin/taos-power"
    link = cfg.opt / "kwin/session-bin/taos-power"
    piece(cfg, 1000, "taos-power", 11, target, exe=python)
    link.parent.mkdir(parents=True, exist_ok=True)
    link.unlink(missing_ok=True)
    os.symlink("../bin/taos-power", link)
    piece(cfg, 1000, "taos-power", 11, target, invoke=link, exe=python)
    assert restart.running(cfg, 1000) == {"taos-power": 11}
    assert restart.checkable(cfg, 1000) == {"taos-power": 11}
    signalled = []

    def term(c, pid, uid):
        signalled.append(pid)
        piece(c, uid, "taos-power", 111, target, invoke=link, exe=python)

    monkeypatch.setattr(restart, "_term", term)
    monkeypatch.setattr(restart, "STEP", 0.01)
    assert restart.restart(cfg, 1000, settle=1, stay=0.05) == (True, "")
    assert signalled == [11]


def test_python3_minor_is_the_system_python_too(cfg):
    target = cfg.opt / "kwin/bin/taos-power"
    piece(cfg, 1000, "taos-power", 11, target, exe="/usr/bin/python3.12")
    assert restart.running(cfg, 1000) == {"taos-power": 11}
    assert restart.checkable(cfg, 1000) == {"taos-power": 11}


def test_a_home_script_that_calls_itself_taos_power_is_not_restarted(cfg):
    home = cfg.root / "home/person/taos-power"
    piece(cfg, 1000, "taos-power", 11, home)
    assert restart.running(cfg, 1000) == {}
    # The path on the command line is under /opt, but it is a link to that home file.
    link = cfg.opt / "kwin/session-bin/taos-power"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.unlink(missing_ok=True)
    os.symlink(home, link)
    piece(cfg, 1000, "taos-power", 12, home, invoke=link)
    assert restart.running(cfg, 1000) == {}


def test_a_script_not_owned_by_root_or_others_can_write_is_not_restarted(cfg):
    script = cfg.opt / "kwin/bin/taos-power"
    piece(cfg, 1000, "taos-power", 11, script, mode=0o707)
    assert restart.running(cfg, 1000) == {}, "others can write the script"
    piece(cfg, 1000, "taos-power", 11, script, mode=0o755)
    if os.geteuid() == 0:
        os.chown(script, 65534, 65534)
    else:
        cfg.owner = 0   # the file belongs to the user running the test, not to root
    assert restart.running(cfg, 1000) == {}, "the script is not root's"


def test_another_uid_is_not_restarted(cfg):
    script = cfg.opt / "kwin/bin/taos-power"
    piece(cfg, 1000, "taos-power", 11, script, status_uid=1001)
    assert restart.running(cfg, 1000) == {}


def test_another_python_piece_taos_kwin_bridge_is_not_restarted(cfg):
    script = cfg.opt / "kwin/bin/taos-kwin-bridge"
    piece(cfg, 1000, "taos-kwin-bridge", 11, script)
    assert restart.running(cfg, 1000) == {}
    for exe in ("/usr/local/bin/python3", "/usr/bin/python", "/usr/bin/python3.12.1"):
        piece(cfg, 1000, "taos-power", 12, cfg.opt / "kwin/bin/taos-power", exe=exe)
        assert restart.running(cfg, 1000) == {}


def test_empty_or_unreadable_cmdline_is_not_and_does_not_raise(cfg):
    script = cfg.opt / "kwin/bin/taos-power"
    piece(cfg, 1000, "taos-power", 11, script, cmdline=b"")
    assert restart.running(cfg, 1000) == {}
    assert restart.checkable(cfg, 1000) == {}
    piece(cfg, 1000, "taos-power", 11, script, cmdline=None)
    assert restart.running(cfg, 1000) == {}
    proc = cfg.proc_dir / "11"
    (proc / "cmdline").mkdir()
    assert restart.running(cfg, 1000) == {}
    assert restart.checkable(cfg, 1000) == {}


def test_checkable_uses_the_script_with_the_version_rules(cfg):
    """VERSIONED parts, then os.X_OK, on the script. The Python binary being executable is not enough."""
    script = cfg.opt / "versions/one/shell/bin/taos-power"
    piece(cfg, 1000, "taos-power", 11, script)
    assert restart.running(cfg, 1000) == {"taos-power": 11}
    assert restart.checkable(cfg, 1000) == {}
    live = cfg.opt / "shell/bin/taos-power"
    live.parent.mkdir(parents=True, exist_ok=True)
    live.write_text("#!/usr/bin/python3 -I\n")
    live.chmod(0o755)
    assert restart.checkable(cfg, 1000) == {"taos-power": 11}
    two = cfg.opt / "versions/two"
    assert restart.checkable(cfg, 1000, two) == {}
    newer = two / "shell/bin/taos-power"
    newer.parent.mkdir(parents=True, exist_ok=True)
    newer.write_text("#!/usr/bin/python3 -I\n")
    newer.chmod(0o755)
    assert restart.checkable(cfg, 1000, two) == {"taos-power": 11}
    newer.chmod(0o644)
    assert restart.checkable(cfg, 1000, two) == {}


def test_term_checks_the_script_again_with_the_pidfd_held(cfg, monkeypatch):
    uid, pid = os.getuid(), os.getpid()
    script = cfg.opt / "kwin/bin/taos-power"
    piece(cfg, uid, "taos-power", pid, script)
    assert restart.running(cfg, uid) == {"taos-power": pid}
    sent = []
    monkeypatch.setattr(signal, "pidfd_send_signal", lambda *args, **kwargs: sent.append(args[1]))
    restart._term(cfg, pid, uid)
    assert sent == [signal.SIGTERM]
    sent.clear()
    real_open = os.pidfd_open

    def open_then_clear(target, flags=0):
        handle = real_open(target, flags)
        (cfg.proc_dir / str(target) / "cmdline").write_bytes(b"")
        return handle

    monkeypatch.setattr(os, "pidfd_open", open_then_clear)
    restart._term(cfg, pid, uid)
    assert sent == []
