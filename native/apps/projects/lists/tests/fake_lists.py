# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lists routes for the fake projects controller. Shapes mirror
tinyagentos/routes/project_lists.py and tinyagentos/projects/lists_store.py:
the lists come back as {"items":[...]} oldest first, a list or an entry comes
back as its row, delete and reorder return {"ok": true}. Entries are ordered by
position, then created_at. `done` is stored as 0 or 1.

Control (POST /__fake/projects): {"lists": {"hold_lists_ms": n, "hold_entries_ms": n,
"hold_write_ms": n, "fail_next": {"status": 500, "error": "text", "method": "PATCH", "path": "/entries"},
"add_lists": [{"project_id"?: "prj-taos", "title", "description"?}],
"add_entries": [{"list": "<title or id>", "text", "done"?, "status"?, "category"?}]}}
adds rows without a request (list ids lst-0001..., entry ids ent-0001...).
A seed starts the ids again, so a write still held from before it is answered 410
and changes nothing: it belongs to the test that sent it.
GET /__fake/projects adds {"list_reqs": [{method, path, body}]}.

handle() returns False for every path that is not under /api/projects/<id>/lists.
"""
import threading
import time

lk = threading.RLock()
L = {}
seeds = 0   # bumped by every seed; a held write from an older one is dropped


def seed():
    global seeds
    with lk:
        seeds += 1
        L.clear()
        L.update(lists={}, entries={}, reqs=[], lseq=0, eseq=0, hold_lists_ms=0,
                 hold_entries_ms=0, hold_write_ms=0, fail_next=None)


def _list(pid, title, description=""):
    L["lseq"] += 1
    lid = "lst-%04d" % L["lseq"]
    now = time.time() + L["lseq"] / 1000.0
    row = dict(id=lid, project_id=pid, title=title, description=description, status="active",
               created_by="usr_1", created_at=now, updated_at=now)
    L["lists"][lid] = row
    return row


def _entry(pid, lid, text, done=0, status="new", category=None, position=None, original_text=None):
    L["eseq"] += 1
    eid = "ent-%04d" % L["eseq"]
    now = time.time() + L["eseq"] / 1000.0
    if position is None:
        mine = [e["position"] for e in L["entries"].values() if e["list_id"] == lid and e["project_id"] == pid]
        position = max(mine) + 1 if mine else 0
    # original_text is the words as they were first made. An entry edited before keeps it, so the
    # page can show it later; a new entry has no original yet.
    row = dict(id=eid, list_id=lid, project_id=pid, text=text,
               original_text=text if original_text is None else original_text, category=category,
               status=status, done=1 if done else 0, author_kind="user", author_id="usr_1", edited_by=None,
               position=position, created_at=now, updated_at=now)
    L["entries"][eid] = row
    return row


def _find_list(key, pid):
    if key in L["lists"]:
        return key
    for lid, row in L["lists"].items():
        if row["title"] == key and row["project_id"] == pid:
            return lid
    return None


def control(b):
    c = b.get("lists")
    if not isinstance(c, dict):
        return
    with lk:
        if c.get("seed"):
            seed()
        for k in ("hold_lists_ms", "hold_entries_ms", "hold_write_ms"):
            if k in c:
                L[k] = int(c[k])
        if "fail_next" in c:
            L["fail_next"] = c["fail_next"]
        for n in c.get("add_lists", []):
            _list(n.get("project_id", "prj-taos"), n.get("title", ""), n.get("description", ""))
        for n in c.get("add_entries", []):
            pid = n.get("project_id", "prj-taos")
            lid = _find_list(n.get("list", ""), pid)
            if lid:
                _entry(pid, lid, n.get("text", ""), n.get("done", 0), n.get("status", "new"),
                       n.get("category"), n.get("position"), n.get("original_text"))


def stats():
    with lk:
        return {"list_reqs": list(L["reqs"])}


def _maybe_fail(h, verb, path, hold_write):
    with lk:
        fail = L.get("fail_next")
        if not (fail and fail.get("path", "") in path and fail.get("method", verb) == verb):
            return False
        L["fail_next"] = None
    if hold_write and verb != "GET":   # a refusal can be late too
        time.sleep(hold_write / 1000.0)
    h.send_json({"error": fail.get("error", "injected failure")}, fail.get("status", 500))
    return True


def _stale(h, asked):
    """Call with lk held, after a hold: True (and answered) if a seed came while the write waited."""
    if asked == seeds:
        return False
    h.send_json({"error": "reseeded"}, 410)
    return True


def _entries_of(pid, lid):
    rows = [dict(e) for e in L["entries"].values() if e["project_id"] == pid and e["list_id"] == lid]
    rows.sort(key=lambda e: (e["position"], e["created_at"]))
    return rows


def handle(h, verb, path, q, body):
    parts = [p for p in path.split("/") if p]
    if len(parts) < 4 or parts[0] != "api" or parts[1] != "projects" or parts[3] != "lists":
        return False
    pid = parts[2]
    rest = parts[4:]
    body = body if isinstance(body, dict) else {}
    with lk:
        L["reqs"].append(dict(method=verb, path=path, body=body))
        hold_lists = L["hold_lists_ms"]
        hold_entries = L["hold_entries_ms"]
        hold_write = L["hold_write_ms"]
        asked = seeds

    if _maybe_fail(h, verb, path, hold_write):
        return True

    if not rest:
        if verb == "GET":
            # a held answer carries the lists as they were when asked, as a slow answer does
            with lk:
                items = [dict(x) for x in L["lists"].values() if x["project_id"] == pid]
            if hold_lists:
                time.sleep(hold_lists / 1000.0)
            items.sort(key=lambda x: x["created_at"])
            h.send_json({"items": items})
            return True
        if verb == "POST":
            if hold_write:
                time.sleep(hold_write / 1000.0)
            with lk:
                if _stale(h, asked):
                    return True
                row = dict(_list(pid, str(body.get("title", "")), str(body.get("description", ""))))
            h.send_json(row)
            return True
        h.send_json({"detail": "Method Not Allowed"}, 405)
        return True

    lid = rest[0]
    with lk:
        lst = L["lists"].get(lid)
        lst = dict(lst) if lst and lst["project_id"] == pid else None
    if len(rest) == 1:
        if lst is None:
            h.send_json({"error": "not found"}, 404)
            return True
        if verb == "GET":
            h.send_json(lst)
            return True
        if verb == "PATCH":
            if hold_write:
                time.sleep(hold_write / 1000.0)
            with lk:
                if _stale(h, asked):
                    return True
                row = L["lists"].get(lid)
                for k in ("title", "description", "status"):
                    if body.get(k) is not None:
                        row[k] = body[k]
                row["updated_at"] = time.time()
                out = dict(row)
            h.send_json(out)
            return True
        if verb == "DELETE":
            if hold_write:
                time.sleep(hold_write / 1000.0)
            with lk:
                if _stale(h, asked):
                    return True
                L["lists"].pop(lid, None)
            h.send_json({"ok": True})
            return True
        h.send_json({"detail": "Method Not Allowed"}, 405)
        return True

    if rest[1] != "entries":
        return False
    if lst is None:
        h.send_json({"error": "list not found"}, 404)
        return True

    if len(rest) == 2:
        if verb == "GET":
            # a held answer carries what the list held when it was asked, as a slow answer does
            with lk:
                items = _entries_of(pid, lid)
            if hold_entries:
                time.sleep(hold_entries / 1000.0)
            h.send_json({"items": items})
            return True
        if verb == "POST":
            if hold_write:
                time.sleep(hold_write / 1000.0)
            with lk:
                if _stale(h, asked):
                    return True
                row = dict(_entry(pid, lid, str(body.get("text", "")), category=body.get("category"),
                                  position=body.get("position"), original_text=body.get("original_text")))
            h.send_json(row)
            return True
        h.send_json({"detail": "Method Not Allowed"}, 405)
        return True

    if len(rest) == 3 and rest[2] == "reorder" and verb == "POST":
        wanted = body.get("entries", [])
        with lk:
            ok = all(e.get("id") in L["entries"] and L["entries"][e["id"]]["list_id"] == lid
                     and L["entries"][e["id"]]["project_id"] == pid for e in wanted)
            if ok:
                for e in wanted:
                    L["entries"][e["id"]]["position"] = int(e.get("position", 0))
                    L["entries"][e["id"]]["updated_at"] = time.time()
        if not ok:
            h.send_json({"error": "reorder failed"}, 400)
            return True
        h.send_json({"ok": True})
        return True

    if len(rest) == 3:
        eid = rest[2]
        with lk:
            e = L["entries"].get(eid)
            found = e is not None and e["project_id"] == pid and e["list_id"] == lid
        if not found:
            h.send_json({"error": "not found"}, 404)
            return True
        if verb == "PATCH":
            if hold_write:
                time.sleep(hold_write / 1000.0)
            with lk:
                if _stale(h, asked):
                    return True
                e = L["entries"][eid]
                for k in ("text", "category", "status", "position"):
                    if body.get(k) is not None:
                        e[k] = body[k]
                if body.get("done") is not None:
                    e["done"] = 1 if body["done"] else 0
                e["edited_by"] = "usr_1"
                e["updated_at"] = time.time()
                out = dict(e)
            h.send_json(out)
            return True
        if verb == "DELETE":
            with lk:
                L["entries"].pop(eid, None)
            h.send_json({"ok": True})
            return True
        h.send_json({"detail": "Method Not Allowed"}, 405)
        return True
    return False
