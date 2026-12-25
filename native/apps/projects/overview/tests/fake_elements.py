// SPDX-License-Identifier: AGPL-3.0-or-later
"""Elements fake for the fake projects controller.

Handles GET, POST, PATCH and archive under /api/projects/<id>/elements.
handle() returns False for every other path: the fake asks every tab's plugin
and the first answer wins, so a greedy fake breaks other tabs.

Control (POST /__fake/projects): {"elements": {"delay_ms": n, "fail_create": true,
"fail_update": true, "fail_archive": true, "pending": n}}. GET /__fake/projects
adds {"elements_reqs": [...]}.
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
        S.update(delay_ms=0, fail_create=False, fail_update=False, fail_archive=False, pending=2, reqs=[])


def control(body):
    o = body.get("elements")
    if not o:
        return
    with lk:
        for k in ("delay_ms", "fail_create", "fail_update", "fail_archive", "pending"):
            if k in o:
                S[k] = o[k]


def stats():
    with lk:
        return {"elements_reqs": list(S["reqs"])}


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
    # /api/projects/<id>/elements
    if p.startswith("/api/projects/") and p.endswith("/elements"):
        parts = [x for x in p.split("/") if x]
        # api, projects, <id>, elements
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "elements":
            with lk:
                S["reqs"].append({"method": verb, "path": p, "query": query, "body": body})
                delay = S["delay_ms"]
                fail_create = S["fail_create"]
                fail_update = S["fail_update"]
                fail_archive = S["fail_archive"]
            if delay:
                time.sleep(delay / 1000.0)
            # GET list elements
            if verb == "GET":
                # Read the project id from the path
                project_id = parts[2]
                # In a real implementation, we'd check project ownership
                # For now, return empty list or seeded elements
                with lk:
                    # Return seeded elements for prj-taos
                    if project_id == "prj-taos":
                        items = [
                            dict(id="el-1", name="Main Website", type="website", assignee_id="ag-7f3a21",
                                 description="The public website for the project", created_at=time.time(),
                                 updated_at=time.time()),
                            dict(id="el-2", name="Design System", type="design", assignee_id=None,
                                 description="Design tokens and assets", created_at=time.time(),
                                 updated_at=time.time()),
                        ]
                    else:
                        items = []
                handler.send_json({"items": items})
                return True
            # POST create element
            if verb == "POST":
                with lk:
                    fail = fail_create
                if fail:
                    handler.send_json({"error": "element creation failed"}, 500)
                    return True
                # Read the project id from the path
                project_id = parts[2]
                with lk:
                    S["reqs"].append({"method": verb, "path": p, "query": query, "body": body})
                # Create the element and return it
                name = body.get("name", "Unknown")
                kind = body.get("type", "generic")
                desc = body.get("description", "")
                el_id = "el-%d" % int(time.time() * 1000) % 1000
                el = dict(id=el_id, name=name, type=kind, assignee_id=body.get("assignee_id"),
                          description=desc, created_at=time.time(), updated_at=time.time())
                handler.send_json({"item": el})
                return True
            # PATCH update element
            if verb == "PATCH":
                with lk:
                    fail = fail_update
                if fail:
                    handler.send_json({"error": "element update failed"}, 500)
                    return True
                with lk:
                    S["reqs"].append({"method": verb, "path": p, "query": query, "body": body})
                # Return the updated element
                el_id = body.get("element_id") or body.get("id")
                name = body.get("name")
                kind = body.get("type")
                desc = body.get("description")
                assignee = body.get("assignee_id")
                el = dict(id=el_id or "el-updated", name=name or "Updated", type=kind or "generic",
                          assignee_id=assignee, description=desc or "Updated description",
                          updated_at=time.time())
                handler.send_json({"item": el})
                return True
            # POST archive element
            if verb == "POST" and "/archive" in p:
                with lk:
                    fail = fail_archive
                if fail:
                    handler.send_json({"error": "element archive failed"}, 500)
                    return True
                with lk:
                    S["reqs"].append({"method": verb, "path": p, "query": query, "body": body})
                # Return archived element
                el_id = body.get("element_id") or body.get("id")
                el = dict(id=el_id or "el-archived", name="Archived Element", type="generic",
                          archived_at=time.time(), updated_at=time.time())
                handler.send_json({"item": el})
                return True
    return False