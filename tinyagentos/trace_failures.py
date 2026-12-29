"""The same failure, once (``GET /api/trace/failures``, #5005 part 2).

Part 1 (``trace_search.py``) finds single events; this groups the failures
among them by kind, tool and a cleaned text, so the tenth copy of one break
is one line with a count of ten. The cleaned text has the parts that vary
from copy to copy -- numbers, ids, paths, times and addresses -- replaced by
placeholders.

The scan follows part 1's rules for small machines: hours newest first, a
limit on files opened and on time per request, and ``complete: false`` with
a cursor when it stopped early. Groups in such an answer cover only the
stretch that was read; the caller goes on with the cursor and adds the
counts up (the CLI does). A bucket is either read whole or not at all, so
no failure is counted twice and none is lost between pages.

What counts as a failure is :func:`tinyagentos.trace_rules.is_failure`, the
one function part 1 put there for this. Everything here is synchronous
sqlite3 and file work: call :func:`failures` in a worker thread. Nothing
here decides which agents a caller may read; the route passes only those in.
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from tinyagentos.trace_search import (
    MAX_FILES as _SEARCH_MAX_FILES,
    MAX_SECONDS as _SEARCH_MAX_SECONDS,
    Filters,
    Position,
    _Clock,
    _NO_KEY,
    _OutOfTime,
    _clean_strings,
    _event,
    _list_hours,
    _open_db,
    _open_text,
    _parse_jsonl_event,
    _reason,
)

MAX_FILES = _SEARCH_MAX_FILES      # files opened per request, as in the search
MAX_SECONDS = _SEARCH_MAX_SECONDS  # time per request; the first bucket is always finished
_BATCH = 200                       # rows between clock checks, as in the search

# -- cleaning ------------------------------------------------------------------
# The order matters: a URL holds an address and a path, a date-time holds a
# time and numbers, an IPv4 address is four numbers. Each pattern runs once,
# on what the patterns before it left.

_URL = re.compile(r"\b(?:https?|ftp)://\S+")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_DATETIME = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?"
                       r"(?:\s?(?:Z|[+-]\d{2}:?\d{2}))?\b")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TIME = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?\b")
_IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?\b")
_IPV6 = re.compile(r"\b(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}\b")
_WIN_PATH = re.compile(r"\b[A-Za-z]:\\(?:[^\s\\/:*?\"<>|]+\\)*[^\s\\/:*?\"<>|]*")
_PATH = re.compile(r"(?<![\w.])/(?:[^\s/:]+/)*[^\s/:]*")
_UUID = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                   r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_HEX_ID = re.compile(r"\b[0-9a-fA-F]{16,}\b")
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")

_CLEANERS_EARLY = (
    (_DATETIME, "<time>"), (_DATE, "<time>"),
    # IPv4 before the bare time: 10.0.0.3:80 ends in what looks like a time.
    (_IPV4, "<addr>"),
)
_CLEANERS_LATE = (
    (_TIME, "<time>"), (_IPV6, "<addr>"),
    (_WIN_PATH, "<path>"), (_PATH, "<path>"),
    (_UUID, "<id>"), (_HEX_ID, "<id>"), (_NUMBER, "<n>"),
)

_EMAIL_MAX = 320  # a real address is at most 254 characters


_EMAIL_LOCAL_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._%+-")
_EMAIL_DOMAIN_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")


def _is_email_local_char(ch: str) -> bool:
    # Besides the ASCII punctuation of an address, any alphanumeric
    # character counts -- including Unicode ones (müller, jörg) -- so a
    # whole non-ASCII local part is replaced, not just its ASCII tail.
    return ch in _EMAIL_LOCAL_CHARS or ch.isalnum()


def _is_email_domain_char(ch: str) -> bool:
    return ch in _EMAIL_DOMAIN_CHARS or ch.isalnum()


def _sub_email(text: str) -> str:
    """Replace email addresses in linear time. The strict pattern retries
    the remaining suffix at every word boundary, so applying it to a whole
    message is quadratic on dotted text that is not an address. Instead,
    jump from @ to @ and expand over the address characters on each side
    (bounded): neither expansion can cross an @, so no candidate is ever
    skipped, and a candidate counts as an address when its domain side
    holds a dot, as with the pattern."""
    out: list[str] = []
    i = 0
    while True:
        at = text.find("@", i)
        if at == -1:
            out.append(text[i:])
            return "".join(out)
        start = at
        while start > i and _is_email_local_char(text[start - 1]) and at - start < _EMAIL_MAX:
            start -= 1
        end = at + 1
        while end < len(text) and _is_email_domain_char(text[end]) and end - at <= _EMAIL_MAX:
            end += 1
        while end > at + 1 and text[end - 1] == ".":
            end -= 1  # a trailing dot is the sentence's, not the address's
        candidate = text[start:end]
        domain = candidate.split("@", 1)[1] if "@" in candidate else ""
        out.append(text[i:start])
        # A candidate counts only with a local part (start < at): a bare
        # "@pkg.first" is a dotted name, not an address, and replacing it
        # would merge different failures that happen to share the wording.
        out.append("<addr>" if start < at and "." in domain else candidate)
        i = end


_IPV6_TOKEN = re.compile(r"(?<![0-9a-fA-F:])[0-9a-fA-F:]*:[0-9a-fA-F:]*")


def _ipv6_or_keep(m: re.Match) -> str:
    """Replace a colon-run only when it is a complete IPv6 address, so an
    address whose groups look like a time (2001:db8:0:12:34:0:0:1) is
    replaced whole, before the bare-time pattern can take a piece of it --
    while 10:20:30, which is not an address, is left for that pattern."""
    try:
        ipaddress.IPv6Address(m.group(0))
    except ValueError:
        return m.group(0)
    return "<addr>"


def clean_text(text: str) -> str:
    """One failure's text with the varying parts replaced, so copies group
    together. The full cleaned text is the group's identity; only the
    displayed summary is truncated (see _Group.answer)."""
    text = _URL.sub("<addr>", text)
    text = _sub_email(text)
    for pattern, placeholder in _CLEANERS_EARLY:
        text = pattern.sub(placeholder, text)
    text = _IPV6_TOKEN.sub(_ipv6_or_keep, text)
    for pattern, placeholder in _CLEANERS_LATE:
        text = pattern.sub(placeholder, text)
    return " ".join(text.split())


def _failure_text(event: dict) -> str:
    """The words of a failure: where its kind keeps them."""
    payload = event.get("payload")
    payload = payload if isinstance(payload, dict) else {}
    kind = event.get("kind")
    if kind == "error":
        text = payload.get("message") or payload.get("stage") or event.get("error")
    elif kind == "tool_result":
        text = event.get("error") or payload.get("result") or payload.get("message")
    else:  # llm_call
        text = event.get("error") or payload.get("message") or payload.get("error")
    if text is None:
        return ""
    # No surrogate cleaning here: both readers clean every string
    # of an event when they build it (see _clean_strings in
    # trace_search.py), so the words, the tool and the id are
    # already safe to encode.
    return str(text)


def _tool(event: dict) -> str | None:
    payload = event.get("payload")
    tool = payload.get("tool") if isinstance(payload, dict) else None
    return tool if isinstance(tool, str) else None


# -- groups --------------------------------------------------------------------


@dataclass
class _Group:
    kind: str | None
    tool: str | None
    text: str
    count: int = 0
    agents: set[str] = field(default_factory=set)
    first_seen: float = 0.0
    last_seen: float = 0.0
    examples: list[str] = field(default_factory=list)

    def add(self, agent: str, event: dict) -> None:
        at = event["created_at"]
        if not self.count or at < self.first_seen:
            self.first_seen = at
        if not self.count or at > self.last_seen:
            self.last_seen = at
        self.count += 1
        self.agents.add(agent)
        if len(self.examples) < 3:
            self.examples.append(str(event.get("id")))

    def answer(self) -> dict:
        # `key` is the identity of the cleaned text, not of the group:
        # the sha256 of the full cleaned text, so a long failure does not
        # make a long answer, and the same text under another kind or
        # tool has the same `key`. `text` is that text truncated for
        # display. Callers merging pages must merge on `kind`, `tool`
        # and `key` together, as taosctl already does: two different
        # failures can share a `text`, and two different groups can
        # share a `key`.
        return {"kind": self.kind, "tool": self.tool, "text": self.text[:200],
                "key": hashlib.sha256(self.text.encode()).hexdigest(),
                "count": self.count,
                "agents": sorted(self.agents), "first_seen": self.first_seen,
                "last_seen": self.last_seen, "examples": self.examples}


def _add(groups: dict[tuple, _Group], agent: str, event: dict) -> None:
    key = (event.get("kind"), _tool(event), clean_text(_failure_text(event)))
    group = groups.get(key)
    if group is None:
        group = groups[key] = _Group(key[0], key[1], key[2])
    group.add(agent, event)


# -- one agent, one hour ---------------------------------------------------------


@dataclass
class _Read:
    events: list[dict] = field(default_factory=list)
    unreadable: list[dict] = field(default_factory=list)


class _FailureBucket:
    """Reads one agent's files of one hour and keeps the failures.

    Mirrors the search's bucket reader (same dedupe between the database and
    the JSONL files, same broken-line reporting) but needs no text index:
    the failure rule is decided from the event itself.
    """

    def __init__(self, agent: str, hour: str, files: dict[str, Path], f: Filters, clock: _Clock):
        self.agent, self.hour, self.files, self.f = agent, hour, files, f
        self.clock = clock
        self.out = _Read()
        self._db_ids: set[str] | None = None  # ids the database scan read, once it has read them
        self._db_lookup_reported = False

    def read(self) -> _Read:
        db = None
        try:
            if ".db" in self.files:
                try:
                    db = _open_db(self.files[".db"])
                    db.set_progress_handler(self.clock.expired, 10_000)
                    self.out.events += self._database(db)
                except Exception as exc:  # a database we cannot read is named, never fatal
                    self.clock.check()  # interrupted by the clock, not broken
                    self._report("db", _reason(exc))
                    # Nothing was counted from this database, so its index
                    # must not suppress the JSONL copies of the same events.
                    # (db is None when opening it is what failed.)
                    if db is not None:
                        db.close()
                        db = None
            seen: set[str] = set()
            for suffix in (".jsonl", ".late.jsonl"):
                if suffix in self.files:
                    self.out.events += self._jsonl(self.files[suffix], suffix[1:], seen, db)
        finally:
            if db is not None:
                db.close()
        return self.out

    def _report(self, source: str, error: str) -> None:
        self.out.unreadable.append(
            {"agent": self.agent, "bucket": self.hour, "source": source, "error": error})

    def _checked(self, rows: Iterable) -> Iterator:
        for n, row in enumerate(rows):
            if n % _BATCH == 0:
                self.clock.check()
            yield row

    def _database(self, db: sqlite3.Connection) -> list[dict]:
        where, params = self.f.sql()
        rows = db.execute(f"SELECT t.* FROM trace_events t WHERE {where}", params)
        scanned: set[str] = set()
        events: list[dict] = []
        for event in map(_event, self._checked(rows)):
            scanned.add(event["id"])
            if self.f.wants(event):
                events.append(event)
        self._db_ids = scanned
        return events

    def _jsonl(self, path: Path, source: str, seen: set[str], db) -> list[dict]:
        broken = 0
        local: set[str] = set()

        def events() -> Iterator[dict]:
            nonlocal broken
            with closing(_open_text(path)) as lines:
                for line in self._checked(lines):
                    if not line.strip():
                        continue
                    try:
                        raw = _parse_jsonl_event(line)
                    except (ValueError, TypeError, KeyError, RecursionError):
                        broken += 1
                        continue
                    event = _clean_strings(raw)
                    known = raw["id"] in seen or raw["id"] in local
                    local.add(raw["id"])
                    # An event is written twice when a caller sends its id again: the first one counts.
                    if not known and self.f.wants(event) and not self._in_db(db, raw["id"]):
                        yield event

        try:
            found = list(events())
        except OSError as exc:
            self._report(source, _reason(exc))
            return []
        # The file read whole, so its ids join the bucket-wide set. A file
        # whose read failed counted nothing, and its ids must not suppress
        # the resent copies of the same events in the sibling file.
        seen |= local
        if broken:
            self._report(source, f"{broken} line{'s' if broken > 1 else ''} could not be read")
        return found

    def _in_db(self, db, event_id: str) -> bool:
        if db is None:
            return False
        try:
            event_id.encode("utf-8")
        except UnicodeEncodeError:
            # No database row can hold an id SQLite cannot encode, and
            # looking up its cleaned form could match a different row.
            return False
        try:
            return db.execute("SELECT 1 FROM trace_events WHERE id = ?",
                              (event_id,)).fetchone() is not None
        except sqlite3.Error as exc:
            self.clock.check()
            # A failed lookup is not proof the event is absent: the scan of
            # this database may already have counted its copy. Name the
            # database unreadable (once) and trust the ids that scan read;
            # without a completed scan, suppress the copy rather than
            # count an event twice.
            if not self._db_lookup_reported:
                self._db_lookup_reported = True
                self._report("db", _reason(exc))
            if self._db_ids is not None:
                return event_id in self._db_ids
            return True


# -- the walk --------------------------------------------------------------------


def failures(data_dir: Path, agents: Iterable[str], f: Filters, *, cursor: str | None = None,
             max_files: int | None = None, max_seconds: float | None = None) -> dict:
    """Groups of the failures over *agents*, from the stretch one request may read.

    ``complete`` is true when nothing is left to scan. Otherwise ``stopped``
    says why the scan ends (``files`` or ``time``) and ``next_cursor`` goes on
    from there; the groups of such an answer are partial and the caller adds
    the counts of the next answers to them.
    """
    max_files = MAX_FILES if max_files is None else max_files
    clock = _Clock(time.monotonic() + (MAX_SECONDS if max_seconds is None else max_seconds))
    start = Position.decode(cursor) if cursor else None
    unreadable: list[dict] = []
    hours = _list_hours(Path(data_dir).resolve() / "trace", agents, f,
                        start.hour if start else None, unreadable)
    groups: dict[tuple, _Group] = {}
    opened, stopped, after = 0, None, None
    for hour in sorted(hours, reverse=True):
        at = start if start and start.hour == hour else Position(hour)
        counted: list[tuple[str, _Read]] = []
        stop_agent: str | None = None
        for agent in sorted(a for a in hours[hour] if a >= at.agent):
            files = hours[hour][agent]
            clock.on = opened > 0
            if opened and opened + len(files) > max_files:
                stopped, stop_agent = "files", agent
                break
            if clock.expired():
                stopped, stop_agent = "time", agent
                break
            opened += len(files)
            try:
                counted.append((agent, _FailureBucket(agent, hour, files, f, clock).read()))
            except _OutOfTime:
                stopped, stop_agent = "time", agent
                break
        for agent, one in counted:
            unreadable += one.unreadable
            for event in one.events:
                _add(groups, agent, event)
        if stopped:
            # What was counted stays counted; the cursor names the agent the
            # scan stopped at, and a later page goes on there. Agents before
            # it in this hour are not read again.
            after = Position(hour, at.below, stop_agent or "",
                             at.agent_below if stop_agent == at.agent else _NO_KEY)
            break
    answer = [g.answer() for g in groups.values()]
    answer.sort(key=lambda g: (-g["count"], -g["last_seen"], g["text"]))
    return {"groups": answer, "complete": after is None, "stopped": stopped,
            "next_cursor": after.encode() if after else None, "unreadable": unreadable}
