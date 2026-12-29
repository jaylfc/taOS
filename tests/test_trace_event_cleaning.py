"""Lone surrogates and impossible timestamps, cleaned where events are read.

``json.loads`` turns an escaped ``\\ud800`` in a stored line into a lone
surrogate. Before this, only the failure *text* was cleaned (in
``_failure_text``), so the same character in a tool name or an event id
still raised ``UnicodeEncodeError`` when the answer was encoded -- and,
with a database for the same hour, when the id was looked up in SQLite.
The cleaning now happens in ``_event`` and ``_jsonl_event``
(``tinyagentos/trace_search.py``), where both ``GET /api/trace/failures``
and ``GET /api/trace/search`` read an event, and it covers every string
of the event, payload keys and values included.

A JSONL ``created_at`` with hundreds of digits is a valid JSON number
but no time: ``float()`` raises ``OverflowError`` there, which neither
reader caught, so one such line failed the whole page. ``_jsonl_event``
now raises its ``ValueError("not an event")`` for it instead, so both
readers count the line as broken and go on.

Jay's review on PR #5112 (2026-12-28, 6528192543) and his comment
8147161530 asked for these tests, through both routes, failing first.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.trace_store import (
    TRACE_SCHEMA,
    _build_envelope,
    _envelope_to_row,
    _render_fts_text,
)

T0 = datetime(2026, 11, 3, 10, tzinfo=timezone.utc).timestamp()


def _bucket(at: float) -> str:
    return datetime.fromtimestamp(at, tz=timezone.utc).strftime("%Y-%m-%dT%H")


def _event(event_id: str, at: float, kind: str, agent: str = "x", **fields) -> dict:
    return _build_envelope(agent, kind, {"id": event_id, "created_at": at, **fields})


def _err(event_id: str, at: float, message: str, agent: str = "x") -> dict:
    return _event(event_id, at, "error", agent, payload={"stage": "openclaw", "message": message})


def _tool_fail(event_id: str, at: float, tool: str, result: str, agent: str = "x") -> dict:
    return _event(event_id, at, "tool_result", agent,
                  payload={"tool": tool, "success": False, "result": result})


def _msg(event_id: str, at: float, payload: dict, agent: str = "x") -> dict:
    return _event(event_id, at, "message_in", agent, payload=payload)


def _huge_line(kind: str, payload: str) -> str:
    """A raw JSONL line whose created_at has 401 digits: float() refuses it."""
    return ('{"id": "huge", "kind": "%s", "created_at": %s, "payload": %s}'
            % (kind, "1" * 401, payload))


def _write_db(root, agent: str, events: list[dict], *, index: bool = True):
    folder = root / "trace" / agent
    folder.mkdir(parents=True, exist_ok=True)
    paths = set()
    for bucket in {_bucket(e["created_at"]) for e in events}:
        path = folder / f"{bucket}.db"
        paths.add(path)
        with sqlite3.connect(path) as db:
            db.executescript(TRACE_SCHEMA if index else TRACE_SCHEMA.split("CREATE VIRTUAL")[0])
            for e in (e for e in events if _bucket(e["created_at"]) == bucket):
                db.execute(f"INSERT INTO trace_events VALUES ({', '.join('?' * 17)})", _envelope_to_row(e))
                if index:
                    db.execute("INSERT INTO trace_events_fts VALUES (?, ?)", (e["id"], _render_fts_text(e)))
        db.close()
    return sorted(paths)


def _write_jsonl(root, agent: str, events: list, suffix: str = ".jsonl"):
    folder = root / "trace" / agent
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{_bucket(T0)}{suffix}"
    path.write_text("".join((e if isinstance(e, str) else json.dumps(e)) + "\n" for e in events))
    return path


def _member(app, name: str) -> str:
    auth = app.state.auth
    code = auth.add_user_invite(name, invited_by_username="admin")
    auth.complete_invite(username=name, invite_code=code, full_name=name, email=f"{name}@t.local",
                         password="pw-" + name + "-12345")
    return auth.find_user(name)["id"]


@pytest_asyncio.fixture
async def world(client):
    """alice and bob own one agent each; every caller has a client."""
    app = client._transport.app
    ids = {"admin": app.state.auth.find_user("admin")["id"], "alice": _member(app, "alice"),
           "bob": _member(app, "bob")}
    registry = app.state.agent_registry
    if registry._db is None:
        await registry.init()
    for name in ("alice", "bob"):
        rec = await registry.register(framework="openclaw", display_name=f"{name}-agent",
                                      handle=f"{name}-agent", user_id=ids[name])
        app.state.config.agents.append({"name": f"{name}-agent", "framework": "openclaw",
                                        "registry_canonical_id": rec["canonical_id"]})
    app.state._startup_complete = True

    def http(**kw):
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           event_hooks=csrf_event_hooks(), **kw)

    callers = {who: http(cookies={"taos_session": app.state.auth.create_session(user_id=uid, long_lived=True)})
               for who, uid in ids.items()}
    callers["anon"] = http()
    yield app, callers, ids
    for c in callers.values():
        await c.aclose()


async def _failures(caller, **params) -> dict:
    r = await caller.get("/api/trace/failures", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def _search(caller, q: str = "needle", **params) -> dict:
    r = await caller.get("/api/trace/search", params={"q": q, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _encodable(answer: dict) -> None:
    """The whole answer encodes as UTF-8 and holds no lone surrogate."""
    json.dumps(answer, ensure_ascii=False).encode("utf-8")
    assert "\ud800" not in json.dumps(answer, ensure_ascii=False)


# -- the failures route -------------------------------------------------------


@pytest.mark.asyncio
async def test_surrogate_in_tool_name_does_not_take_down_the_failures_route(world):
    app, callers, _ = world
    _write_jsonl(app.state.data_dir, "x", [
        _tool_fail("t1", T0, "web\ud800", "kaboom in the web"),
        _err("good", T0 + 1, "disk full"),
    ])
    answer = await _failures(callers["admin"])
    by_text = {g["text"]: g for g in answer["groups"]}
    assert by_text["kaboom in the web"]["tool"] == "web?"
    assert "disk full" in by_text
    _encodable(answer)


@pytest.mark.asyncio
async def test_surrogate_in_event_id_does_not_take_down_the_failures_route(world):
    app, callers, _ = world
    _write_jsonl(app.state.data_dir, "x", [
        _err("bad\ud800", T0, "id boom"),
        _err("good", T0 + 1, "disk full"),
    ])
    answer = await _failures(callers["admin"])
    texts = {g["text"] for g in answer["groups"]}
    assert {"id boom", "disk full"} <= texts
    _encodable(answer)


@pytest.mark.asyncio
async def test_surrogate_in_event_id_with_a_database_for_the_same_hour(world):
    """The id is looked up in the hour's database; the lookup itself must
    not raise, and the JSONL failure must still be shown next to the
    database's own failure."""
    app, callers, _ = world
    root = app.state.data_dir
    _write_db(root, "x", [_err("indb", T0, "db failure")])
    _write_jsonl(root, "x", [_err("bad\ud800", T0 + 2, "id boom")])
    answer = await _failures(callers["admin"])
    texts = {g["text"] for g in answer["groups"]}
    assert {"db failure", "id boom"} <= texts
    _encodable(answer)


