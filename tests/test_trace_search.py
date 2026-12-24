"""``GET /api/trace/search`` (#5005): who sees what, paging, limits, files that cannot be read."""
from __future__ import annotations

import json
import random
import sqlite3
import threading
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.trace_store import (
    TRACE_SCHEMA,
    TraceStoreRegistry,
    _build_envelope,
    _envelope_to_row,
    _render_fts_text,
)

T0 = datetime(2026, 11, 3, 10, tzinfo=timezone.utc).timestamp()
HOUR = 3600
WRITE = {"target": "github_pr", "action": "needle", "repo": "", "url": "", "diff_sha256": "",
         "confirmed_by": "user", "action_id": "a1", "latency_ms": 0, "state": "executed"}


def _bucket(at: float) -> str:
    return datetime.fromtimestamp(at, tz=timezone.utc).strftime("%Y-%m-%dT%H")


def _event(event_id: str, at: float, kind: str = "message_in", agent: str = "x", **fields) -> dict:
    fields.setdefault("payload", {"text": f"needle {event_id}"})
    return _build_envelope(agent, kind, {"id": event_id, "created_at": at, **fields})


def _write_db(root, agent: str, events: list[dict], *, index: bool = True):
    """Bucket files written directly: the store would seal and evict while a test fills old hours."""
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
                         password=f"{name}-pass-123")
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
    callers["alice_tok"] = http(headers={
        "Authorization": f"Bearer {app.state.auth.mint_agent_local_token('alice-agent')}"})
    callers["host"] = http(headers={"Authorization": f"Bearer {app.state.auth.get_local_token()}"})
    callers["anon"] = http()
    yield app, callers, ids
    for c in callers.values():
        await c.aclose()


async def _search(caller, q: str = "needle", **params) -> dict:
    r = await caller.get("/api/trace/search", params={"q": q, **params})
    assert r.status_code == 200, r.text
    return r.json()


async def _all_pages(caller, **params) -> tuple[list[dict], list[dict]]:
    pages, cursor = [], None
    while True:
        page = await _search(caller, **params, **({"cursor": cursor} if cursor else {}))
        pages.append(page)
        cursor = page["next_cursor"]
        assert (cursor is None) == page["complete"]
        if cursor is None:
            return [h for p in pages for h in p["hits"]], pages
        assert len(pages) < 2000, "the cursor does not move"


def _ids(hits) -> list[str]:
    return [h["id"] for h in hits]


# ------------------------------------------------------------ who may see what

@pytest.mark.asyncio
async def test_each_person_finds_their_own_agent_only(world):
    app, callers, _ = world
    root = app.state.data_dir
    for name in ("alice", "bob"):
        _write_db(root, f"{name}-agent", [_event(name, T0)])
        (root / "trace" / f"{name}-agent" / f"{_bucket(T0 - HOUR)}.db").write_bytes(b"not a database" * 99)
    _write_db(root, "taos-governance", [_event("gov", T0)])

    for who in ("alice", "alice_tok"):
        r = await callers[who].get("/api/trace/search", params={"q": "needle"})
        assert _ids(r.json()["hits"]) == ["alice"], who
        # not in the hits, not among the broken files, nowhere
        assert "bob" not in r.text and "taos-governance" not in r.text, who
        assert (await callers[who].get("/api/trace/search",
                                       params={"q": "needle", "agent": "bob-agent"})).status_code == 403
    for who in ("admin", "host"):
        assert set(_ids((await _search(callers[who]))["hits"])) == {"alice", "bob", "gov"}, who
    assert _ids((await _search(callers["admin"], agent="bob-agent"))["hits"]) == ["bob"]
    assert (await callers["anon"].get("/api/trace/search", params={"q": "needle"})).status_code == 401


