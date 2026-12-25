# SPDX-License-Identifier: AGPL-3.0-or-later
"""Overview tab fake: pending decisions count and community stats for one project.

Control (POST /__fake/projects): {"overview": {"delay_ms": n, "fail_decisions": true,
"fail_stats": true, "pending": n, "leaderboard": [...]}}.
GET /__fake/projects adds {"overview_reqs": [...]}.

community/stats answers the route's shape: project_id, project_name, status_counts and
leaderboard. The default board is two actors from the last 500 events the route counts:
ag-7f3a21 (the registry's taOS dev) and an id the registry does not know.
"""
import json
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

lk = threading.RLock()
S = {}

# Claims and closes the people card reads. Names are filled from the agent registry.
DEFAULT_LEADERBOARD = [
    {"actor": "ag-7f3a21", "claims": 4, "closes": 2, "total": 6},
    {"actor": "no-such-member", "claims": 1, "closes": 3, "total": 4},
]


def seed():
    with lk:
        S.clear()
        S.update(delay_ms=0, fail_decisions=False, fail_stats=False, pending=2, leaderboard=None, reqs=[])


def control(body):
    o = body.get("overview")
    if not o:
        return
    with lk:
        for k in ("delay_ms", "fail_decisions", "fail_stats", "pending", "leaderboard"):
            if k in o:
                S[k] = o[k]


def stats():
    with lk:
        return {"overview_reqs": list(S["reqs"])}


def handle(handler, verb, path, query, body):
    parsed = urlparse(path)
    p = parsed.path
    # the controller hands the query over as a dict of strings; a plain query string is read too
    if isinstance(query, dict):
        qs = {k: [v] for k, v in query.items()}
        if parsed.query:
            qs.update(parse_qs(parsed.query))
    else:
        qs = parse_qs(parsed.query or query or "")
    # /api/decisions only when the query has BOTH status=pending and project_id
    if p == "/api/decisions":
        status = (qs.get("status") or [""])[0]
        project = (qs.get("project_id") or [""])[0]
        if status != "pending" or not project:
            return False
        with lk:
            S["reqs"].append({"method": verb, "path": p, "query": query, "body": body})
            delay = S["delay_ms"]
            fail = S["fail_decisions"]
            pending = int(S["pending"])
        if delay:
            time.sleep(delay / 1000.0)
        if fail:
            handler.send_json({"error": "decisions unavailable"}, 500)
            return True
        items = [{"id": "dec-%d" % i, "status": "pending", "project_id": project} for i in range(pending)]
        handler.send_json({"items": items})
        return True
    # /api/projects/<id>/community/stats
    if p.startswith("/api/projects/") and p.endswith("/community/stats"):
        parts = [x for x in p.split("/") if x]
        # api, projects, <id>, community, stats
        if len(parts) == 5 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "community" and parts[4] == "stats":
            with lk:
                S["reqs"].append({"method": verb, "path": p, "query": query, "body": body})
                delay = S["delay_ms"]
                fail = S["fail_stats"]
                board = S["leaderboard"] if S.get("leaderboard") is not None else DEFAULT_LEADERBOARD
            if delay:
                time.sleep(delay / 1000.0)
            if fail:
                handler.send_json({"error": "stats unavailable"}, 500)
                return True
            handler.send_json({
                "project_id": parts[2],
                "project_name": "taOS" if parts[2] == "prj-taos" else parts[2],
                "status_counts": {},
                "leaderboard": board,
            })
            return True
    # A small activity read (the overview asks for 20). The activity tab's fake owns limit >= 100.
    # Answered here, from the main log, so it does not take a one-shot failure aimed at the project itself:
    # that failure matches any path that merely contains /api/projects/<id>.
    if verb == "GET" and p.startswith("/api/projects/") and p.endswith("/activity"):
        aparts = [x for x in p.split("/") if x]
        if len(aparts) == 4 and aparts[0] == "api" and aparts[1] == "projects" and aparts[3] == "activity":
            try:
                limit = int((qs.get("limit") or ["20"])[0])
            except (TypeError, ValueError):
                return False
            if limit >= 100:
                return False
            main = sys.modules["__main__"]
            with main.lk:
                pid = aparts[2]
                known = any(proj["id"] == pid for proj in main.P.get("projects", []))
                forbidden = pid in main.P.get("forbid", ()) or pid == "prj-locked"
                rows = list(main.P.get("activity", {}).get(pid, []))[:limit]
            if not known or forbidden:
                return False
            handler.send_json({"items": rows})
            return True
    return False
