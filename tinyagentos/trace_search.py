"""Text search over the traces of many agents, newest first (``GET /api/trace/search``).

The trace store keeps one file per agent and hour, so a controller can hold
thousands of them. The search walks the hours backwards and stops when the page
is full or when it has opened its share of files or used its time. The answer
then says ``complete: false`` and carries a cursor that continues at that spot.

Everything here is synchronous sqlite3 and file work: call :func:`search` in a
worker thread. It opens files read-only and never goes through the store's
writer connections.

What an event is found by: its kind and ``error`` column, and from the payload
the text, content, tool name, arguments and result (what the text index holds).
Three groups are not in that index and are matched against a small index in
memory instead, so the same words find them:

- the JSONL files: events written while the database failed, or late;
- ``error`` events, whose ``message`` and ``stage`` the index does not hold;
- buckets older than the text index.

Nothing here decides which agents a caller may read. The route passes only
those in.
"""
from __future__ import annotations

import base64
import hashlib
import heapq
import json
import math
import os
import re
import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

from tinyagentos.otel.span_store import _safe_slug
from tinyagentos.trace_rules import FAILURE_KINDS, is_failure, visible_to
from tinyagentos.trace_store import _bucket_overlaps, _fts_phrase_query, _render_fts_text

MAX_FILES = 200     # files opened per request
MAX_SECONDS = 2.0   # time per request; the first agent of the first hour is always finished
_BATCH = 200        # events held at once by the in-memory matcher

_FILE_RE = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2})(\.db|\.jsonl|\.late\.jsonl)")
_HOUR_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}")
_NO_KEY = (math.inf, "", "")  # above every event


class BadSearch(ValueError):
    """The question or the cursor cannot be used; the message says why."""


@dataclass(frozen=True)
class Filters:
    q: str
    user_id: str | None = None
    kind: str | None = None
    errors_only: bool = False
    since: float | None = None
    until: float | None = None

    def wants(self, event: dict) -> bool:
        at = event["created_at"]
        return ((self.kind is None or event.get("kind") == self.kind)
                and (self.since is None or at >= self.since)
                and (self.until is None or at <= self.until)
                and visible_to(event, self.user_id)
                and (not self.errors_only or is_failure(event)))

    def sql(self) -> tuple[str, list]:
        """The part of :meth:`wants` the database can do; the rest needs the payload."""
        clauses, params = ["1"], []
        for clause, value in (("t.kind = ?", self.kind), ("t.created_at >= ?", self.since),
                              ("t.created_at <= ?", self.until)):
            if value is not None:
                clauses.append(clause)
                params.append(value)
        if self.errors_only:
            clauses.append(f"t.kind IN ({', '.join('?' * len(FAILURE_KINDS))})")
            params.extend(FAILURE_KINDS)
        return " AND ".join(clauses), params


@dataclass(frozen=True)
class Position:
    """Where the next page starts: in ``hour``, with events below ``below``.

    An hour is read for all agents and sorted. When the limits do not allow a
    whole hour, it is read one agent at a time: then ``agent`` is the one to go on
    with, and ``agent_below`` where it stopped.
    """
    hour: str
    below: tuple = _NO_KEY
    agent: str = ""
    agent_below: tuple = _NO_KEY

    def key_for(self, agent: str) -> tuple:
        return min(self.below, self.agent_below) if agent == self.agent else self.below

    def encode(self) -> str:
        keys = [None if k == _NO_KEY else list(k) for k in (self.below, self.agent_below)]
        raw = json.dumps([self.hour, keys[0], self.agent, keys[1]]).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    @classmethod
    def decode(cls, text: str) -> Position:
        def key(value) -> tuple:
            if value is None:
                return _NO_KEY
            at, agent, tie = value
            if not (type(at) in (int, float) and math.isfinite(at) and type(agent) is type(tie) is str):
                raise ValueError(value)
            return (at, agent, tie)

        try:
            raw = base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)
            hour, below, agent, agent_below = json.loads(raw)
            if type(hour) is not str or not _HOUR_RE.fullmatch(hour) or type(agent) is not str:
                raise ValueError(hour)
            return cls(hour, key(below), agent, key(agent_below))
        except (ValueError, TypeError, OverflowError, RecursionError) as exc:
            raise BadSearch("cursor is not one this search gave out") from exc