@pytest.mark.asyncio
async def test_audit_rows_only_reach_the_person_they_belong_to(world):
    app, callers, ids = world
    rows = [_event(f"{who}-row", T0 + n, "local_fix", payload={"tool": "needle", "target": "qmd", "undo": "none",
                                                               "user_id": ids[who]})
            for n, who in enumerate(("alice", "bob", "admin"))]
    _write_db(app.state.data_dir, "bob-agent", rows)
    _write_jsonl(app.state.data_dir, "bob-agent", [
        _event("alice-late", T0 + 9, "external_write", payload={**WRITE, "tool": "needle", "user_id": ids["alice"]})])

    r = await callers["bob"].get("/api/trace/search", params={"q": "needle", "limit": 1})
    assert _ids(r.json()["hits"]) == ["bob-row"]
    # the hidden newer rows do not show as "there is more" either
    assert r.json()["complete"] is True and r.json()["next_cursor"] is None and "alice" not in r.text
    assert _ids((await _search(callers["admin"]))["hits"]) == ["admin-row"]
    assert (await _search(callers["admin"], kind="external_write"))["hits"] == []


# -------------------------------------------------------------------- the hits

@pytest.mark.asyncio
async def test_a_hit_is_short_and_says_whether_it_failed(world):
    app, callers, _ = world
    long = "before " * 200 + "needle " + "after " * 200
    _write_db(app.state.data_dir, "x", [
        _event("ok", T0 + 4, "tool_result", payload={"tool": "grep", "result": long, "success": True}),
        _event("tool", T0 + 3, "tool_result", trace_id="t1", payload={"tool": "grep", "result": long,
                                                                      "success": False}),
        _event("llm", T0 + 2, "llm_call", model="m1", error="needle", payload={"status": "failure"}),
        _event("llm-ok", T0 + 1, "llm_call", payload={"status": "success", "text": "needle"}),
        # as bridge_session.py writes it: the words are in payload.message, which the text index does not hold
        _event("err", T0, "error", payload={"stage": "openclaw", "message": "the needle broke"}),
        _event("blob", T0 - 1, "message_in", payload={"text": "a" * 5000 + " needle " + "b" * 5000}),
    ])
    hits = {h["id"]: h for h in (await _search(callers["admin"]))["hits"]}
    assert {i for i, h in hits.items() if h["failed"]} == {"tool", "llm", "err"}
    assert set(hits["tool"]) == {"id", "agent", "created_at", "kind", "tool", "model", "trace_id", "text", "failed"}
    assert (hits["tool"]["agent"], hits["tool"]["tool"], hits["tool"]["trace_id"]) == ("x", "grep", "t1")
    assert hits["llm"]["model"] == "m1"
    assert all("needle" in h["text"] and len(h["text"]) <= 240 for h in hits.values())
    assert _ids((await _search(callers["admin"], errors_only=True))["hits"]) == ["tool", "llm", "err"]
    assert _ids((await _search(callers["admin"], errors_only=True, kind="llm_call"))["hits"]) == ["llm"]


@pytest.mark.asyncio
async def test_time_limits_hold_inside_a_bucket(world):
    app, callers, _ = world
    _write_db(app.state.data_dir, "x", [_event(str(n), T0 + n * 60) for n in range(-3, 4)])
    found = await _search(callers["admin"], since=T0 - 60, until=T0 + 60)
    assert _ids(found["hits"]) == ["1", "0", "-1"]


QUERIES = [
    ('"needle', True), ('needle"', True), ("needle *", True), ("need*", False), ("needle OR nothing", False),
    ("text:needle", False), ("NOT needle", False), ("NEAR(needle haystack)", False), ("-needle", True),
    ("NEEDLE haystack", True), ("needle\x00haystack", True), ("*", False), ('""', False),
    ("naive C++ /tmp/a.txt", True), ("a " * 249, True), ("q " * 249, False),
]


