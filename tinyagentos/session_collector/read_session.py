"""One page of a session's messages, read backwards from its file.

A page holds only what a person typed, what the agent wrote and, for a tool
call, its kind and the short description the agent gave it. Never a command,
its arguments or its output: no filter finds every password in them. An entry
of a kind that is not known is left out and counted, never guessed.
"""
from __future__ import annotations

import json
import os
import re
import stat
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from tinyagentos.coding_live.pages import MAX_ENTRIES, MAX_PAGE_BYTES

MAX_LINE = 4 * 1024 * 1024  # a longer line is passed over
MAX_SCAN = 16 * 1024 * 1024  # a page may stay short; the next one goes on from there
_BLOCK = 64 * 1024
_ROOM = MAX_PAGE_BYTES - 512  # what is left beside the places and the names of the fields
_CURSOR = re.compile(r"([0-9a-f]{1,16})-([0-9]{1,15})", re.ASCII)


class CannotRead(Exception):
    """The session's messages cannot be shown; the text says why."""


class Moved(CannotRead):
    """The place is not in this file (any more): start at the end again."""


@dataclass
class Line:
    """What one line of the file says, in the order it is shown."""

    entries: list[dict] = field(default_factory=list)
    finished: dict[str, bool] = field(default_factory=dict)  # tool call: went well
    unknown: int = 0


def open_own(path: str) -> int:
    """A plain file of this user, not reached through a link in its last part."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        raise CannotRead("the session's file cannot be opened") from None
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
        os.close(fd)
        raise CannotRead("the session's file is not a file of this user")
    return fd


def _lines_back(fd: int, end: int, floor: int) -> Iterator[tuple[int, bytes | None]]:
    """Whole lines that begin at ``floor`` or later and end before ``end``,
    last one first, with their place. None: too long to be read."""
    rest, at, too_long = b"", end, False
    while at > floor:
        size = min(_BLOCK, at - floor)
        block = os.pread(fd, size, at - size)
        if len(block) != size:
            raise Moved("the file became shorter")
        at -= size
        parts = block.split(b"\n")
        start = at + size + 1
        # The last part belongs to the line whose end was seen before.
        while len(parts) > 1:
            part = parts.pop()
            start -= len(part) + 1
            line = part + rest
            if too_long or line:
                yield start, None if too_long else line
            rest, too_long = b"", False
        rest = parts[0] + rest
        if len(rest) > MAX_LINE:
            rest, too_long = b"", True
    if too_long or rest:
        yield floor, None if too_long else rest


def _whole_end(fd: int, size: int) -> int:
    """The end of the last finished line: the tool may be writing the next."""
    at = size
    while at > 0:
        step = min(_BLOCK, at)
        found = os.pread(fd, step, at - step).rfind(b"\n")
        if found >= 0:
            return at - step + found + 1
        at -= step
    return 0


def _place(cursor: str, inode: int, end: int, fd: int) -> int:
    match = _CURSOR.fullmatch(cursor)
    if match is None or int(match[1], 16) != inode:
        raise Moved("the place is not in this file")
    at = int(match[2])
    if at > end or (at > 0 and os.pread(fd, 1, at - 1) != b"\n"):
        raise Moved("the place is not in this file")
    return at


def read_page(path: str, understand: Callable[[dict], Line], *,
              before: str | None = None, after: str | None = None) -> dict:
    """The newest entries, or those older than ``before``, or only those newer than ``after``.

    ``older`` leads to the page before this one (None: this is the beginning),
    ``newest`` is what to pass as ``after`` next time. ``gap``: more has come
    since ``after`` than fits; the rest is reached with ``older``.
    ``finished`` names tool calls of older pages that have ended meanwhile.
    """
    fd = open_own(path)
    try:
        info = os.fstat(fd)
        inode = info.st_ino & 0xFFFFFFFFFFFFFFFF
        end = _whole_end(fd, info.st_size)
        newest = f"{inode:x}-{end}"
        floor = _place(after, inode, end, fd) if after is not None else 0
        begin = _place(before, inode, end, fd) if before is not None else end
        entries: list[dict] = []
        finished: dict[str, bool] = {}
        unknown = used = 0
        at = begin
        full = False
        for start, raw in _lines_back(fd, begin, floor):
            if raw is None:
                line = Line(unknown=1)
            else:
                line = _understand(raw, understand)
            ended = dict(list(line.finished.items())[:MAX_ENTRIES])
            line.unknown += len(line.finished) - len(ended)
            here, size = [], 0
            for n, entry in enumerate(line.entries):
                entry = {"id": f"{start}.{n}", **entry}
                more = len(json.dumps(entry)) + 16  # what is added to it below
                if len(here) == MAX_ENTRIES or size + more + _cost(ended) > _ROOM:
                    line.unknown += len(line.entries) - n  # one line never fills more than a page
                    break
                here.append(entry)
                size += more
            known = {**finished, **ended}
            for entry in here:
                call = entry.get("call")
                if call in known:
                    entry["ok"] = known.pop(call)
            if (entries or finished) and (len(entries) + len(here) > MAX_ENTRIES or len(known) > MAX_ENTRIES
                                          or used + size + _cost(known) > _ROOM):
                full = True  # this line is read again for the next page
                break
            finished = known
            entries = here + entries
            used += size
            unknown += line.unknown
            at = start
            if begin - at >= MAX_SCAN:
                full = at > floor
                break
        else:
            at = floor
        return {
            "entries": entries,
            "older": f"{inode:x}-{at}" if at > 0 else None,
            "newest": newest,
            "gap": full and after is not None,
            "finished": finished,
            "left_out": unknown,
        }
    finally:
        os.close(fd)


def _cost(finished: dict[str, bool]) -> int:
    return sum(len(call) + 12 for call in finished)


def _understand(raw: bytes, understand: Callable[[dict], Line]) -> Line:
    try:
        line = json.loads(raw)
    except (ValueError, RecursionError):
        return Line(unknown=1)
    return understand(line) if isinstance(line, dict) else Line(unknown=1)