def _key(agent: str, event: dict) -> tuple:
    """Newest first with a fixed order for equal times. The id is hashed because a caller may choose
    a very long one, and the key travels in the cursor."""
    tie = hashlib.sha1(str(event.get("id")).encode(errors="replace"), usedforsecurity=False).hexdigest()[:16]
    return (event["created_at"], agent, tie)


class _OutOfTime(Exception):
    pass


@dataclass
class _Clock:
    """The request's time. Off for the first agent, so every request gets at least one step further."""
    ends: float
    on: bool = False

    def expired(self) -> bool:
        return self.on and time.monotonic() >= self.ends

    def check(self) -> None:
        if self.expired():
            raise _OutOfTime


@dataclass
class _Found:
    """The newest ``want`` hits of one agent in one hour, and what could not be read there."""
    hits: list[tuple[tuple, dict]] = field(default_factory=list)
    unreadable: list[dict] = field(default_factory=list)


class _Matcher:
    """Matches events that are not in a bucket's text index, with the same tokenizer and query."""

    def __init__(self, q: str):
        self.query = _fts_phrase_query(q.replace("\x00", " "))
        if not self.query:
            raise BadSearch("q is empty")
        self._db = sqlite3.connect(":memory:", check_same_thread=False)
        self._db.execute("CREATE VIRTUAL TABLE fts USING fts5(id UNINDEXED, text)")
        try:
            self._db.execute("SELECT 1 FROM fts WHERE fts MATCH ?", (self.query,)).fetchall()
        except sqlite3.Error as exc:  # found here once, so it is not blamed on every bucket
            self.close()
            raise BadSearch("q cannot be searched; use fewer words") from exc

    def close(self) -> None:
        self._db.close()

    def matches(self, events: Iterable[dict]) -> Iterator[tuple[dict, str]]:
        events = iter(events)
        while batch := list(islice(events, _BATCH)):
            self._db.execute("DELETE FROM fts")
            self._db.executemany("INSERT INTO fts (rowid, text) VALUES (?, ?)",
                                 [(n, _text_of(e)) for n, e in enumerate(batch)])
            for n, snippet in self._db.execute(f"SELECT rowid, {_snippet('fts')} FROM fts WHERE fts MATCH ?",
                                               (self.query,)).fetchall():
                yield batch[n], snippet


def _text_of(event: dict) -> str:
    text = _render_fts_text(event)
    payload = event.get("payload")
    if event.get("kind") == "error" and isinstance(payload, dict):
        text = " ".join([text, *(str(payload[k]) for k in ("stage", "message") if payload.get(k))])
    return text


def _snippet(table: str) -> str:
    return f"snippet({table}, 1, char(2), char(3), '', 24)"


def _around_match(snippet: str) -> str:
    """At most 240 characters around the first match. FTS5 counts words, and one word can be very long."""
    start = max(0, snippet.find("\x02") - 80)
    part = snippet[start:start + 240].replace("\x02", "").replace("\x03", "")
    return " ".join(part.split())


def _hit(agent: str, event: dict, snippet: str) -> dict:
    payload = event.get("payload")
    tool = payload.get("tool") if isinstance(payload, dict) else None
    return {
        "id": event.get("id"), "agent": agent, "created_at": event["created_at"], "kind": event.get("kind"),
        "tool": tool if isinstance(tool, str) else None, "model": event.get("model"),
        "trace_id": event.get("trace_id"), "text": _around_match(snippet), "failed": is_failure(event),
    }


def _reason(exc: Exception) -> str:
    """Why a file cannot be read, without its path."""
    return (exc.strerror or type(exc).__name__) if isinstance(exc, OSError) else str(exc)


# -- files ---------------------------------------------------------------------


def trace_agents(data_dir: Path) -> list[str]:
    """Every agent with a trace folder. ``_system`` is no agent, and the per-agent route refuses it too."""
    try:
        with os.scandir(Path(data_dir) / "trace") as entries:
            return sorted(e.name for e in entries if e.is_dir() and _safe_slug(e.name) == e.name != "_system")
    except FileNotFoundError:
        return []


