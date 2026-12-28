"""Puts the limits status line into the settings of the tools, and takes it out.

One key of the person's own settings file is changed, nothing else. What was
there is saved whole and run by our line. A file that cannot be understood, a
link, another user's file or a tool that is not installed is left as it is.
Neither call raises: the collector's session list does not depend on them.
"""
from __future__ import annotations

import contextlib
import ctypes
import errno
import json
import logging
import os
import shlex
import stat
import tempfile
import time
from pathlib import Path

from tinyagentos.atomic_io import _fsync_dir, atomic_write_bytes, durable_replace
from tinyagentos.session_collector import limits_line

logger = logging.getLogger(__name__)

SCRIPT = Path(limits_line.__file__)
#: tool -> its folder, which shows that it is installed
TOOLS = {"claude": ".claude", "antigravity": ".gemini/antigravity-cli"}
_MOST = 1024 * 1024
_STALE_S = 60  # a lock this old was left behind
_said: set[tuple[str, str]] = set()  # one log line for each cause, not one a round


class _Leave(Exception):
    pass


def share_folder(home: Path) -> Path:
    return home / ".local/share/taos/ai-limits"


def state_folder(home: Path) -> Path:
    return home / ".local/state/taos/ai-limits"


def _command(home: Path, tool: str) -> str:
    return f"python3 {shlex.quote(str(share_folder(home) / SCRIPT.name))} {tool}"


def _calls_ours(command: str, script: str) -> bool:
    """Whether *command* names our script, plain or quoted for a shell."""
    if script in command or shlex.quote(script) in command:
        return True
    try:
        return script in shlex.split(command)
    except ValueError:
        return False


def _ours(tool: str, line: dict, command: str) -> dict:
    """The fields set up writes into a status line that was *line*."""
    theirs = line.get("command")
    fields = {"type": "command", "command": command}
    shown = isinstance(theirs, str) and theirs.strip() and line.get("enabled") is not False
    if tool == "antigravity" and not shown:
        fields["stack_with_default"] = True
        if "enabled" in line:
            fields["enabled"] = True
    return fields


def _say(tool: str, why: str) -> None:
    if (tool, why) not in _said:
        _said.add((tool, why))
        logger.warning("the %s status line was left as it is: %s", tool, why)


def _stamp(path: Path) -> tuple[int, int, int] | None:
    try:
        found = os.lstat(path)
    except FileNotFoundError:
        return None
    # the size too: two writes within one tick of the clock share a time
    return found.st_ino, found.st_mtime_ns, found.st_size


def _unchanged(path: Path, stamp: tuple[int, int, int] | None) -> bool:
    return _stamp(path) == stamp


def _no_constant(name: str):
    raise ValueError(name)  # NaN and the like: the tool would not read it back


