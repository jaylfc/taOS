#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""POST /api/projects for the Projects fake controller, as tinyagentos/routes/projects.py create_project answers it:
the new row, a 409 naming the taken `field` with `suggestions`, a bare 409, a 403, or a 422 for a bad short name.
Nothing else is handled here (the other routes, the list included, are the main fake's).

Control: {"create": {"none": true}}                   the person has no project yet
         {"create": {"fail": {"status", "body"}}}    every create answers that
         {"create": {"hold_ms": n}}                  the answer is n ms late
         {"create": {"cut": true}}                   the connection is closed without an answer
Stats: "create_posts", "element_posts" the bodies received."""
import re
import sys
import time

SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
S = {}
created_project_ids = set()

def seed():
    S.clear()
    S.update(posts=[], element_posts=[], fail=None, hold_ms=0, cut=False)


def control(body):
    c = body.get("create")
    if not c:
        return
    main = sys.modules["__main__"]
    if c.get("none"):
        with main.lk:
            main.P["projects"].clear()
            main.P["tasks"].clear()
    for key in ("fail", "hold_ms", "cut"):
        if key in c:
            S[key] = c[key]
    if c.get("create") and not c["create"].get("none"):
        with main.lk:
            created_project_ids.add(body.get("slug", ""))


def stats():
    return {"create_posts": S.get("posts", []), "element_posts": S.get("element_posts", [])}


def _free(rows, field, value):
    return not any(p[field] == value for p in rows)


def _suggestions(rows, field, taken):
    return [c for c in (taken + "-2", "team-" + taken, taken + "-4f2a1") if _free(rows, field, c)]


def handle(handler, verb, path, query, body):
    if verb != "POST":
        return False
    main = sys.modules["__main__"]
    if path == "/api/projects":
        S["posts"].append(body)
        if S["hold_ms"]:
            time.sleep(S["hold_ms"] / 1000.0)
        if S["cut"]:
            handler.close_connection = True
            handler.connection.shutdown(2)
            return True
        if S["fail"]:
            handler.send_json(S["fail"]["body"], S["fail"]["status"])
            return True
        name, slug = body.get("name"), body.get("slug", "")
        if not name or not SLUG.match(slug):
            handler.send_json({"detail": [{"loc": ["body", "slug"], "msg": "Value error, slug must match"}]}, 422)
            return True
        with main.lk:
            rows = main.P["projects"]
            for field, value in (("name", name), ("slug", slug)):
                if not _free(rows, field, value):
                    handler.send_json({"error": "%s already used: %s" % (field, value), "field": field, "taken": value,
                                       "suggestions": _suggestions(rows, field, value)}, 409)
                    return True
        row = dict(id="prj-new%d" % len(S["posts"]), name=name, slug=slug, description=body.get("description", ""),
                   status="active", user_id="usr_1", lead_member_id=None, created_at=time.time())
        rows.append(row)
        out = dict(row)
    handler.send_json(out)
    return True
    if path.startswith("/api/projects/") and path.endswith("/elements"):
        # Handle POST /api/projects/<id>/elements
        import re as _re
        m = _re.match(r"/api/projects/([^/]+)/elements$", path)
        if not m:
            return False
        project_id = m.group(1)
        with main.lk:
            rows = main.P["projects"]
            project = None
            for r in rows:
                if r["id"] == project_id:
                    project = r
                    break
        if not project:
            return False
        # Only accept elements for projects created by this fake
        if project_id not in created_project_ids:
            return False
        S.setdefault("element_posts", []).append(body)
        if S["hold_ms"]:
            time.sleep(S["hold_ms"] / 1000.0)
        if S["cut"]:
            handler.close_connection = True
            handler.connection.shutdown(2)
            return True
        if S["fail"]:
            if S["fail"].get("create") and S["fail"]["create"].get("fail_element"):
                if S["fail"]["create"]["fail_element"] == name:
                    handler.send_json({"error": S["fail"]["create"]["fail_element"]}, 409)
                    return True
            handler.send_json(S["fail"]["body"], S["fail"]["status"])
            return True
        name, slug = body.get("name"), body.get("slug", "")
        el_type = body.get("type", "generic")
        if not name or not SLUG.match(slug):
            handler.send_json({"detail": [{"loc": ["body", "slug"], "msg": "Value error, slug must match"}]}, 422)
            return True
        with main.lk:
            proj_rows = main.P.setdefault("project_elements", [])
            # Check slug uniqueness within this project only
            project_slugs = [p["slug"] for p in proj_rows if p.get("project_id") == project_id]
            if slug in project_slugs:
                handler.send_json({"error": "%s already used: %s" % ("slug", slug), "field": "slug", "taken": value,
                                   "suggestions": _suggestions(proj_rows, "slug", slug)}, 409)
                return True
            for field, value in (("name", name), ("slug", slug)):
                if not _free(proj_rows, field, value):
                    handler.send_json({"error": "%s already used: %s" % (field, value), "field": field, "taken": value,
                                       "suggestions": _suggestions(proj_rows, field, value)}, 409)
                    return True
        row = dict(id="elm-%d" % len(S["element_posts"]), name=name, slug=slug, type=el_type,
                   status="active", project_id=project_id)
        proj_rows.append(row)
        out = dict(row)
    handler.send_json(out)
    return True
seed()