def _list_hours(root: Path, agents: Iterable[str], f: Filters, last: str | None,
                unreadable: list[dict]) -> dict[str, dict[str, dict[str, Path]]]:
    """``{hour: {agent: {suffix: path}}}`` for the hours that can hold a hit. Opens no file."""
    hours: dict[str, dict[str, dict[str, Path]]] = {}
    for agent in agents:
        try:
            names = os.listdir(root / agent)
        except FileNotFoundError:
            continue
        except OSError as exc:
            unreadable.append({"agent": agent, "bucket": None, "source": "folder", "error": _reason(exc)})
            continue
        for name in names:
            m = _FILE_RE.fullmatch(name)
            if m and (last is None or m[1] <= last) and _bucket_overlaps(m[1], f.since, f.until):
                hours.setdefault(m[1], {}).setdefault(agent, {})[m[2]] = root / agent / name
    return hours


def _open_db(path: Path) -> sqlite3.Connection:
    uri = path.as_uri() + "?mode=ro"
    if not os.access(path, os.W_OK) and not Path(f"{path}-wal").exists():
        # A sealed bucket never changes. Without this, reading one leaves a -wal and a -shm file beside it.
        uri += "&immutable=1"
    conn = sqlite3.connect(uri, uri=True, timeout=1.0)
    conn.row_factory = sqlite3.Row
    return conn


def _open_text(path: Path):
    return open(path, encoding="utf-8", errors="replace")


# -- one agent, one hour -------------------------------------------------------


def _clean_strings(value):
    """*value* with every string in it made safe to encode as UTF-8.

    ``json.loads`` turns an escaped ``\\ud800`` in a stored line into a lone
    surrogate, and one raises ``UnicodeEncodeError`` when an answer is
    encoded -- so a single stored event would fail every page that reads
    it. Cleaning here, where both readers build an event, covers the
    whole event: its id (which is also looked up in SQLite), the
    payload's keys and values, and every other string it carries.
    """
    if isinstance(value, str):
        return value.encode("utf-8", "replace").decode("utf-8")
    if not isinstance(value, (dict, list)):
        return value
    # Walk with a stack, not recursion: json.loads and json.dumps accept
    # nesting far deeper than the call stack, and one such event must not
    # cost the whole scan that reads it. Collect the containers top-down,
    # then rebuild them bottom-up from the cleaned children.
    order: list = []
    stack = [value]
    while stack:
        node = stack.pop()
        order.append(node)
        if isinstance(node, dict):
            stack.extend(node.keys())
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    cleaned: dict[int, object] = {}
    for node in reversed(order):
        if isinstance(node, str):
            cleaned[id(node)] = node.encode("utf-8", "replace").decode("utf-8")
        elif isinstance(node, dict):
            cleaned[id(node)] = {cleaned[id(k)]: cleaned[id(v)] for k, v in node.items()}
        elif isinstance(node, list):
            cleaned[id(node)] = [cleaned[id(v)] for v in node]
        else:
            cleaned[id(node)] = node
    return cleaned[id(value)]


def _event(row: sqlite3.Row) -> dict:
    event = dict(row)
    try:
        event["payload"] = json.loads(event.get("payload") or "{}")
    except ValueError:
        event["payload"] = {}
    return _clean_strings(event)


def _parse_jsonl_event(line: str) -> dict:
    """The event of one JSONL line, as stored: its id is NOT cleaned.

    The readers dedupe on this raw id (see ``_Bucket._jsonl``): cleaning
    first would merge different raw ids that clean to the same string
    (``bad\\ud800`` and ``bad?``) into one repeat. :func:`_jsonl_event`
    is the cleaned form an answer may carry.
    """
    event = json.loads(line)
    try:
        event["created_at"] = float(event["created_at"])
    except OverflowError as exc:
        # An integer with hundreds of digits is a valid JSON number but
        # no time at all, and float() refuses it with OverflowError,
        # which the readers do not catch. Raise the ValueError they do
        # catch, so the line is counted as broken like any other
        # non-event and the rest of the file is still read.
        raise ValueError("not an event") from exc
    if not (math.isfinite(event["created_at"]) and type(event["id"]) is type(event["kind"]) is str):
        raise ValueError("not an event")
    return event


def _jsonl_event(line: str) -> dict:
    return _clean_strings(_parse_jsonl_event(line))


