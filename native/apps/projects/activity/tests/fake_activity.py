# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Activity tab's part of the fake projects controller: GET /api/projects/<id>/activity?limit=n with n of 100 or
more, as tinyagentos/routes/projects.py activity_feed answers it ({"items": [...]}, newest first, at most 500 rows). The
limit comes in the query string. The rows are the main fake's own log (P["activity"], which every "act" adds to), so the
card detail of the board reads the same feed. Every other verb, path or limit, and a project the main fake does not
know or forbids, is the main fake's: handle() returns False.

seed() adds rows to that log: the members of fake_members.py (a person and an agent by its canonical id), and rows
without a card, on prj-taos and prj-site.

Control (POST /__fake/projects): {"activity": {"add": {"prj-x": [row, ...]}}}   more rows (created_at defaults to now)
                                 {"activity": {"hold_ms": {"prj-x": n}}}         that project's answers come n ms late
Stats (GET /__fake/projects): "activity_reqs": [{"project_id", "limit"}], one per answered request.
"""
import sys
import threading
import time

lk = threading.RLock()
A = {}


def main():
    return sys.modules["__main__"]


def add(pid, rows):
    m = main()
    with m.lk:
        log = m.P["activity"].setdefault(pid, [])
        for r in rows:
            log.append(dict(r, id=r.get("id", "act-%d" % (len(log) + 1)), project_id=pid,
                            created_at=r.get("created_at", time.time())))


def seed():
    base = main().board_gen.BASE
    with lk:
        A.clear()
        A.update(reqs=[], hold_ms={})
    add("prj-taos", [
        dict(id="act-1", actor_id="ct-maya", kind="member.added", payload={"member_id": "hognek"}, created_at=base - 1800),
        dict(id="act-2", actor_id="ag-7f3a21", kind="list.created", payload={"list_id": "ls-1"}, created_at=base - 86400 * 2),
    ])
    add("prj-site", [
        dict(id="act-3", actor_id="hognek", kind="element.created", payload={"element_id": "el-1"}, created_at=base - 300),
    ])


def control(b):
    c = b.get("activity")
    if not c:
        return
    for pid, rows in c.get("add", {}).items():
        add(pid, rows)
    with lk:
        A["hold_ms"].update(c.get("hold_ms", {}))


def stats():
    with lk:
        return {"activity_reqs": list(A.get("reqs", []))}


def handle(handler, verb, path, query, body):
    parts = path.strip("/").split("/")
    if verb != "GET" or len(parts) != 4 or parts[:2] != ["api", "projects"] or parts[3] != "activity":
        return False
    try:
        limit = int(query.get("limit", ""))
    except ValueError:
        return False
    if limit < 100:
        return False
    pid = parts[2]
    m = main()
    with m.lk:
        if pid in m.P["forbid"] or pid == "prj-locked" or not any(p["id"] == pid for p in m.P["projects"]):
            return False
        rows = sorted(m.P["activity"].get(pid, []), key=lambda r: r["created_at"], reverse=True)[: min(limit, 500)]
    with lk:
        A["reqs"].append({"project_id": pid, "limit": limit})
        hold = A["hold_ms"].get(pid, 0)
    if hold:
        time.sleep(hold / 1000.0)
    handler.send_json({"items": rows})
    return True
