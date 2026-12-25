# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Timeline tab's fake for the projects fake controller.

Answers ONE route and nothing else: GET /api/projects/<id>/tasks when the query carries
`updated_since` (the page always sends it). Every other path, and the board's own paging with
`before` alone, returns False, so the real project routes answer.

The answer has the controller's shape, {"items": [...]}, and pages the way the controller does
(tinyagentos/projects/task_store.py, list_tasks): `before` is the id of a card, not a time; rows are
ordered by created_at then id; without `before` a limit gives the oldest rows, with it the rows just
before that card. `updated_since` keeps rows with updated_at > the value. An unknown `before` is a 400.

Control (POST /__fake/projects):
  {"timeline": {"fail": {"status": n, "body": {...}}} | "unreachable": true | "delay_ms": n
               | "cap": true|false      # cap: every page comes back full, so the engine pages to its cap
               | "people_delay_ms": n   # the registry answers this late
               | "act": "close"|"reopen", "task_id": ..., "actor": ...}}
Stats: "timeline_reqs": [{method, path, query}] everything the fake answered.
"""
import threading
import time

lk = threading.RLock()
S = {}
PROJECT = "prj-taos"


def _mk(i, title, created, claimed, closed, assignee, status):
    """A row shaped like the controller's task JSON: timestamps are seconds since the epoch."""
    return {
        "id": "tsk-%04d" % (90000 + i),
        "project_id": PROJECT,
        "parent_task_id": None,
        "title": title,
        "body": "",
        "status": status,
        "priority": 0,
        "labels": [],
        "assignee_id": assignee,
        "claimed_by": assignee if claimed else None,
        "claimed_at": claimed,
        "closed_at": closed,
        "closed_by": assignee if closed else None,
        "element_id": None,
        "created_by": assignee,
        "created_at": created,
        "updated_at": max((v for v in (created, claimed, closed) if v), default=created),
    }


def _fixture(now):
    """Cards touched within the last few minutes, plus one finished long ago."""
    m = 60
    d = 86400
    return [
        _mk(1, "Fix the timeline cap", now - 4 * m, now - 4 * m, None, "ag-7f3a21", "claimed"),
        _mk(2, "Write the range tests", now - 6 * m, now - 5 * m, None, "ag-7f3a21", "claimed"),
        _mk(3, "Close the week page", now - 11 * m, now - 11 * m, now - 9 * m, "hognek", "closed"),
        _mk(4, "Draft the plan", now - 2 * m, None, None, None, "open"),
        _mk(5, "Reopen the phone page", now - 8 * m, now - 8 * m, None, "ag-7f3a21", "claimed"),
        _mk(6, "Old finished work", now - 40 * d, now - 41 * d, now - 30 * d, "usr_1", "closed"),
        _mk(7, "Ship the tab", now - 5 * m, now - 5 * m, now - 3 * m, "agent-ghost", "closed"),
    ]


def _synthetic(n):
    """Many cards touched in the last hour, so every page is full until the engine's cap."""
    base = time.time()
    rows = []
    for i in range(n):
        ts = base - 3600 + i * 1.0
        rows.append(_mk(1000 + i, "Card %d" % i, ts, ts, None, None, "open"))
    return rows


def _order(t):
    return (t["created_at"], t["id"])


def handle(handler, verb, path, query, body):
    """Only the timeline's own pages. Every other path: False, the real controller answers."""
    if verb != "GET" or not path.startswith("/api/projects/"):
        return False
    parts = [p for p in path.split("/") if p]
    if len(parts) != 4 or parts[3] != "tasks":
        return False
    if not isinstance(query, dict):
        return False
    since = query.get("updated_since")
    if since is None or since == "":
        return False
    with lk:
        S["reqs"].append(dict(method=verb, path=path, query=dict(query)))
        fail = S.get("fail")
        delay = S.get("delay_ms") or 0
        rows = list(S.get("rows") or [])
        cap = bool(S.get("cap"))
    if fail:
        handler.send_json(fail.get("body", {"error": "injected failure"}), fail.get("status", 500))
        return True
    if delay:
        time.sleep(delay / 1000.0)
    if cap:
        rows = _synthetic(2600)
    try:
        limit = int(query.get("limit") or 0) or None
    except ValueError:
        handler.send_json({"error": "limit must be between 1 and 500"}, 400)
        return True
    if limit is not None and (limit < 1 or limit > 500):
        handler.send_json({"error": "limit must be between 1 and 500"}, 400)
        return True
    picked = [t for t in rows if t["updated_at"] > float(since)]
    picked.sort(key=_order)
    before = query.get("before")
    if before:
        cursor = next((t for t in rows if t["id"] == before), None)
        if cursor is None:
            handler.send_json({"error": "unknown before cursor: %s" % before}, 400)
            return True
        picked = [t for t in picked if _order(t) < _order(cursor)]
        if limit is not None:
            picked = picked[-limit:]
    elif limit is not None:
        picked = picked[:limit]
    handler.send_json({"items": picked})
    return True


def seed():
    with lk:
        S.clear()
        S.update(reqs=[], fail=None, delay_ms=0, cap=False, rows=_fixture(time.time()))


def control(body):
    t = body.get("timeline")
    if not t:
        return
    with lk:
        if "fail" in t:
            S["fail"] = t["fail"] or None
        if "unreachable" in t:
            S["fail"] = {"status": 502, "body": {"error": "offline"}} if t["unreachable"] else None
        if "delay_ms" in t:
            S["delay_ms"] = t["delay_ms"]
        if "cap" in t:
            S["cap"] = bool(t["cap"])
        task_id = t.get("task_id")
        act = t.get("act")
        if task_id and act:
            for row in S.get("rows", []):
                if row["id"] != task_id:
                    continue
                now = time.time()
                actor = t.get("actor") or row.get("assignee_id")
                if act == "close":
                    row["status"] = "closed"
                    row["closed_at"] = now
                    row["closed_by"] = actor
                elif act == "reopen":
                    row["status"] = "claimed"
                    row["closed_at"] = None
                    row["closed_by"] = None
                    if not row.get("assignee_id"):
                        row["assignee_id"] = actor
                        row["claimed_by"] = actor
                    if not row.get("claimed_at"):
                        row["claimed_at"] = now
                row["updated_at"] = max((v for v in (row.get("created_at"), row.get("claimed_at"), row.get("closed_at")) if v), default=now)
                break


def stats():
    with lk:
        return {"timeline_reqs": list(S.get("reqs", []))}
