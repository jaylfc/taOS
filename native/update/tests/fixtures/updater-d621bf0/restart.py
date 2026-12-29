# SPDX-License-Identifier: AGPL-3.0-or-later
"""Restart only the shell pieces, and see that they stay up.

Works from anywhere (pkexec, ssh as root): the pieces belong to whoever's supervisors run them, found by the pid
files taos-shell-session writes in /run/user/<uid>/taos-shell, whatever logind session they are in. Each piece is
sent SIGTERM and its own supervisor starts the new binary with its own environment. No app window is touched."""
import os
import re
import signal
import stat
import time
from pathlib import Path

from .config import VERSIONED, Config
from .session import AUTOMATIC as ONESHOT   # a clean exit is final for these, so none of them is restarted here

SETTLE, STAY, STEP = 45, 15, 0.5
# Pieces whose program is a script the system Python runs, not an executable image under /opt/taos.
# taos-power is `/usr/bin/python3 -I /opt/taos/kwin/session-bin/taos-power daemon`. No other piece is taken this way.
_PYTHON = ("taos-power",)
_SYSTEM_PYTHON = re.compile(r"/usr/bin/python3(?:\.\d+)?\Z")


def _state(cfg: Config, uid: int) -> Path:
    return cfg.root / f"run/user/{uid}/taos-shell"


