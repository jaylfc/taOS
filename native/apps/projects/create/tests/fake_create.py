#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""POST /api/projects for the Projects fake controller, as tinyagentos/routes/projects.py create_project answers it:
the new row, a 409 naming the taken `field` with `suggestions`, a bare 409, a 403, or a 422 for a bad short name.
And POST /api/projects/<id>/elements, as create_element answers it: the element row, or 409 {"error"} for a short
name the project has already (or one the store does not take).
Nothing else is handled here (the other routes, the list included, are the main fake's).

Control: {"create": {"none": true}}                   the person has no project yet
         {"create": {"fail": {"status", "body"}}}    every create answers that
         {"create": {"hold_ms": n}}                  the answer is n ms late
         {"create": {"cut": true}}                   the connection is closed without an answer
         {"create": {"refuse_element": name}}       an element of that name answers 500 ("" = none)
Stats: "create_posts" and "element_posts", the bodies received."""
import re
import sys
import time

SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
S = {}


def seed():
    S.clear()
    S.update(posts=[], fail=None, hold_ms=0, cut=False, elements=[], refuse_element="")


def control(body):
    c = body.get("create")
    if not c:
        return
    main = sys.modules["__main__"]
    if c.get("none"):
        with main.lk:
            main.P["projects"].clear()
            main.P["tasks"].clear()
    for key in ("fail", "hold_ms", "cut", "refuse_element"):
        if key in c:
            S[key] = c[key]


def stats():
    return {"create_posts": S.get("posts", []), "element_posts": [e["body"] for e in S.get("elements", [])]}


def _free(rows, field, value):
    return not any(p[field] == value for p in rows)


def _suggestions(rows, field, taken):
    return [c for c in (taken + "-2", "team-" + taken, taken + "-4f2a1") if _free(rows, field, c)]


def _element(handler, project, body):
    name, slug = body.get("name"), body.get("slug", "")
    taken = any(e["project"] == project and e["ok"] and e["body"].get("slug") == slug for e in S["elements"])
    entry = {"project": project, "body": body, "ok": False}
    S["elements"].append(entry)
    if name == S["refuse_element"]:
        handler.send_json({"error": "internal error"}, 500)
    elif not name or not SLUG.match(slug):
        handler.send_json({"error": "invalid element slug"}, 409)
    elif taken:
        handler.send_json({"error": "element slug already used in project: %s" % slug}, 409)
    else:
        entry["ok"] = True
        handler.send_json(dict(id="elm-%d" % len(S["elements"]), project_id=project, name=name, slug=slug,
                               type=body.get("type", "generic")))


def handle(handler, verb, path, query, body):
    made = re.match(r"^/api/projects/(prj-new\d+)/elements$", path)
    if verb == "POST" and made:
        _element(handler, made.group(1), body)
        return True
    if verb != "POST" or path != "/api/projects":
        return False
    main = sys.modules["__main__"]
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


seed()
