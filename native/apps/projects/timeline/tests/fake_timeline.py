#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Timeline tab's fake controller for the projects fake.

Answers ONE route and nothing else: GET /api/projects/<id>/tasks when the query carries
`updated_since` or `before` (the card's pages). Every other path returns False, so the
real project routes answer, and a greedy fake would break the other tabs.

The rows carry created_at, claimed_at and closed_at (there are no planned dates), and
the assignee ids are resolved by the engine against the agent registry.

Control (POST /__fake/projects):
  {"timeline": {"fail": {"status": n, "body": {...}}} | "unreachable": true | "delay_ms": n
               | "cap": true|false}   # cap: answer every page in full, so the engine pages back
                                     # until the stated cap is reached
Stats: "timeline_reqs": [{method, path, query}] everything the fake answered.
"""
import threading
import time

lk = threading.RLock()
S = {}
PROJECT = "prj-taos"


def _mk(i, title, created, claimed, closed, assignee, status):
    """A row shaped like the controller's task JSON: timestamps are seconds since the epoch."""
    claimed_by = assignee if claimed else None
    closed_by = assignee if closed else None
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
        "claimed_by": claimed_by,
        "claimed_at": claimed,
        "closed_at": closed,
        "closed_by": closed_by,
        "element_id": None,
        "created_by": assignee,
        "created_at": created,
        "updated_at": max((v for v in (created, claimed, closed) if v), default=created),
    }


def _fixture(now):
    """Cards touched within the last few minutes, plus one finished long ago."""
    m = 60
    d = 86400
    rows = [
        # claimed minutes ago, still open: the bar runs to now
        _mk(1, "Fix the timeline cap", now - 4 * m, now - 4 * m, None, "ag-7f3a21", "claimed"),
        # created and claimed minutes ago by another person, still open
        _mk(2, "Write the range tests", now - 6 * m, now - 5 * m, None, "ag-7f3a21", "claimed"),
        # claimed minutes ago and closed minutes ago: a closed bar
        _mk(3, "Close the week page", now - 11 * m, now - 11 * m, now - 9 * m, "hognek", "closed"),
        # created minutes ago, never claimed: marks only, no bar
        _mk(4, "Draft the plan", now - 2 * m, None, None, None, "open"),
        # created and claimed minutes ago, still open: marks for created and claim
        _mk(5, "Reopen the phone page", now - 8 * m, now - 8 * m, None, "ag-7f3a21", "claimed"),
        # closed long ago: it must not appear in any range
        _mk(6, "Old finished work", now - 40 * d, now - 41 * d, now - 30 * d, "usr_1", "closed"),
        # claimed and closed minutes ago: a closed bar
        _mk(7, "Ship the tab", now - 5 * m, now - 5 * m, now - 3 * m, "agent-ghost", "closed"),
    ]
    return rows


def _synthetic(limit, before):
    """A full page of cards, newest first, honouring `before` so paging back keeps going."""
    rows = []
    base = time.time()
    i = 0
    while len(rows) < limit:
        ts = base - i - 1
        if before is not None and ts >= float(before):
            i += 1
            continue
        rows.append(_mk(90000 + i, "Card %d" % i, ts, ts, None, None, "open"))
        i += 1
    return rows


def _answer(handler, query, rows):
    since = query.get("updated_since")
    before = query.get("before")
    limit = int(query.get("limit") or 100)
    window = float(since) if (since is not None and since != "") else 0.0
    with lk:
        cap = bool(S.get("cap"))
    if cap:
        picked = _synthetic(limit, before)
    else:
        picked = [t for t in rows
                  if (window == 0.0 or t["updated_at"] >= window)
                  and (not before or t["updated_at"] < float(before))]
    picked.sort(key=lambda t: t["updated_at"], reverse=True)
    picked = picked[:limit]
    handler.send_json({"items": picked})


def handle(handler, verb, path, query, body):
    """Only the timeline's own pages. Every other path: False, the real controller answers."""
    if verb != "GET" or not path.startswith("/api/projects/"):
        return False
    parts = [p for p in path.split("/") if p]
    if len(parts) != 4 or parts[2] != "tasks":
        return False
    if not (query.get("updated_since") or query.get("before")):
        return False
    with lk:
        S["reqs"].append(dict(method=verb, path=path, query=dict(query)))
        fail = S.get("fail")
        delay = S.get("delay_ms") or 0
        rows = list(S.get("rows") or [])
    if fail:
        handler.send_json(fail.get("body", {"error": "injected failure"}), fail.get("status", 500))
        return True
    if delay:
        time.sleep(delay / 1000.0)
    _answer(handler, query, rows)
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
                    row["assignee_id"] = actor
                    row["claimed_by"] = actor
                    if not row.get("claimed_at"):
                        row["claimed_at"] = now
                row["updated_at"] = max((v for v in (row.get("created_at"), row.get("claimed_at"), row.get("closed_at")) if v), default=now)
                break


def stats():
    with lk:
        return {"timeline_reqs": list(S.get("reqs", []))}
