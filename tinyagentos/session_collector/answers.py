"""Which model answered in a working session, and when.

Read from what is added to the session's file and to those of its helpers. The
model's name and the time are all that is taken: never a word of the talk."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import UTC, datetime

from tinyagentos.session_collector.activity import READERS
from tinyagentos.session_collector.read_session import CannotRead, open_own
from tinyagentos.session_collector.run import Collector

logger = logging.getLogger(__name__)

# As the controller takes it: anything else is not sent.
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/\[\]-]{0,63}")
EVERY = 1.5  # seconds
MOST = 6  # the newest of a session
_AFTERWARDS = 10.0  # the last answer is written while the session comes to rest
_BLOCK = 4 * 1024 * 1024  # of one file at a time; what is more is left out
_HELPERS = 64


class _File:
    """Reads on where it stopped. It begins at the end: what was is no news."""

    def __init__(self, path: str, begin: bool, tool: str = "claude"):
        self.path, self.inode, self.at = path, 0, 0
        self.begin = begin
        self.tool = tool
        self.ids: list[str] = []

    def new(self) -> list[tuple[str, str]]:
        fd = open_own(self.path)
        try:
            info = os.fstat(fd)
            if info.st_ino != self.inode:
                self.at = 0 if self.begin or self.inode else info.st_size
                self.inode = info.st_ino
            if info.st_size < self.at:
                self.at = info.st_size
            if info.st_size - self.at > _BLOCK:
                self.at = info.st_size - _BLOCK
            data = os.pread(fd, info.st_size - self.at, self.at)
        finally:
            os.close(fd)
        whole = data.rfind(b"\n") + 1
        self.at += whole
        return [found for raw in data[:whole].split(b"\n") if (found := self._answer(raw))]

    def _answer(self, raw: bytes) -> tuple[str, str] | None:
        if self.tool == "antigravity":
            return self._agy_answer(raw)
        if b'"assistant"' not in raw:
            return None
        try:
            line = json.loads(raw)
            message = line["message"]
            name, model = message["id"], message["model"]
            at = datetime.fromisoformat(line["timestamp"]).astimezone(UTC)
        except (ValueError, KeyError, TypeError, RecursionError):
            return None
        if line.get("type") != "assistant" or not isinstance(name, str) or not isinstance(model, str) \
                or _MODEL.fullmatch(model) is None or name in self.ids:  # one answer has a line for each of its parts
            return None
        self.ids = [*self.ids[-50:], name]
        return at.isoformat(timespec="milliseconds").replace("+00:00", "Z"), model

    def _agy_answer(self, raw: bytes) -> tuple[str, str] | None:
        """An answer of agy: the model's name and the time, never a word of the talk."""
        if b'"PLANNER_RESPONSE"' not in raw:
            return None
        try:
            line = json.loads(raw)
            model = line["model"]
            stamp = line["created_at"]
            at = datetime.fromisoformat(stamp).astimezone(UTC) if isinstance(stamp, str) \
                and datetime.fromisoformat(stamp).tzinfo is not None else None
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError, OSError):
            return None
        if at is None or line.get("type") != "PLANNER_RESPONSE" or not isinstance(model, str) \
                or _MODEL.fullmatch(model) is None:
            return None
        return at.isoformat(timespec="milliseconds").replace("+00:00", "Z"), model


class Answers:
    """Keeps ``collector.answers`` right for the sessions that work."""

    def __init__(self, collector: Collector, *, home: str | None = None):
        self.collector = collector
        self.home = home or os.environ.get("HOME") or "/nonexistent"
        self._until: dict[tuple, tuple[str, float]] = {}  # row key -> session, how long to look
        self._files: dict[str, dict[str, _File]] = {}  # session -> its files
        self._files_agy: dict[str, dict[str, _File]] = {}  # the same, for Antigravity sessions
        self._found: dict[tuple, list[dict]] = {}

    async def run(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.look)
            except Exception as exc:  # the list goes on without it
                logger.warning("the models could not be read (%s)", type(exc).__name__)
            await asyncio.sleep(EVERY)

    def look(self) -> None:
        now = time.monotonic()
        busy = set()
        for tool in READERS:  # claude first: a row is one tool's, and claude keeps its place
            for key, session in self.collector.working(tool):
                if key not in busy:
                    busy.add(key)
                    self._until[key] = ((tool, session), now + _AFTERWARDS)
        self._until = {k: v for k, v in self._until.items() if v[1] > now}
        # A session at rest is not read, but keeps its place: its next answer is news.
        for tool, files in (("claude", self._files), ("antigravity", self._files_agy)):
            kept = {s for (t, s), _ in self._until.values() if t == tool} | self.collector.listed(tool)
            for session in set(files) - kept:
                del files[session]
        self._found = {k: v for k, v in self._found.items() if k in self._until}
        for key, ((tool, session), _) in self._until.items():
            try:
                fresh = self._read(session, tool)
            except (CannotRead, OSError):
                self._files_of(tool).pop(session, None)
                continue
            except Exception as exc:  # one odd session must not stop the others
                logger.warning("the models of a session could not be read (%s)", type(exc).__name__)
                self._files_of(tool).pop(session, None)
                continue
            if fresh:
                told = [{"model": model, "at": at} for at, model in sorted(fresh)]
                self._found[key] = [*self._found.get(key, []), *told][-MOST:]
        self.collector.set_answers(dict(self._found))

    def _files_of(self, tool: str) -> dict[str, dict[str, _File]]:
        return self._files if tool == "claude" else self._files_agy

    def _read(self, session: str, tool: str = "claude") -> list[tuple[str, str]]:
        files = self._files_of(tool)
        known = files.get(session)
        first = known is None
        if first:
            path = READERS[tool].session_file(session, self.home)
            known = files[session] = {path: _File(path, False, tool)}
        main = next(iter(known))
        names = []
        if tool == "claude":
            try:
                with os.scandir(main.removesuffix(".jsonl") + "/subagents") as helpers:
                    names = [e.path for e in helpers if e.name.endswith(".jsonl") and e.is_file(follow_symlinks=False)
                             and (e.path in known or time.time() - e.stat(follow_symlinks=False).st_mtime < 60)]
            except OSError:
                names = []
        for path in names[:_HELPERS]:
            known.setdefault(path, _File(path, not first))  # one that begins later is new from its first line
        out = []
        for path, file in list(known.items()):
            try:
                out += file.new()
            except (CannotRead, OSError) as exc:
                if path == main:
                    raise
                # open_own turns a missing file into CannotRead: the cause still says it is gone.
                if isinstance(exc, FileNotFoundError) or isinstance(exc.__context__, FileNotFoundError):
                    del known[path]
        return out
