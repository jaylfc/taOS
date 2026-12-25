# SPDX-License-Identifier: AGPL-3.0-or-later
"""Project settings routes for the fake projects controller. Handles PATCH/DELETE
/api/projects/{id} and POST /api/projects/{id}/archive|unarchive. Returns False for
every other path so other tab fakes can answer.

Shapes mirror tinyagentos/routes/projects.py:
- PATCH returns the updated project row; 409 includes field/taken/suggestions.
- archive/unarchive return the project row.
- DELETE returns {"ok": true}.

Control: {"settings": {"fail_next": {"status": 500, "error": "text", "path": "...", "method": "PATCH"}}}
GET /__fake/projects adds {"settings_reqs": [...]}.
"""
import json
import threading

lk = threading.RLock()
S = {}


def seed():
    with lk:
        S.clear()
        S.update(reqs=[], fail_next=None)


def control(b):
    c = b.get("settings")
    if not c:
        return
    with lk:
        if "fail_next" in c:
            S["fail_next"] = c["fail_next"]
        if c.get("seed"):
            seed()


def stats():
    with lk:
        return {"settings_reqs": list(S["reqs"])}


def _fail(h, verb, path):
    with lk:
        fail = S.get("fail_next")
        if not fail:
            return False
        if fail.get("method") and fail["method"] != verb:
            return False
        needle = fail.get("path", "")
        if needle and needle not in path:
            return False
        S["fail_next"] = None
        status = fail.get("status", 500)
        err = fail.get("error", "injected failure")
        h.send_json({"error": err, "field": fail.get("field")}, status)
        return True


def _projects_state():
    # Shared controller state (same process). The controller is __main__ when run as a script.
    import sys
    fpc = sys.modules.get("fake_projects_controller") or sys.modules.get("__main__")
    return fpc.lk, fpc.P


def _find_project(pid):
    plk, P = _projects_state()
    with plk:
        for p in P["projects"]:
            if p["id"] == pid:
                return dict(p)
    return None


def _update_project(pid, patch):
    plk, P = _projects_state()
    with plk:
        for p in P["projects"]:
            if p["id"] == pid:
                p.update(patch)
                return dict(p)
    return None


def _delete_project(pid):
    plk, P = _projects_state()
    with plk:
        before = len(P["projects"])
        P["projects"] = [p for p in P["projects"] if p["id"] != pid]
        return len(P["projects"]) != before


def _name_taken(pid, name):
    plk, P = _projects_state()
    with plk:
        return any(p["id"] != pid and p.get("name") == name for p in P["projects"])


def _suggestions(name):
    plk, P = _projects_state()
    out = []
    for i in range(2, 8):
        cand = f"{name}-{i}"
        with plk:
            free = not any(p.get("name") == cand for p in P["projects"])
        if free:
            out.append(cand)
        if len(out) >= 2:
            break
    return out


def handle(h, verb, path, q, body):
    parts = [p for p in path.split("/") if p]
    # GET /api/projects?status=archived (owned by this card)
    if verb == "GET" and parts == ["api", "projects"]:
        if q.get("status") != "archived":
            return False
        with lk:
            S["reqs"].append(dict(method=verb, path=path, query=q, body=body))
        plk, P = _projects_state()
        with plk:
            items = [dict(p) for p in P["projects"] if p.get("status") == "archived"]
        h.send_json({"items": items})
        return True

    # /api/projects/{id}[/archive|unarchive]
    if len(parts) < 3 or parts[0] != "api" or parts[1] != "projects":
        return False
    pid = parts[2]
    if pid in ("tasks",):  # not a project-id route we own
        return False
    rest = parts[3:]

    # Only own the exact routes named by the card.
    is_patch = verb == "PATCH" and len(rest) == 0
    is_delete = verb == "DELETE" and len(rest) == 0
    is_archive = verb == "POST" and rest == ["archive"]
    is_unarchive = verb == "POST" and rest == ["unarchive"]
    if not (is_patch or is_delete or is_archive or is_unarchive):
        return False

    with lk:
        S["reqs"].append(dict(method=verb, path=path, body=body))
    # Also record in main controller reqs so existing test helpers see it.
    try:
        plk, P = _projects_state()
        with plk:
            P["reqs"].append(dict(method=verb, path=path, query=q, body=body))
    except Exception:
        pass

    if _fail(h, verb, path):
        return True

    project = _find_project(pid)
    if project is None:
        h.send_json({"error": "not found"}, 404)
        return True

    if is_patch:
        name = body.get("name", project.get("name"))
        if name != project.get("name") and _name_taken(pid, name):
            h.send_json({"error": "name already exists", "field": "name", "taken": name,
                         "suggestions": _suggestions(name)}, 409)
            return True
        patch = {}
        if "name" in body:
            patch["name"] = body["name"].strip()
        if "description" in body:
            patch["description"] = body["description"]
        # Never touch settings.
        project = _update_project(pid, patch) or project
        h.send_json(project)
        return True

    if is_archive:
        project = _update_project(pid, {"status": "archived"}) or project
        h.send_json(project)
        return True

    if is_unarchive:
        project = _update_project(pid, {"status": "active"}) or project
        h.send_json(project)
        return True

    if is_delete:
        _delete_project(pid)
        h.send_json({"ok": True})
        return True

    return False