def _read_pid(path: Path) -> int | None:
    try:   # the folder is the person's: never follow a link, never read much
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as fh:
            return int(fh.read(32).split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _python_piece(cfg: Config, pid: int, uid: int) -> str | None:
    """An allowlisted piece whose pid file still holds `pid`."""
    state = _state(cfg, uid)
    for name in _PYTHON:
        if _read_pid(state / f"{name}.pid") == pid:
            return name
    return None


def _cmdline_script(proc: Path) -> str | None:
    """The first command-line argument after the program that is not an option, when that argument is absolute.

    argv[0] is the interpreter (`/usr/bin/python3`), and `-I` is an option, so the script is the next one.
    An empty or unreadable command line is not a script. It is not an error."""
    try:
        raw = (proc / "cmdline").read_bytes()
    except OSError:
        return None
    args = [os.fsdecode(part) for part in raw.split(b"\0") if part]
    for arg in args[1:]:
        if not arg.startswith("-"):
            return arg if arg.startswith("/") else None
    return None


def _trusted_script(cfg: Config, proc: Path, exe: str) -> str | None:
    """The script behind a system Python, as a path under cfg.opt, when it is safe to treat as ours.

    Links are resolved first. The file must be a regular file under cfg.opt, owned by root (cfg.owner, which is
    the user the tests stand in as), and not writable by others. Anything else is refused."""
    if _SYSTEM_PYTHON.fullmatch(exe) is None:
        return None
    script = _cmdline_script(proc)
    if script is None:
        return None
    try:
        resolved = os.path.realpath(script)
        rel = Path(resolved).relative_to(os.path.realpath(cfg.opt))
        found = os.stat(resolved)
    except (OSError, ValueError):
        return None
    if not rel.parts or not stat.S_ISREG(found.st_mode):
        return None
    if found.st_uid != cfg.owner or found.st_mode & stat.S_IWOTH:
        return None
    return str(cfg.opt.joinpath(rel))


def _ours(cfg: Config, pid: int, uid: int, name: str | None = None) -> bool:
    """A live process of that user that runs a program from /opt/taos, or taos-power's trusted script."""
    proc = cfg.proc_dir / str(pid)
    try:
        status = (proc / "status").read_text()
        owner = next(line.split()[1] for line in status.splitlines() if line.startswith("Uid:"))
        exe = os.readlink(proc / "exe").removesuffix(" (deleted)")
    except (OSError, StopIteration):
        return False
    if int(owner) != uid:
        return False
    if exe.startswith(f"{cfg.opt}/"):
        return True
    if name is None:
        name = _python_piece(cfg, pid, uid)
    return name in _PYTHON and _trusted_script(cfg, proc, exe) is not None


def _program(cfg: Config, pid: int) -> str | None:
    """What checkable looks up in the version being started: the executable, or taos-power's script."""
    proc = cfg.proc_dir / str(pid)
    try:
        exe = os.readlink(proc / "exe").removesuffix(" (deleted)")
    except OSError:
        return None
    if exe.startswith(f"{cfg.opt}/"):
        return exe
    return _trusted_script(cfg, proc, exe)


def running(cfg: Config, uid: int) -> dict:
    out = {}
    for path in _state(cfg, uid).glob("*.pid"):
        if path.name.startswith("supervisor-"):
            continue
        pid = _read_pid(path)
        if pid and _ours(cfg, pid, uid, path.stem):
            out[path.stem] = pid
    return out


def checkable(cfg: Config, uid: int, version: Path | None = None) -> dict:
    """The running pieces a restart can try: not one-shot, and with a program in the version being started (the one
    linked now, or the folder `version`). A piece only the other version has is left running: its supervisor keeps the
    path it started with, so ending it would only fail there again and again, and tell the person each time."""
    out = {}
    for name, pid in running(cfg, uid).items():
        if name in ONESHOT:
            continue
        program = _program(cfg, pid)
        if program is None:
            continue
        parts = Path(program).relative_to(cfg.opt).parts   # under /opt/taos: the binary, or taos-power's script
        if parts[0] == "versions":
            parts = parts[2:]
        base = version if version and parts[0] in VERSIONED else cfg.opt
        if os.access(base.joinpath(*parts), os.X_OK):
            out[name] = pid
    return out


def nobody(cfg: Config, version: Path) -> bool:
    """No desktop anywhere has a piece that going back to `version` could try."""
    return not any(checkable(cfg, int(p.name), version) for p in (cfg.root / "run/user").glob("[0-9]*"))


def desktop_user(cfg: Config, asked: int | None, seat_owner) -> int | None:
    """Whose desktop to restart: the caller's, else the only one running, else the one at the screen."""
    if asked is not None and running(cfg, asked):
        return asked
    users = [int(p.name) for p in (cfg.root / "run/user").glob("[0-9]*") if running(cfg, int(p.name))]
    if len(users) == 1:
        return users[0]
    owner = seat_owner()
    return owner if owner in users else None


def multiple_desktops(cfg: Config) -> bool:
    """More than one person is signed in with a running desktop (tsk-xnavhn point 8). A Go back over ssh as root
    cannot tell whose desktop to restart, so it switches and restarts nothing."""
    return len([int(p.name) for p in (cfg.root / "run/user").glob("[0-9]*") if running(cfg, int(p.name))]) > 1


def _term(cfg: Config, pid: int, uid: int) -> None:
    try:
        handle = os.pidfd_open(pid)
    except ProcessLookupError:
        return
    try:
        if _ours(cfg, pid, uid):   # checked again with the handle held: the pid cannot be recycled under us
            signal.pidfd_send_signal(handle, signal.SIGTERM)
    except ProcessLookupError:
        pass
    finally:
        os.close(handle)


def stranded(cfg: Config, uid: int | None, version: Path, listed) -> list:
    """Running pieces the version `version` has no program for, but whose component list `listed` still names.

    Such a piece would be left running on a version that cannot restart it (checkable() skips it), so an install
    must refuse rather than pass with a piece the person still expects to run (tsk-xnavhn point 7). A piece the new
    list no longer names is fine to leave: the version dropped it on purpose."""
    if uid is None:
        return []
    skipped = set(running(cfg, uid)) - set(checkable(cfg, uid, version))
    return sorted(skipped & set(listed))


def restart(cfg: Config, uid: int | None, settle=SETTLE, stay=STAY) -> tuple:
    """(True, "") when every piece that was running runs again and stays; else (False, why).

    One-shot pieces are left alone and not looked for: one that ends stays ended. So is a piece the version being
    started has no program for (see checkable). With nothing left to try, that is not a pass."""
    before = checkable(cfg, uid) if uid is not None else {}
    if not before:
        return False, "the desktop is not running, so the new version could not be tried"
    for pid in before.values():
        _term(cfg, pid, uid)
    deadline, since, seen = time.monotonic() + settle + stay, None, {}
    while time.monotonic() < deadline:
        time.sleep(STEP)
        now = running(cfg, uid)
        back = {n: p for n, p in now.items() if n in before and p != before[n]}
        if len(back) < len(before) or back != seen:
            since, seen = (time.monotonic() if len(back) == len(before) else None), back
        elif since and time.monotonic() - since >= stay:
            return True, ""
    missing = sorted(set(before) - set(seen)) or sorted(before)
    return False, f"{', '.join(missing)} did not start"