def _read(path: Path) -> tuple[dict, tuple[int, int, int] | None, int]:
    """(settings, what it was when read, mode). No file: empty."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {}, None, 0o600
    except OSError as exc:
        raise _Leave(f"it cannot be opened, or is a link ({exc.strerror})") from None
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise _Leave("it is not a file of this user")
        raw = handle.read(_MOST + 1)
    if len(raw) > _MOST:
        raise _Leave("it is too large")
    try:
        data = json.loads(raw, parse_constant=_no_constant)
    except (ValueError, RecursionError):
        raise _Leave("it is not valid JSON") from None
    if not isinstance(data, dict):
        raise _Leave("it is not a settings object")
    return data, (info.st_ino, info.st_mtime_ns, info.st_size), stat.S_IMODE(info.st_mode)


@contextlib.contextmanager
def _locked(path: Path):
    """The lock Claude Code takes to write this file: a folder beside it."""
    lock = path.with_name(path.name + ".lock")
    try:
        os.mkdir(lock)
    except FileExistsError:
        if time.time() - os.lstat(lock).st_mtime < _STALE_S:
            raise _Leave("the tool is writing it; tried again later") from None
        os.rmdir(lock)
        os.mkdir(lock)
    try:
        yield
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.rmdir(lock)


def _exchange(one: Path, other: Path) -> bool:
    """Swap two files in one step (Linux). False: this system cannot."""
    swap = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if swap is None:
        return False
    at_cwd, exchange = -100, 2
    if swap(at_cwd, os.fsencode(one), at_cwd, os.fsencode(other), exchange) == 0:
        return True
    error = ctypes.get_errno()
    if error in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
        return False
    raise OSError(error, os.strerror(error))


def _write_unless_changed(path: Path, data: bytes, mode: int, stamp) -> bool:
    """Through a temporary file, and only when the file is still what it was
    when read. False: it was not."""
    fd, temporary = tempfile.mkstemp(prefix=".taos-limits-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), mode)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if not _unchanged(path, stamp):
            return False
        written = _stamp(Path(temporary))
        if stamp is None or not _exchange(Path(temporary), path):
            durable_replace(Path(temporary), path)
            return True
        # The swap kept what was there: was it still what we had read?
        if _stamp(Path(temporary)) != stamp:
            if _stamp(path) == written:
                _exchange(Path(temporary), path)  # no: theirs goes back
            return False
        _fsync_dir(path.parent)
        return True
    finally:
        Path(temporary).unlink(missing_ok=True)


def _json(data: dict) -> bytes:
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    try:
        return text.encode()
    except UnicodeEncodeError:  # half a character in a string: keep it escaped
        return (json.dumps(data, indent=2, allow_nan=False) + "\n").encode()


def _change(path: Path, change, lock: bool) -> None:
    """*change* turns the settings read into new ones, or None for no change.
    The tool writes this file too: when it did so meanwhile, once more."""
    for _ in range(2):
        data, stamp, mode = _read(path)
        new = change(data)
        if new is None:
            return
        with _locked(path) if lock else contextlib.nullcontext():
            if _write_unless_changed(path, _json(new), mode, stamp):
                return
    raise _Leave("the tool keeps changing it; tried again later")


def _copy_script(home: Path) -> None:
    folder = share_folder(home)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    target, wanted = folder / SCRIPT.name, SCRIPT.read_bytes()
    try:
        if target.read_bytes() == wanted:
            return
    except FileNotFoundError:
        pass
    atomic_write_bytes(target, wanted, mode=0o600)


def _set_up(home: Path, tool: str) -> None:
    command, script = _command(home, tool), str(share_folder(home) / SCRIPT.name)

    def change(data: dict) -> dict | None:
        line = data.get("statusLine")
        if line is not None and not isinstance(line, dict):
            raise _Leave("its statusLine is not understood")
        theirs = (line or {}).get("command")
        if isinstance(theirs, str) and (theirs == command or _calls_ours(theirs, script)):
            return None  # ours, or a script of theirs that calls ours
        before = {"statusLine": line} if "statusLine" in data else {}
        atomic_write_bytes(share_folder(home) / f"before-{tool}.json", _json(before), mode=0o600)
        return {**data, "statusLine": {**(line or {}), **_ours(tool, line or {}, command)}}

    _copy_script(home)
    _change(home / TOOLS[tool] / "settings.json", change, tool == "claude")


def set_up(home: Path) -> None:
    for tool, folder in TOOLS.items():
        try:
            if (home / folder).is_dir():
                _set_up(home, tool)
                _said.difference_update({s for s in _said if s[0] == tool})  # say it anew
        except _Leave as why:
            _say(tool, str(why))
        except Exception as exc:  # the session list goes on
            _say(tool, type(exc).__name__)


def _take_away(home: Path, tool: str) -> None:
    saved = share_folder(home) / f"before-{tool}.json"
    if not saved.exists():
        return
    command, script = _command(home, tool), str(share_folder(home) / SCRIPT.name)
    wrapped = False

    def change(data: dict) -> dict | None:
        nonlocal wrapped
        line = data.get("statusLine")
        theirs = line.get("command") if isinstance(line, dict) else None
        if theirs != command:
            wrapped = isinstance(theirs, str) and _calls_ours(theirs, script)
            return None  # not ours any more: theirs to keep
        try:
            before = json.loads(saved.read_bytes())
            if not isinstance(before, dict):
                raise ValueError
        except (OSError, ValueError):
            raise _Leave("what was there before cannot be read") from None
        old = before.get("statusLine")
        was = old if isinstance(old, dict) else {}
        kept = dict(line)
        for key, value in _ours(tool, was, command).items():
            if key in kept and kept[key] == value:  # ours and untouched
                if key in was:
                    kept[key] = was[key]
                else:
                    del kept[key]
        # Claude Code ignores the whole file when a statusLine has no command: where
        # there was no line before, their additions to ours cannot stand alone.
        useless = tool == "claude" and "command" not in kept
        if isinstance(old, dict) or (kept and not useless):
            return {**data, "statusLine": kept}
        if "statusLine" in before:
            return {**data, "statusLine": old}
        return {k: v for k, v in data.items() if k != "statusLine"}

    if (home / TOOLS[tool]).is_dir():
        _change(home / TOOLS[tool] / "settings.json", change, tool == "claude")
    for reading in state_folder(home).glob(f"{tool}-*.json"):
        reading.unlink(missing_ok=True)
    if not wrapped:  # a script of theirs that calls ours still needs our files
        saved.unlink()


def take_away(home: Path) -> None:
    folder = share_folder(home)
    if not folder.is_dir():
        return
    for tool in TOOLS:
        try:
            _take_away(home, tool)
        except _Leave as why:
            _say(tool, str(why))
        except Exception as exc:
            _say(tool, type(exc).__name__)
    try:
        if not any(folder.glob("before-*.json")):
            (folder / SCRIPT.name).unlink(missing_ok=True)
            folder.rmdir()
    except OSError:
        pass