@pytest.mark.asyncio
async def test_huge_timestamp_line_is_skipped_by_the_failures_route(world):
    app, callers, _ = world
    _write_jsonl(app.state.data_dir, "x", [
        _huge_line("error", '{"stage": "openclaw", "message": "needle huge"}'),
        _err("good", T0, "disk full"),
    ])
    answer = await _failures(callers["admin"])
    assert {g["text"] for g in answer["groups"]} == {"disk full"}
    assert any("1 line could not be read" in u["error"] for u in answer["unreadable"])


# -- the search route ---------------------------------------------------------


@pytest.mark.asyncio
async def test_surrogate_in_tool_name_does_not_take_down_the_search_route(world):
    app, callers, _ = world
    _write_jsonl(app.state.data_dir, "x", [
        _msg("e1", T0, {"text": "needle one", "tool": "web\ud800"}),
        _msg("e2", T0 + 1, {"text": "needle two", "tool": "grep"}),
    ])
    answer = await _search(callers["admin"])
    hits = {h["id"]: h for h in answer["hits"]}
    assert hits["e1"]["tool"] == "web?"
    assert hits["e2"]["tool"] == "grep"
    _encodable(answer)


@pytest.mark.asyncio
async def test_surrogate_in_event_id_does_not_take_down_the_search_route(world):
    app, callers, _ = world
    _write_jsonl(app.state.data_dir, "x", [
        _msg("bad\ud800", T0, {"text": "needle one"}),
        _msg("good", T0 + 1, {"text": "needle two"}),
    ])
    answer = await _search(callers["admin"])
    assert {h["id"] for h in answer["hits"]} == {"bad?", "good"}
    _encodable(answer)


@pytest.mark.asyncio
async def test_surrogate_in_text_does_not_take_down_the_search_route(world):
    app, callers, _ = world
    _write_jsonl(app.state.data_dir, "x", [
        _msg("e1", T0, {"text": "needle boom \ud800 burst"}),
        _msg("e2", T0 + 1, {"text": "needle calm"}),
    ])
    answer = await _search(callers["admin"])
    assert {h["id"] for h in answer["hits"]} == {"e1", "e2"}
    _encodable(answer)


@pytest.mark.asyncio
async def test_huge_timestamp_line_is_skipped_by_the_search_route(world):
    app, callers, _ = world
    _write_jsonl(app.state.data_dir, "x", [
        _huge_line("message_in", '{"text": "needle huge"}'),
        _msg("good", T0, {"text": "needle calm"}),
    ])
    answer = await _search(callers["admin"])
    assert [h["id"] for h in answer["hits"]] == ["good"]
    assert any("1 line could not be read" in u["error"] for u in answer["unreadable"])


# ---------------------------------------------------------------------------
# Jay's round on PR #5112 (2026-12-28, comment 8155524968): the four
# CodeRabbit findings on da63d476e, each with a test that fails first.
# ---------------------------------------------------------------------------