@pytest.mark.asyncio
async def test_q_is_plain_text_in_every_place_events_are_kept(world):
    app, callers, _ = world
    root = app.state.data_dir
    payload = {"text": "a needle in the haystack, na\u00efve C++ in /tmp/a.txt"}
    _write_db(root, "x", [_event("db", T0, payload=payload), _event("err", T0, "error", payload={
        "message": payload["text"]})])
    _write_db(root, "old", [_event("old", T0, payload=payload)], index=False)
    _write_jsonl(root, "x", [_event("line", T0, payload=payload)])
    for q, found in QUERIES:
        answer = await _search(callers["admin"], q)
        assert set(_ids(answer["hits"])) == ({"db", "err", "old", "line"} if found else set()), q
        assert answer["unreadable"] == [], q


REFUSED = [
    {"q": ""}, {"q": "  "}, {"q": "\x00"}, {"kind": "nope"}, {"agent": "../x"}, {"cursor": "nope"},
    {"cursor": "WzFd"}, {"cursor": "[" * 900}, {"since": "nan"}, {"until": "inf"}, {"limit": 0}, {"limit": 201},
]


@pytest.mark.asyncio
async def test_a_question_that_cannot_be_answered_is_refused(world):
    for params in REFUSED:
        r = await world[1]["admin"].get("/api/trace/search", params={"q": "needle", **params})
        assert r.status_code in (400, 422), (params, r.text)


# --------------------------------------------------- files that are not usual

@pytest.mark.asyncio
async def test_a_sealed_bucket_is_searched_and_left_as_it_was(world):
    app, callers, _ = world
    path, = _write_db(app.state.data_dir, "x", [_event("a", T0)])
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
    db.close()
    path.chmod(0o400)
    answer = await _search(callers["admin"])
    assert _ids(answer["hits"]) == ["a"] and answer["unreadable"] == []
    assert [p.name for p in path.parent.iterdir()] == [path.name]


@pytest.mark.asyncio
async def test_a_bucket_that_the_store_is_writing_is_searched(world):
    app, callers, _ = world
    registry = TraceStoreRegistry(app.state.data_dir)
    try:
        await (await registry.get("x")).record("message_in", id="now", payload={"text": "needle"})
        assert _ids((await _search(callers["admin"]))["hits"]) == ["now"]
    finally:
        await registry.close_all()


@pytest.mark.asyncio
async def test_what_cannot_be_read_is_reported_and_the_rest_is_found(world):
    app, callers, _ = world
    root = app.state.data_dir
    broken, = _write_db(root, "x", [_event("lost", T0)])
    broken.write_bytes(b"not a database" * 99)
    _write_db(root, "x", [_event("older", T0 - HOUR)])
    _write_jsonl(root, "x", [_event("line", T0), "{torn", "[]", '{"id": "n", "kind": "error", "created_at": NaN}'])
    answer = await _search(callers["admin"])
    assert _ids(answer["hits"]) == ["line", "older"] and answer["complete"] is True
    assert [(u["agent"], u["bucket"], u["source"]) for u in answer["unreadable"]] == [
        ("x", _bucket(T0), "db"), ("x", _bucket(T0), "jsonl")]
    assert answer["unreadable"][1]["error"] == "3 lines could not be read"
    assert str(root) not in json.dumps(answer)


@pytest.mark.asyncio
async def test_an_event_kept_twice_is_found_once(world):
    app, callers, _ = world
    root = app.state.data_dir
    _write_db(root, "x", [_event("a", T0 + 9)])
    _write_jsonl(root, "x", [_event("a", T0 + 8), _event("b", T0 + 7), _event("b", T0 + 6)])
    _write_jsonl(root, "x", [_event("a", T0 + 5), _event("b", T0 + 4), _event("c", T0 + 3)], ".late.jsonl")
    for limit in (1, 50):
        assert _ids((await _all_pages(callers["admin"], limit=limit))[0]) == ["a", "b", "c"]


# ----------------------------------------------------------- pages and limits

