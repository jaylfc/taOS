# SPDX-License-Identifier: AGPL-3.0-or-later
"""Overview tab fake: pending decisions count and community stats for one project.

Control (POST /__fake/projects): {"overview": {"delay_ms": n, "fail_decisions": true,
"fail_stats": true, "pending": n}}. GET /__fake/projects adds {"overview_reqs": [...]}.
"""
import json
import threading
import time
from urllib.parse import parse_qs, urlparse

lk = threading.RLock()
S = {}


def seed():
    with lk:
        S.clear()
        S.update(delay_ms=0, fail_decisions=False, fail_stats=False, pending=2, reqs=[])


def control(body):
    o = body.get("overview")
    if not o:
        return
    with lk:
        for k in ("delay_ms", "fail_decisions", "fail_stats", "pending"):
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
            if delay:
                time.sleep(delay / 1000.0)
            if fail:
                handler.send_json({"error": "stats unavailable"}, 500)
                return True
            handler.send_json({"items": []})
            return True
    return False
