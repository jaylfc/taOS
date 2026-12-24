# SPDX-License-Identifier: AGPL-3.0-or-later
"""Restart only the shell pieces, and see that they stay up.

Works from anywhere (pkexec, ssh as root): the pieces belong to whoever's supervisors run them, found by the pid
files taos-shell-session writes in /run/user/<uid>/taos-shell, whatever logind session they are in. Each piece is
sent SIGTERM and its own supervisor starts the new binary with its own environment. No app window is touched."""
import os
import signal
import time
from pathlib import Path

from .config import VERSIONED, Config
from .session import AUTOMATIC as ONESHOT   # a clean exit is final for these, so none of them is restarted here

SETTLE, STAY, STEP = 45, 15, 0.5


def _state(cfg: Config, uid: int) -> Path:
    return cfg.root / f"run/user/{uid}/taos-shell"


def _read_pid(path: Path) -> int | None:
    try:   # the folder is the person's: never follow a link, never read much
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as fh:
            return int(fh.read(32).split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _ours(cfg: Config, pid: int, uid: int) -> bool:
    """A live process of that user that runs a program from /opt/taos."""
    proc = cfg.proc_dir / str(pid)
    try:
        status = (proc / "status").read_text()
        owner = next(line.split()[1] for line in status.splitlines() if line.startswith("Uid:"))
        exe = os.readlink(proc / "exe").removesuffix(" (deleted)")
    except (OSError, StopIteration):
        return False
    return int(owner) == uid and exe.startswith(f"{cfg.opt}/")


def running(cfg: Config, uid: int) -> dict:
    out = {}
    for path in _state(cfg, uid).glob("*.pid"):
        if path.name.startswith("supervisor-"):
            continue
        pid = _read_pid(path)
        if pid and _ours(cfg, pid, uid):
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
        try:
            exe = os.readlink(cfg.proc_dir / str(pid) / "exe").removesuffix(" (deleted)")
        except OSError:
            continue
        parts = Path(exe).relative_to(cfg.opt).parts      # running() took only programs under /opt/taos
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