def _many(root, seed: int) -> list[dict]:
    """Events of four agents over six hours in all three kinds of file, many with the same time."""
    rnd, events = random.Random(seed), []
    for agent in ("a1", "a2", "a3", "a4"):
        for hour in range(6):
            mine = [_event(f"{agent}-{hour}-{n}", T0 - hour * HOUR + rnd.choice((0, 1, 2, 3.5)), agent=agent)
                    for n in range(rnd.randint(0, 6))]
            events += mine
            if hour == 0 and len(mine) > 2:
                _write_jsonl(root, agent, mine[:1])
                _write_jsonl(root, agent, mine[1:2], ".late.jsonl")
                mine = mine[2:]
            if mine:
                _write_db(root, agent, mine)
    return events


@pytest.mark.asyncio
@pytest.mark.parametrize("max_files", [1, 5, 13, 200])
async def test_pages_that_end_inside_a_bucket_lose_and_repeat_nothing(world, monkeypatch, max_files):
    app, callers, _ = world
    events = _many(app.state.data_dir, seed=max_files)
    monkeypatch.setattr("tinyagentos.trace_search.MAX_FILES", max_files)
    for limit in (1, 3, 7, 200):
        hits, pages = await _all_pages(callers["admin"], limit=limit)
        assert sorted(_ids(hits)) == sorted(e["id"] for e in events), limit
        assert all(len(p["hits"]) <= limit for p in pages)
        # an hour here has at most 12 files: with 13 per request it is left whole for the next page, so the
        # order holds over all pages; with fewer it is read agent by agent, and each page is sorted
        for page in [hits] if max_files >= 13 else [p["hits"] for p in pages]:
            times = [h["created_at"] for h in page]
            assert times == sorted(times, reverse=True)


@pytest.mark.asyncio
async def test_500_buckets_are_read_newest_first_within_the_limit(world, monkeypatch):
    from tinyagentos import trace_search

    app, callers, _ = world
    _write_db(app.state.data_dir, "x", [
        _event(str(n), T0 - n * HOUR, payload={"text": "needle" if n % 100 == 0 else "hay"}) for n in range(500)])
    opened, real = [], trace_search._open_db
    monkeypatch.setattr(trace_search, "_open_db", lambda path: opened.append(path.stem) or real(path))
    monkeypatch.setattr(trace_search, "MAX_SECONDS", 60)

    one = await _search(callers["admin"], limit=1)
    assert _ids(one["hits"]) == ["0"] and one["stopped"] == "page" and opened == [_bucket(T0)]
    opened.clear()
    first = await _search(callers["admin"])
    assert _ids(first["hits"]) == ["0", "100"]
    assert (first["complete"], first["stopped"], len(opened)) == (False, "files", trace_search.MAX_FILES)
    assert opened == [_bucket(T0 - n * HOUR) for n in range(trace_search.MAX_FILES)]
    opened.clear()
    hits, pages = await _all_pages(callers["admin"])
    assert _ids(hits) == ["0", "100", "200", "300", "400"]
    assert len(pages) == 3 and len(opened) == len(set(opened)) == 500


@pytest.mark.asyncio
async def test_a_request_without_time_left_still_gets_further(world, monkeypatch):
    app, callers, _ = world
    events = _many(app.state.data_dir, seed=5)
    monkeypatch.setattr("tinyagentos.trace_search.MAX_SECONDS", 0)
    hits, pages = await _all_pages(callers["admin"])
    assert sorted(_ids(hits)) == sorted(e["id"] for e in events)
    assert {p["stopped"] for p in pages[:-1]} == {"time"}


@pytest.mark.asyncio
async def test_the_search_runs_beside_the_event_loop(world, monkeypatch):
    from tinyagentos.routes import trace

    app, callers, _ = world
    _write_db(app.state.data_dir, "x", [_event("a", T0)])
    threads, real = [], trace.search
    monkeypatch.setattr(trace, "search", lambda *a, **k: threads.append(threading.current_thread()) or real(*a, **k))
    assert _ids((await _search(callers["admin"]))["hits"]) == ["a"]
    assert threads and threads[0] is not threading.main_thread()
