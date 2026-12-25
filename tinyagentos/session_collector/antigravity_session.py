"""Which conversation a running Antigravity CLI (``agy``) is in, and its state.

tuiui tells the session id only for Claude Code. ``agy`` holds an exclusive lock
on ``<home>/.gemini/antigravity-cli/presence/<conversation id>.lock``, so the
lock of its process names the conversation. The conversation can change while
``agy`` runs (/new, /resume), so it is looked up every time.

The state comes from the last whole line of the transcript. Only the state and
its time are taken: never a word of the talk.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import UTC, datetime

from tinyagentos.session_collector import read_antigravity
from tinyagentos.session_collector.read_session import CannotRead, _lines_back, _whole_end, open_own

LOCKS = "/proc/locks"  # a parameter of the functions, so tests can use their own
PROC = "/proc"  # the same, for the open files of a process
TOOL = "antigravity"
OLD_AFTER = 30 * 60  # seconds; an older last line says nothing about now
_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.ASCII)


def conversation_id(pid: object, home: str | None, locks: str | None = None,
                   proc: str | None = None) -> str | None:
    """The conversation whose presence lock *pid* holds. None unless exactly one.

    First the device and the inode of a held lock must both be those of the lock
    file. On btrfs, stat() gives the device of the subvolume while /proc/locks
    gives that of the superblock, so they never agree there: then a lock whose
    inode matches counts only if *pid* really has that very file open.
    """
    if type(pid) is not int or pid <= 0 or not home:
        return None
    folder = os.path.join(home, ".gemini", "antigravity-cli", "presence")
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    files: dict[tuple[int, int, int], tuple[str, os.stat_result]] = {}
    for name in names:
        cid = name[:-5] if name.endswith(".lock") else None
        if cid is None or _ID.fullmatch(cid) is None:
            continue
        try:
            info = os.stat(os.path.join(folder, name))  # gone meanwhile: not a match
        except (OSError, ValueError):
            continue
        files[(os.major(info.st_dev), os.minor(info.st_dev), info.st_ino)] = (cid, info)
    if not files:
        return None
    try:
        with open(LOCKS if locks is None else locks, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    found, by_inode = set(), set()
    for line in lines:
        parts = line.split()
        # "7: -> FLOCK ..." is a lock that waits, not one that is held.
        if len(parts) < 6 or parts[1:4] != ["FLOCK", "ADVISORY", "WRITE"] or parts[4] != str(pid):
            continue
        bits = parts[5].split(":")
        if len(bits) != 3:
            continue
        try:  # major and minor are hexadecimal here
            key = (int(bits[0], 16), int(bits[1], 16), int(bits[2]))
        except ValueError:
            continue
        if key in files:
            found.add(files[key][0])
        else:
            by_inode.update(k for k in files if k[2] == key[2])
    for key in by_inode:
        cid, info = files[key]
        if _has_open(pid, info, PROC if proc is None else proc):
            found.add(cid)
    return found.pop() if len(found) == 1 else None


def _has_open(pid: int, info: os.stat_result, proc: str) -> bool:
    """Whether process *pid* has the file *info* open. Both stats agree on btrfs."""
    fds = os.path.join(proc, str(pid), "fd")
    try:
        names = os.listdir(fds)
    except OSError:
        return False
    for name in names:
        try:
            got = os.stat(os.path.join(fds, name))  # gone meanwhile: not this one
        except (OSError, ValueError):
            continue
        if (got.st_dev, got.st_ino) == (info.st_dev, info.st_ino):
            return True
    return False


def state_of(path: str, now: float | None = None) -> tuple[str, str | None]:
    """(state, state_since) from the last whole line of the transcript.

    An answer without tool calls is idle, every other line is working, and a
    line older than 30 minutes says unknown. A last line that is too long to
    read, is not readable JSON or has no usable time has no time of its own:
    then the age is that of the file, and state_since is None. Whether ``agy``
    waits for a permission cannot be seen here, so "waiting" is never said.
    """
    try:
        fd = open_own(path)
    except (CannotRead, OSError):
        return "unknown", None
    try:
        info = os.fstat(fd)
        end = _whole_end(fd, info.st_size)
        seen, raw = False, None
        for _, raw in _lines_back(fd, end, 0):
            seen = True
            break
    except (CannotRead, OSError):
        return "unknown", None
    finally:
        os.close(fd)
    if not seen:
        return "unknown", None
    clock = time.time() if now is None else now
    line = None
    if raw is not None:
        try:
            line = json.loads(raw)
        except (ValueError, RecursionError):
            line = None
    idle = isinstance(line, dict) and line.get("type") == "PLANNER_RESPONSE" and not line.get("tool_calls")
    word = "idle" if idle else "working"
    when = _time(line.get("created_at")) if isinstance(line, dict) else None
    if when is None:
        return ("unknown" if clock - info.st_mtime > OLD_AFTER else word), None
    since = datetime.fromtimestamp(when, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if clock - when > OLD_AFTER:
        return "unknown", since
    return word, since


def state_of_session(session: str | None, home: str | None, now: float | None = None) -> tuple[str, str | None]:
    if session is None or not home:
        return "unknown", None
    try:
        return state_of(read_antigravity.session_file(session, home), now)
    except (CannotRead, OSError):
        return "unknown", None


def _time(value: object) -> float | None:
    try:
        stamp = datetime.fromisoformat(value) if isinstance(value, str) and len(value) <= 40 else None
        if stamp is None or stamp.tzinfo is None:
            return None
        when = stamp.timestamp()
        return when if when >= 0 else None  # the controller refuses a time before 1970, and the list with it
    except (ValueError, OverflowError, OSError):
        return None
