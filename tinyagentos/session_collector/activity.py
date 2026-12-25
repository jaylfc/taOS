"""What a working session does right now, as one word of a fixed list.

Read from the last tool call in the session's file that has no result yet. The
word and the time it began are all that is taken from the file: never a title,
a command or a path."""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import UTC, datetime

from tinyagentos.session_collector import read_antigravity, read_claude_code
from tinyagentos.session_collector.read_session import CannotRead, _lines_back, _understand, _whole_end, open_own
from tinyagentos.session_collector.run import Collector

logger = logging.getLogger(__name__)

READERS = {"claude": read_claude_code, "antigravity": read_antigravity}

EVERY = 2.0  # seconds
_LOOK_BACK = 512 * 1024
_KINDS = {
    "Bash": "command", "BashOutput": "command", "Monitor": "command",
    "Edit": "edit", "MultiEdit": "edit", "NotebookEdit": "edit", "Write": "edit",
    "Glob": "read", "Grep": "read", "LS": "read", "Read": "read",
    "WebFetch": "web", "WebSearch": "web", "web_fetch": "web", "web_search": "web",
    "Agent": "helper", "Task": "helper",
}


def now_doing(path: str, understand=read_claude_code.understand) -> dict:
    fd = open_own(path)
    try:
        end = _whole_end(fd, os.fstat(fd).st_size)
        ended: set[str] = set()
        for _, raw in _lines_back(fd, end, max(0, end - _LOOK_BACK)):
            if raw is None:
                continue
            line = _understand(raw, understand)
            ended.update(line.finished)
            for entry in reversed(line.entries):
                if entry["kind"] == "tool" and entry.get("call") not in ended:
                    since = {}
                    if "at" in entry:
                        at = datetime.fromisoformat(entry["at"]).astimezone(UTC)
                        since = {"activity_since": at.strftime("%Y-%m-%dT%H:%M:%SZ")}
                    return {"activity": _KINDS.get(entry["tool"], "tool"), **since}
            if any(entry["kind"] != "tool" for entry in line.entries):
                return {"activity": "thinking"}  # what stands before it is over
        return {"activity": "thinking"}
    finally:
        os.close(fd)


class Activities:
    """Keeps ``collector.activity`` right for the sessions that work."""

    def __init__(self, collector: Collector, *, home: str | None = None):
        self.collector = collector
        self.home = home or os.environ.get("HOME") or "/nonexistent"
        self._known: dict[str, tuple[tuple, dict]] = {}  # session -> file as it was, what it said
        self._known_agy: dict[str, tuple[tuple, dict]] = {}  # the same, for Antigravity sessions

    async def run(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.look)
            except Exception as exc:  # the list goes on without it
                logger.warning("the activity could not be read (%s)", type(exc).__name__)
            await asyncio.sleep(EVERY)

    def look(self) -> None:
        found, seen = {}, set()
        for tool, reader in READERS.items():
            for key, session in self.collector.working(tool):
                known = self._known if tool == "claude" else self._known_agy
                seen.add((tool, session))
                try:
                    found[key] = self._of(tool, reader, session, known)
                except (CannotRead, OSError):
                    known.pop(session, None)
                except Exception as exc:  # one odd session must not stop the others
                    logger.warning("the activity of a session could not be read (%s)", type(exc).__name__)
                    known.pop(session, None)
        for tool, held in (("claude", self._known), ("antigravity", self._known_agy)):
            for session in set(held) - {s for t, s in seen if t == tool}:
                del held[session]
        self.collector.set_activity(found)

    def _of(self, tool: str, reader, session: str, known_files: dict) -> dict:
        path = reader.session_file(session, self.home)  # each time: a second one may have come
        info = os.stat(path, follow_symlinks=False)
        stamp = (info.st_ino, info.st_size, info.st_mtime_ns)
        known = known_files.get(session)
        if known is None or known[0] != stamp:
            doing = now_doing(path) if tool == "claude" else now_doing(path, reader.understand)
            known = known_files[session] = (stamp, doing)
        return known[1]