class _Bucket:
    """Reads one agent's files of one hour."""

    def __init__(self, agent: str, hour: str, files: dict[str, Path], f: Filters, matcher: _Matcher,
                 clock: _Clock, below: tuple, want: int):
        self.agent, self.hour, self.files, self.f = agent, hour, files, f
        self.matcher, self.clock, self.below, self.want = matcher, clock, below, want
        self.found = _Found()
        self._db_ids: set[str] | None = None  # ids the database scan read, once it has read them
        self._db_lookup_reported = False
        self._db_broken = False  # the scan itself failed: reported, and counted nothing

    def read(self) -> _Found:
        hits: list[tuple[tuple, dict]] = []
        db = None
        try:
            if ".db" in self.files:
                try:
                    db = _open_db(self.files[".db"])
                    db.set_progress_handler(self.clock.expired, 10_000)
                    hits += self._database(db)
                except sqlite3.Error as exc:
                    self.clock.check()  # interrupted by the clock, not broken
                    self._report("db", _reason(exc))
                    # Nothing was counted from this database, so its ids
                    # must not suppress the JSONL copies of its events.
                    self._db_ids = None
                    self._db_broken = True
            seen: set[str] = set()
            for suffix in (".jsonl", ".late.jsonl"):
                if suffix in self.files:
                    hits += self._jsonl(self.files[suffix], suffix[1:], seen, db)
        finally:
            if db is not None:
                db.close()
        self.found.hits = heapq.nlargest(self.want, hits, key=lambda h: h[0])
        return self.found

    def _report(self, source: str, error: str) -> None:
        self.found.unreadable.append({"agent": self.agent, "bucket": self.hour, "source": source, "error": error})

    def _matched(self, events: Iterable[dict]) -> list[tuple[tuple, dict]]:
        out = []
        for event, snippet in self.matcher.matches(events):
            key = _key(self.agent, event)
            if key < self.below:
                out.append((key, _hit(self.agent, event, snippet)))
        return heapq.nlargest(self.want, out, key=lambda h: h[0])

    def _database(self, db: sqlite3.Connection) -> list[tuple[tuple, dict]]:
        where, params = self.f.sql()
        indexed = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'trace_events_fts'").fetchone()
        rows = db.execute(f"SELECT t.* FROM trace_events t WHERE {where}"
                          + (" AND t.kind = 'error'" if indexed else ""), params)
        scanned: set[str] = set()

        def events() -> Iterator[dict]:
            for event in map(_event, self._checked(rows)):
                scanned.add(event["id"])
                yield event

        hits = self._matched(e for e in events() if self.f.wants(e))
        self._db_ids = scanned
        return hits + self._indexed(db, where, params) if indexed else hits

    def _indexed(self, db: sqlite3.Connection, where: str, params: list) -> list[tuple[tuple, dict]]:
        """The newest hits from the text index. Payloads are read one by one until there are enough."""
        rows = db.execute(
            "SELECT f.rowid AS f_row, t.rowid AS t_row, t.id, t.created_at FROM trace_events_fts f"
            # CROSS JOIN: the text index first, then its few matches, never the other way round
            f" CROSS JOIN trace_events t ON t.id = f.id WHERE trace_events_fts MATCH ? AND t.kind != 'error' AND {where}",
            [self.matcher.query, *params])
        keys = ((_key(self.agent, r), r["f_row"], r["t_row"]) for r in map(dict, self._checked(rows)))
        hits = []
        for key, f_row, t_row in sorted((k for k in keys if k[0] < self.below), reverse=True):
            self.clock.check()
            event = _event(db.execute("SELECT * FROM trace_events WHERE rowid = ?", (t_row,)).fetchone())
            if self._db_ids is not None:
                self._db_ids.add(event["id"])
            if not self.f.wants(event):
                continue
            snippet, = db.execute(f"SELECT {_snippet('trace_events_fts')} FROM trace_events_fts"
                                  " WHERE trace_events_fts MATCH ? AND rowid = ?",
                                  (self.matcher.query, f_row)).fetchone()
            hits.append((key, _hit(self.agent, event, snippet)))
            if len(hits) == self.want:
                break
        return hits

    def _checked(self, rows: Iterable) -> Iterator:
        for n, row in enumerate(rows):
            if n % _BATCH == 0:
                self.clock.check()
            yield row

    def _jsonl(self, path: Path, source: str, seen: set[str], db) -> list[tuple[tuple, dict]]:
        broken = 0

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
                    known = raw["id"] in seen
                    seen.add(raw["id"])
                    # An event is written twice when a caller sends its id again: the first one counts.
                    if not known and self.f.wants(event) and not self._in_db(db, raw["id"]):
                        yield event

        try:
            hits = self._matched(events())
        except OSError as exc:
            self._report(source, _reason(exc))
            return []
        if broken:
            self._report(source, f"{broken} line{'s' if broken > 1 else ''} could not be read")
        return hits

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
            return db.execute("SELECT 1 FROM trace_events WHERE id = ?", (event_id,)).fetchone() is not None
        except sqlite3.Error as exc:
            self.clock.check()
            if self._db_broken:
                return False  # reported already, and the scan counted nothing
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


