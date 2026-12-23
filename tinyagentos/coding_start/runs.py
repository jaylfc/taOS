"""The sessions that run at a place: finding them, looking at them, ending them.

A note names a process by its number and when it began, and the cgroup it has to
itself. Nothing is ended that is not known to be this very process or cgroup.

Only the standard library: this runs on the machine where the session starts.
"""
from __future__ import annotations

import errno
import os
import re
import signal
import time
from collections.abc import Callable
from pathlib import Path

from tinyagentos.coding_start.catalogue import mode_of
from tinyagentos.coding_start.launch import BOOT, started_at

_SCOPE = re.compile(r"taos-session-([0-9a-f]{32})\.scope")
_MAX_PID = 2**22
_CGROUPS = Path("/sys/fs/cgroup")


def is_run(run: dict, run_id: str) -> bool:
    return (run.get("id") == run_id and all(type(run.get(k)) is int and run[k] > 0 for k in ("pid", "start", "at"))
            and 1 < run["pid"] <= _MAX_PID and run["pid"] != os.getpid()
            and all(isinstance(run.get(k), str) for k in ("boot", "scope", "tool", "mode", "device")))


def is_ours(run: dict) -> bool:
    """A note can name any process. Only one of this person is a session."""
    try:
        return os.stat(f"/proc/{run['pid']}").st_uid == os.getuid()
    except OSError:
        return True  # it is gone, so nothing will be ended


def unchecked(run: dict) -> bool:
    mode = mode_of(run["tool"], run["mode"])
    return mode is None or mode.needs_pin


def run_alive(run: dict) -> bool:
    if run["boot"] != BOOT:
        return False
    try:
        with open(f"/proc/{run['pid']}/stat", "rb") as f:
            state = f.read().rsplit(b")", 1)[1].split()[0]
        return state != b"Z" and started_at(run["pid"]) == run["start"]
    except (OSError, IndexError, ValueError):
        return False


def _scope(run: dict) -> Path | None:
    """The cgroup of this session, if it has one of its own and it still exists."""
    path = run.get("scope") or ""
    if not path.endswith(f"/taos-session-{run['id']}.scope") or ".." in path.split("/"):
        return None
    folder = _CGROUPS / path.lstrip("/")
    if run["boot"] != BOOT:
        return None
    try:
        folder.stat()
    except ValueError:
        return None
    except OSError as exc:
        return None if _is_gone(exc) else folder
    return folder


def _is_gone(exc: OSError) -> bool:
    """A cgroup goes with its last program. A session may also close its own to us,
    and then it still runs. One with too long a name was never there."""
    return exc.errno in (errno.ENOENT, errno.ENODEV, errno.ENAMETOOLONG)


def _populated(folder: Path) -> bool:
    try:
        return "populated 1" in (folder / "cgroup.events").read_text()
    except OSError as exc:
        return not _is_gone(exc)


def _open(scope: Path) -> None:
    """The session may have closed its cgroup, or the slices around it."""
    for path, mode in ((scope.parent.parent, 0o755), (scope.parent, 0o755), (scope, 0o755),
                       (scope / "cgroup.events", 0o444), (scope / "cgroup.kill", 0o200)):
        try:
            path.chmod(mode)
        except OSError:
            pass  # not the person's, or gone


def _kill(scope: Path) -> None:
    _open(scope)
    try:
        (scope / "cgroup.kill").write_text("1")
    except OSError:
        pass


def left_over(run: dict) -> bool:
    """Something of this session still runs in its cgroup."""
    scope = _scope(run)
    return scope is not None and _populated(scope)


def person_scopes() -> tuple[dict[str, str], bool]:
    """The cgroups of sessions in which something runs, by the id of the session.
    No session can take its own away, whatever it does to the notes. And whether we
    could look everywhere: a slice that cannot be read hides none of the others."""
    top = _CGROUPS / f"user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service"
    if not top.is_dir():
        return {}, True
    found, sure, folders = {}, True, [top]
    for folder in folders:
        try:
            inside = list(folder.iterdir())
        except OSError:
            sure = False
            continue
        if folder is top:
            folders += [f for f in inside if f.name.endswith(".slice")]
        for scope in inside:
            name = _SCOPE.fullmatch(scope.name)
            if name and _populated(scope):
                found[name[1]] = f"/{scope.relative_to(_CGROUPS)}"
    return found, sure


def person_services() -> int:
    """Which start of the person's own systemd this is; 0 while there is none. The
    cgroups of the sessions lie below it and end with it."""
    try:
        return os.stat(_CGROUPS / f"user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service").st_ino
    except OSError:
        return 0


def terminal_times(run: dict) -> tuple[float, float] | None:
    """(last input, last output) at the program's terminal, in steps of 8 s."""
    try:
        info = os.stat(f"/proc/{run['pid']}/fd/0")
    except OSError:
        return None
    return (info.st_atime, info.st_mtime) if run_alive(run) else None


def became(run: dict) -> bool:
    """The start program, which has the order's id as an argument, is gone from
    this process. The tool may go on as any program it likes."""
    try:
        with open(f"/proc/{run['pid']}/cmdline", "rb") as f:
            words = f.read().split(b"\0")
            return words != [b""] and run["id"].encode() not in words
    except OSError:
        return False


def wait_for(seconds: float, done: Callable[[], bool]) -> bool:
    until = time.monotonic() + seconds
    while not done():
        if time.monotonic() >= until:
            return False
        time.sleep(0.05)
    return True


def end_runs(runs: list[dict], *, grace_s: float = 5.0) -> list[bool]:
    """End these sessions and everything in their cgroups. For each: is it gone?
    All get the signal before the first wait, and trouble with one holds up no other."""
    handles = {}
    for run in runs:
        if (scope := _scope(run)) is not None:
            _open(scope)  # before the first signal: the person's systemd has to see too that it got empty
    for n, run in enumerate(runs):
        try:
            handles[n] = os.pidfd_open(run["pid"])
        except (OSError, OverflowError, ValueError):
            pass

    def send(sig: int) -> None:
        for n, fd in handles.items():
            try:
                # Checked after opening: the handle stays with the process that was checked.
                if run_alive(runs[n]):
                    signal.pidfd_send_signal(fd, sig)
            except OSError:
                pass

    def gone() -> bool:
        return not any(run_alive(run) for run in runs)

    try:
        send(signal.SIGHUP)
        send(signal.SIGTERM)
        if not wait_for(grace_s, gone):
            send(signal.SIGKILL)
            wait_for(grace_s, gone)
    finally:
        for fd in handles.values():
            os.close(fd)
    for run in runs:
        scope = _scope(run)
        if scope is not None and _populated(scope):
            _kill(scope)
    wait_for(grace_s, lambda: gone() and not any(left_over(run) for run in runs))
    return [not run_alive(run) and not left_over(run) for run in runs]
