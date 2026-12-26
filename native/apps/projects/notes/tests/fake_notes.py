# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notes routes for the fake projects controller. Shapes mirror
tinyagentos/routes/project_notes.py and tinyagentos/projects/notes_store.py:
list returns {"items":[...]}, create/update return the note row, delete returns
{"ok": true}. Notes are ordered by updated_at desc (last change first).

Control (POST /__fake/projects): {"notes": {"hold_list_ms": n, "hold_create_ms": n,
"hold_delete_ms": n, "hold_update_ms": n, "fail_next": {"status": 500, "error": "text", "path": "/notes"},
"add": [{"project_id"?: "prj-taos", "title", "body", "author_id"?, "author_kind"?, "updated_at"?}]}: adds notes
the way the store holds them (ids note-0001, note-0002, ... in the order added), without a request.
GET /__fake/projects adds {"note_reqs": [...]}.

handle() returns False for every path that is not a notes route so other tab fakes
can answer.
"""
import json
import threading
import time

lk = threading.RLock()
N = {}


def seed():
    with lk:
        N.clear()
        N.update(notes={}, reqs=[], seq=0, hold_list_ms=0, hold_create_ms=0,
                 hold_delete_ms=0, hold_update_ms=0, fail_next=None)


def control(b):
    c = b.get("notes")
    if not c:
        return
    with lk:
        for k in ("hold_list_ms", "hold_create_ms", "hold_delete_ms", "hold_update_ms"):
            if k in c:
                N[k] = int(c[k])
        if "fail_next" in c:
            N["fail_next"] = c["fail_next"]
        if c.get("seed"):
            seed()
        for n in c.get("add", []):
            _note(n.get("project_id", "prj-taos"), n.get("title", ""), n.get("body", ""),
                  author=n.get("author_id", "usr_1"), kind=n.get("author_kind", "user"),
                  updated=n.get("updated_at"))
        rep = c.get("replace")
        if rep:
            with lk:
                nid = rep.get("id")
                row = N["notes"].get(nid)
                if row:
                    if "title" in rep: row["title"] = rep["title"]
                    if "body" in rep: row["body"] = rep["body"]
                    if "updated_at" in rep: row["updated_at"] = rep["updated_at"]


def stats():
    with lk:
        return {"note_reqs": list(N["reqs"])}


def _note(pid, title, body, author="usr_1", kind="user", updated=None):
    with lk:
        N["seq"] += 1
        nid = "note-%04d" % N["seq"]
        now = updated if updated is not None else time.time()
        row = dict(id=nid, project_id=pid, title=title, body=body, author_id=author,
                   author_kind=kind, created_at=now, updated_at=now)
        N["notes"][nid] = row
        return dict(row)


def _maybe_fail(h, verb, path):
    with lk:
        fail = N.get("fail_next")
        if fail and fail.get("path", "") in path:
            if not fail.get("method") or fail.get("method") == verb:
                N["fail_next"] = None
                h.send_json({"error": fail.get("error", "injected failure")}, fail.get("status", 500))
                return True
    return False


def handle(h, verb, path, q, body):
    parts = [p for p in path.split("/") if p]
    if len(parts) < 4 or parts[0] != "api" or parts[1] != "projects" or parts[3] != "notes":
        return False
    pid = parts[2]
    rest = parts[4:]
    with lk:
        N["reqs"].append(dict(method=verb, path=path, body=body))
        hold_list = N["hold_list_ms"]
        hold_create = N["hold_create_ms"]
        hold_delete = N["hold_delete_ms"]
        hold_update = N["hold_update_ms"]

    if _maybe_fail(h, verb, path):
        return True

    if not rest and verb == "GET":
        if hold_list:
            time.sleep(hold_list / 1000.0)
        with lk:
            items = [dict(n) for n in N["notes"].values() if n["project_id"] == pid]
        items.sort(key=lambda n: n.get("updated_at", 0), reverse=True)
        h.send_json({"items": items})
        return True

    if not rest and verb == "POST":
        if hold_create:
            time.sleep(hold_create / 1000.0)
        row = _note(pid, body.get("title", ""), body.get("body", ""),
                    author=body.get("author_id", "usr_1"),
                    kind=body.get("author_kind", "user"))
        h.send_json(row)
        return True

    if len(rest) == 1:
        nid = rest[0]
        with lk:
            row = N["notes"].get(nid)
        if row is None or row["project_id"] != pid:
            h.send_json({"error": "not found"}, 404)
            return True
        if verb == "GET":
            h.send_json(dict(row))
            return True
        if verb == "PATCH":
            if hold_update:
                time.sleep(hold_update / 1000.0)
            with lk:
                row = N["notes"].get(nid)
                if row is None or row["project_id"] != pid:
                    h.send_json({"error": "not found"}, 404)
                    return True
                if body.get("title") is not None:
                    row["title"] = body["title"]
                if body.get("body") is not None:
                    row["body"] = body["body"]
                row["updated_at"] = time.time()
                out = dict(row)
            h.send_json(out)
            return True
        if verb == "DELETE":
            if hold_delete:
                time.sleep(hold_delete / 1000.0)
            with lk:
                row = N["notes"].get(nid)
                if row is None or row["project_id"] != pid:
                    h.send_json({"error": "not found"}, 404)
                    return True
                del N["notes"][nid]
            h.send_json({"ok": True})
            return True
        h.send_json({"error": "method not allowed"}, 405)
        return True

    return False