# -- the walk ------------------------------------------------------------------


def search(data_dir: Path, agents: Iterable[str], f: Filters, *, limit: int, cursor: str | None = None,
           max_files: int | None = None, max_seconds: float | None = None) -> dict:
    """One page of hits over *agents*, newest first.

    ``complete`` is true when nothing is left to search. Otherwise ``stopped``
    says why the page ends (``page``, ``files`` or ``time``) and ``next_cursor``
    goes on from there; such a page can hold few hits or none.
    """
    max_files = MAX_FILES if max_files is None else max_files
    clock = _Clock(time.monotonic() + (MAX_SECONDS if max_seconds is None else max_seconds))
    start = Position.decode(cursor) if cursor else None
    with closing(_Matcher(f.q)) as matcher:
        unreadable: list[dict] = []
        hours = _list_hours(Path(data_dir).resolve() / "trace", agents, f, start.hour if start else None, unreadable)
        order = sorted(hours, reverse=True)
        hits: list[dict] = []
        opened, stopped, after = 0, None, None
        for n, hour in enumerate(order):
            at = start if start and start.hour == hour else Position(hour)
            if len(hits) == limit:
                stopped, after = "page", at
                break
            want = limit - len(hits)
            found: list[tuple[str, _Found]] = []
            for agent in sorted(a for a in hours[hour] if a >= at.agent):
                files = hours[hour][agent]
                clock.on = opened > 0
                if opened and opened + len(files) > max_files:
                    stopped = "files"
                elif clock.expired():
                    stopped = "time"
                else:
                    opened += len(files)
                    try:
                        found.append((agent, _Bucket(agent, hour, files, f, matcher, clock,
                                                     at.key_for(agent), want + 1).read()))
                        continue
                    except _OutOfTime:
                        stopped = "time"
                after = Position(hour, at.below, agent, at.agent_below if agent == at.agent else _NO_KEY)
                break
            if stopped and n > 0:
                after = at  # not the first hour: leave it whole for the next page, so it stays sorted
                break
            for _, one in found:
                unreadable += one.unreadable
            if stopped or at.agent:
                page, full = _one_by_one(found, want, at)
            else:
                page, full = _together(found, want, at)
            hits += page
            if full:
                stopped, after = "page", full
            if stopped:
                break
    hits.sort(key=lambda h: h["created_at"], reverse=True)
    return {"hits": hits, "complete": after is None, "stopped": stopped,
            "next_cursor": after.encode() if after else None, "unreadable": unreadable}


def _together(found: list[tuple[str, _Found]], want: int, at: Position) -> tuple[list[dict], Position | None]:
    """An hour of all agents in one order, and where to go on when the page ends in it."""
    merged = sorted((h for _, one in found for h in one.hits), key=lambda h: h[0], reverse=True)
    page = [hit for _, hit in merged[:want]]
    return page, Position(at.hour, merged[want - 1][0]) if len(merged) > want else None


def _one_by_one(found: list[tuple[str, _Found]], want: int, at: Position) -> tuple[list[dict], Position | None]:
    """An hour that is too much for one request: agent after agent."""
    page: list[dict] = []
    for agent, one in found:
        room = want - len(page)
        page += [hit for _, hit in one.hits[:room]]
        if len(one.hits) > room:
            below = one.hits[room - 1][0] if room else at.key_for(agent)
            return page, Position(at.hour, at.below, agent, below)
    return page, None