def test_position_decode_rejects_a_huge_integer_key_as_bad_search():
    """A cursor key of 10**400 makes math.isfinite raise OverflowError,
    which Position.decode did not catch, so the routes answered 500
    instead of rejecting the cursor as a BadSearch."""
    import base64

    from tinyagentos.trace_search import BadSearch, Position

    payload = json.dumps(["2026-11-03T10", [10**400, "x", "y"], "", None]).encode()
    cursor = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    with pytest.raises(BadSearch):
        Position.decode(cursor)


def test_clean_strings_walks_deeply_nested_values_without_recursion():
    """json.loads and json.dumps handle 2000 nested lists; the recursive
    _clean_strings raised RecursionError, costing a whole database scan."""
    from tinyagentos.trace_search import _clean_strings, _jsonl_event

    nested: list = []
    current = nested
    for _ in range(2000):
        child: list = []
        current.append(child)
        current = child
    current.append("bad\ud800")
    cleaned = _clean_strings(nested)
    node, depth = cleaned, 0
    while isinstance(node, list) and node and isinstance(node[0], list):
        node, depth = node[0], depth + 1
    assert depth == 2000 and node == ["bad?"]
    json.dumps(cleaned).encode("utf-8")
    line = json.dumps({"id": "deep", "kind": "message_in", "created_at": T0,
                       "payload": {"nested": nested}})
    event = _jsonl_event(line)
    json.dumps(event).encode("utf-8")


@pytest.mark.asyncio
async def test_raw_ids_cleaning_to_the_same_string_do_not_dedupe_failures(world):
    """``bad\\ud800`` and ``bad?`` are different raw ids; cleaning made
    them the same key, so the second event was dropped as a repeat."""
    app, callers, _ = world
    _write_jsonl(app.state.data_dir, "x", [
        _event("bad\ud800", T0, "tool_result",
               payload={"tool": "grep", "success": True, "result": "ok"}),
        _err("bad?", T0 + 1, "disk full"),
    ])
    answer = await _failures(callers["admin"])
    assert "disk full" in {g["text"] for g in answer["groups"]}
    _encodable(answer)


@pytest.mark.asyncio
async def test_raw_ids_cleaning_to_the_same_string_do_not_dedupe_search(world):
    app, callers, _ = world
    _write_jsonl(app.state.data_dir, "x", [
        _msg("bad\ud800", T0, {"text": "needle one"}),
        _msg("bad?", T0 + 1, {"text": "needle two"}),
    ])
    answer = await _search(callers["admin"])
    assert len(answer["hits"]) == 2
    assert {h["id"] for h in answer["hits"]} == {"bad?"}
    _encodable(answer)


class _LookupBroken:
    """A database whose scan works but whose id lookup raises, as with a
    damaged primary-key index."""

    def __init__(self, real):
        self._real = real

    def execute(self, sql, params=()):
        if "SELECT 1 FROM trace_events WHERE id" in sql:
            raise sqlite3.DatabaseError("database disk image is malformed")
        return self._real.execute(sql, params)

    def set_progress_handler(self, *args):
        return self._real.set_progress_handler(*args)

    def close(self):
        return self._real.close()


@pytest.mark.asyncio
async def test_failed_id_lookup_reports_db_and_counts_no_copy_twice_failures(world, monkeypatch):
    """The scan already counted the database copy; a failed lookup must
    not let the JSONL copy count again, must name the database
    unreadable, and must still count a JSONL-only event (the scan of the
    same database proves it is not in there)."""
    from tinyagentos import trace_failures as tf

    real_open = tf._open_db
    monkeypatch.setattr(tf, "_open_db", lambda path: _LookupBroken(real_open(path)))
    app, callers, _ = world
    root = app.state.data_dir
    _write_db(root, "x", [_err("dup", T0, "disk full")])
    _write_jsonl(root, "x", [
        _err("dup", T0, "disk full"),
        _err("solo", T0 + 1, "solo failure"),
    ])
    answer = await _failures(callers["admin"])
    by_text = {g["text"]: g for g in answer["groups"]}
    assert by_text["disk full"]["count"] == 1
    assert by_text["solo failure"]["count"] == 1
    assert any(u["source"] == "db" for u in answer["unreadable"])


@pytest.mark.asyncio
async def test_failed_id_lookup_reports_db_and_counts_no_copy_twice_search(world, monkeypatch):
    from tinyagentos import trace_search as ts

    real_open = ts._open_db
    monkeypatch.setattr(ts, "_open_db", lambda path: _LookupBroken(real_open(path)))
    app, callers, _ = world
    root = app.state.data_dir
    _write_db(root, "x", [_err("dup", T0, "needle db failure")])
    _write_jsonl(root, "x", [
        _err("dup", T0, "needle db failure"),
        _msg("solo", T0 + 1, {"text": "needle solo"}),
    ])
    answer = await _search(callers["admin"])
    assert sorted(h["id"] for h in answer["hits"]) == ["dup", "solo"]
    assert any(u["source"] == "db" for u in answer["unreadable"])
