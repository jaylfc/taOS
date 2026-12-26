"""``GET /api/trace/failures`` (#5005 part 2): the same failure, once.

Failures are grouped by kind, tool and a cleaned text (numbers, ids, paths,
times and addresses replaced by placeholders), over every agent the caller
may read, with the same scan limits and honesty rules as the search.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from taos_test_csrf import csrf_event_hooks
from tinyagentos.trace_failures import clean_text
from tinyagentos.trace_store import (
    TRACE_SCHEMA,
    _build_envelope,
    _envelope_to_row,
    _render_fts_text,
)

T0 = datetime(2026, 11, 3, 10, tzinfo=timezone.utc).timestamp()
HOUR = 3600


def _bucket(at: float) -> str:
    return datetime.fromtimestamp(at, tz=timezone.utc).strftime("%Y-%m-%dT%H")


def _event(event_id: str, at: float, kind: str, agent: str = "x", **fields) -> dict:
    return _build_envelope(agent, kind, {"id": event_id, "created_at": at, **fields})


def _err(event_id: str, at: float, message: str, agent: str = "x") -> dict:
    return _event(event_id, at, "error", agent, payload={"stage": "openclaw", "message": message})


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


async def _all_pages(caller, **params) -> list[dict]:
    """Every page, merged by hand the way the CLI merges: no failure counted twice."""
    groups: dict[tuple, dict] = {}
    cursor = None
    for _ in range(2000):
        page = await _failures(caller, **params, **({"cursor": cursor} if cursor else {}))
        assert (page["next_cursor"] is None) == page["complete"]
        for g in page["groups"]:
            key = (g["kind"], g["tool"], g["text"])
            if key in groups:
                m = groups[key]
                m["count"] += g["count"]
                m["agents"] = sorted(set(m["agents"]) | set(g["agents"]))
                m["first_seen"] = min(m["first_seen"], g["first_seen"])
                m["last_seen"] = max(m["last_seen"], g["last_seen"])
                m["examples"] = (m["examples"] + [e for e in g["examples"] if e not in m["examples"]])[:3]
            else:
                groups[key] = dict(g)
        cursor = page["next_cursor"]
        if cursor is None:
            return sorted(groups.values(), key=lambda g: -g["count"])
    raise AssertionError("the cursor does not move")


# ------------------------------------------------------------------ cleaning

@pytest.mark.parametrize("raw,want", [
    ("connect to 10.0.0.5:8080 timed out after 3000 ms", "connect to <addr> timed out after <n> ms"),
    ("connect to 192.168.1.20:9000 timed out after 12 ms", "connect to <addr> timed out after <n> ms"),
    ("connect to 10.0.0.3:80 timed out", "connect to <addr> timed out"),
    ("open /home/ann/notes.txt failed", "open <path> failed"),
    ("open /var/log/taos/agent.log failed", "open <path> failed"),
    ("job 5f0c1d2e-9a4b-4c8d-8e7f-0123456789ab died", "job <id> died"),
    ("job 0123456789abcdef0123456789abcdef died", "job <id> died"),
    ("at 2026-11-03T10:20:30Z nothing worked", "at <time> nothing worked"),
    ("at 10:20:30 nothing worked", "at <time> nothing worked"),
    ("on 2026-11-03 nothing worked", "on <time> nothing worked"),
    ("mail to ann@example.com bounced", "mail to <addr> bounced"),
    ("GET https://api.example.com/v1/models 502", "GET <addr> <n>"),
    ("plain words stay", "plain words stay"),
])
def test_clean_text_replaces_only_the_varying_parts(raw, want):
    assert clean_text(raw) == want


# ------------------------------------------------------------------ grouping

@pytest.mark.asyncio
async def test_the_same_failure_is_one_group(world):
    app, callers, _ = world
    root = app.state.data_dir
    _write_db(root, "alice-agent", [
        _err("a1", T0, "connect to 10.0.0.5:8080 timed out after 3000 ms", "alice-agent"),
        _err("a2", T0 + 60, "connect to 192.168.1.20:9000 timed out after 12 ms", "alice-agent"),
        _err("a3", T0 + 120, "disk full", "alice-agent"),
    ])
    _write_db(root, "bob-agent", [
        _err("b1", T0 + 30, "connect to 172.16.0.9:8080 timed out after 999 ms", "bob-agent"),
    ])
    answer = await _failures(callers["admin"])
    assert answer["complete"] is True and answer["unreadable"] == []
    groups = {(g["kind"], g["text"]): g for g in answer["groups"]}
    g = groups[("error", "connect to <addr> timed out after <n> ms")]
    assert g["count"] == 3
    assert g["agents"] == ["alice-agent", "bob-agent"]
    assert g["first_seen"] == T0 and g["last_seen"] == T0 + 60
    assert sorted(g["examples"]) == ["a1", "a2", "b1"] or len(g["examples"]) == 3
    assert groups[("error", "disk full")]["count"] == 1
    # biggest first
    assert answer["groups"][0]["count"] == 3


@pytest.mark.asyncio
async def test_all_three_failure_kinds_and_no_others(world):
    app, callers, _ = world
    _write_db(app.state.data_dir, "x", [
        _err("err", T0, "it broke"),
        _event("tool-bad", T0 + 1, "tool_result",
               payload={"tool": "grep", "result": "grep: /tmp/a.txt: No such file", "success": False}),
        _event("tool-bad2", T0 + 2, "tool_result",
               payload={"tool": "grep", "result": "grep: /var/b.txt: No such file", "success": False}),
        _event("llm-bad", T0 + 3, "llm_call", error="HTTP 502", payload={"status": "failure"}),
        _event("tool-ok", T0 + 4, "tool_result", payload={"tool": "grep", "result": "found", "success": True}),
        _event("llm-ok", T0 + 5, "llm_call", payload={"status": "success"}),
        _event("msg", T0 + 6, "message_in", payload={"text": "hello"}),
    ])
    answer = await _failures(callers["admin"])
    by_kind = {(g["kind"], g["tool"]): g for g in answer["groups"]}
    assert by_kind[("error", None)]["count"] == 1
    assert by_kind[("tool_result", "grep")]["count"] == 2
    assert by_kind[("tool_result", "grep")]["text"] == "grep: <path>: No such file"
    assert by_kind[("llm_call", None)]["count"] == 1
    assert sum(g["count"] for g in answer["groups"]) == 4


@pytest.mark.asyncio
async def test_at_most_three_examples(world):
    app, callers, _ = world
    _write_db(app.state.data_dir, "x", [_err(f"e{n}", T0 + n, "same break") for n in range(6)])
    answer = await _failures(callers["admin"])
    g, = answer["groups"]
    assert g["count"] == 6 and len(g["examples"]) == 3


# ------------------------------------------------------------ who may see what

@pytest.mark.asyncio
async def test_each_person_sees_only_their_own_agents(world):
    app, callers, _ = world
    root = app.state.data_dir
    _write_db(root, "alice-agent", [_err("a1", T0, "alice broke", "alice-agent")])
    _write_db(root, "bob-agent", [_err("b1", T0, "bob broke", "bob-agent"),
                                  _err("b2", T0 + 1, "bob broke", "bob-agent")])
    r = await callers["alice"].get("/api/trace/failures")
    assert r.status_code == 200
    answer = r.json()
    assert [(g["text"], g["count"]) for g in answer["groups"]] == [("alice broke", 1)]
    assert "bob" not in r.text
    assert (await callers["alice"].get("/api/trace/failures",
                                       params={"agent": "bob-agent"})).status_code == 403
    assert (await callers["anon"].get("/api/trace/failures")).status_code == 401
    admin = await _failures(callers["admin"])
    assert sum(g["count"] for g in admin["groups"]) == 3


# ------------------------------------------------------------------ the window

@pytest.mark.asyncio
async def test_since_and_until_bound_the_groups(world):
    app, callers, _ = world
    _write_db(app.state.data_dir, "x", [
        _err("old", T0 - HOUR, "same break"),
        _err("in", T0, "same break"),
        _err("new", T0 + HOUR, "same break"),
    ])
    answer = await _failures(callers["admin"], since=T0 - 60, until=T0 + 60)
    g, = answer["groups"]
    assert g["count"] == 1 and g["examples"] == ["in"]
    assert (await callers["admin"].get("/api/trace/failures",
                                       params={"since": "nan"})).status_code in (400, 422)
    assert (await callers["admin"].get("/api/trace/failures",
                                       params={"cursor": "nope"})).status_code in (400, 422)
    assert (await callers["admin"].get("/api/trace/failures",
                                       params={"kind": "nope"})).status_code in (400, 422)


# --------------------------------------------------- files that are not usual

@pytest.mark.asyncio
async def test_broken_and_sealed_buckets(world):
    app, callers, _ = world
    root = app.state.data_dir
    broken, = _write_db(root, "x", [_err("lost", T0, "gone")])
    broken.write_bytes(b"not a database" * 99)
    sealed, = _write_db(root, "x", [_err("kept", T0 - HOUR, "sealed break")])
    with sqlite3.connect(sealed) as db:
        db.execute("PRAGMA journal_mode=WAL")
    db.close()
    sealed.chmod(0o400)
    answer = await _failures(callers["admin"])
    assert [(g["text"], g["count"]) for g in answer["groups"]] == [("sealed break", 1)]
    assert [(u["agent"], u["bucket"], u["source"]) for u in answer["unreadable"]] == [
        ("x", _bucket(T0), "db")]
    assert [p.name for p in sealed.parent.iterdir() if p.name.startswith(_bucket(T0 - HOUR))] == [sealed.name]


@pytest.mark.asyncio
async def test_jsonl_failures_are_found_and_counted_once(world):
    app, callers, _ = world
    root = app.state.data_dir
    _write_db(root, "x", [_err("a", T0, "double kept")])
    _write_jsonl(root, "x", [_err("a", T0, "double kept"), _err("b", T0 + 1, "double kept")])
    _write_jsonl(root, "x", [_err("c", T0 + 2, "double kept")], ".late.jsonl")
    answer = await _failures(callers["admin"])
    g, = answer["groups"]
    assert g["count"] == 3 and sorted(g["examples"]) == ["a", "b", "c"]


# ----------------------------------------------------------- pages and limits

@pytest.mark.asyncio
async def test_pages_merge_without_losing_or_repeating(world, monkeypatch):
    from tinyagentos import trace_failures

    app, callers, _ = world
    root = app.state.data_dir
    events = []
    for agent in ("a1", "a2", "a3"):
        mine = [_err(f"{agent}-{h}-{n}", T0 - h * HOUR + n, f"break {h % 2} at 10.0.0.{n}:80", agent)
                for h in range(5) for n in range(3)]
        events += mine
        _write_db(root, agent, mine)
    monkeypatch.setattr(trace_failures, "MAX_SECONDS", 60)
    for max_files in (1, 4, 200):
        monkeypatch.setattr(trace_failures, "MAX_FILES", max_files)
        merged = await _all_pages(callers["admin"])
        assert sum(g["count"] for g in merged) == len(events), max_files
        assert {g["text"] for g in merged} == {"break <n> at <addr>"}, max_files


@pytest.mark.asyncio
async def test_a_request_without_time_left_still_gets_further(world, monkeypatch):
    from tinyagentos import trace_failures

    app, callers, _ = world
    _write_db(app.state.data_dir, "x", [_err(str(n), T0 - n * HOUR, "slow break") for n in range(10)])
    monkeypatch.setattr(trace_failures, "MAX_SECONDS", 0)
    merged = await _all_pages(callers["admin"])
    g, = merged
    assert g["count"] == 10
