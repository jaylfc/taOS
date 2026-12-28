# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Members tab's routes for the fake projects controller, over the member data of fake_members.py.
Shapes and refusals mirror the real routes:
  PATCH /api/projects/<id>/lead {"member_id": id | null}          (routes/projects.py set_project_lead)
  PATCH /api/projects/<id>/canvas/permissions/<member>            (routes/project_canvas.py set_canvas_permission:
        {"can_read_canvas"?, "can_edit_canvas"?}, 400 when neither is given)
  PATCH /api/agents/registry/<canonical_id> {"display_name"}       (routes/agent_registry.py patch_registry_entry)

Control (POST /__fake/projects): {"members_admin": {"lead_refused", "canvas_refused", "registry_refused": bool}}.
GET /__fake/projects adds {"admin_reqs": [...], "lead": <lead member id of prj-taos>}.
"""
import sys
import threading

lk = threading.RLock()
S = {}


def seed():
    with lk:
        S.clear()
        S.update(reqs=[], lead_refused=False, canvas_refused=False, registry_refused=False)


def control(b):
    with lk:
        S.update(b.get("members_admin") or {})


def stats():
    import fake_members
    with fake_members.lk:
        lead = next((m["member_id"] for m in fake_members.M["members"].get("prj-taos", []) if m.get("is_lead")), "")
    with lk:
        return {"admin_reqs": list(S.get("reqs", [])), "lead": lead}


def handle(h, verb, path, query, body):
    if verb != "PATCH":
        return False
    parts = [p for p in path.split("/") if p]
    lead = len(parts) == 4 and parts[:2] == ["api", "projects"] and parts[3] == "lead"
    canvas = len(parts) == 6 and parts[:2] == ["api", "projects"] and parts[3:5] == ["canvas", "permissions"]
    rename = len(parts) == 4 and parts[:3] == ["api", "agents", "registry"]
    if not (lead or canvas or rename):
        return False
    import fake_members
    main = sys.modules["__main__"]
    with lk:
        S["reqs"].append({"method": verb, "path": path, "body": body})
        refused = {k: S[k] for k in ("lead_refused", "canvas_refused", "registry_refused")}

    def answer(obj, status=200):
        h.send_json(obj, status)
        return True

    with fake_members.lk:
        if rename:
            if refused["registry_refused"]:
                return answer({"error": "not found"}, 404)   # the real route hides a refusal as this
            entry = next((r for r in fake_members.M["registry"] if r.get("canonical_id") == parts[3]), None)
            if entry is None:
                return answer({"error": "not found"}, 404)
            if str(body.get("display_name") or "").strip():
                entry["display_name"] = str(body["display_name"]).strip()
            return answer(dict(entry))
        pid = parts[2]
        rows = fake_members.M["members"].get(pid, [])
        if canvas:
            return _canvas(answer, rows, parts[5], body, refused["canvas_refused"])
        member = body.get("member_id")
        if refused["lead_refused"] or (member and not any(m["member_id"] == member for m in rows)):
            return answer({"error": "not found"}, 404)
        for m in rows:
            m["is_lead"] = 1 if m["member_id"] == member else 0
    # the members' lock is let go before the controller's own is taken
    with main.lk:
        for p in main.P["projects"]:
            if p["id"] == pid:
                p["lead_member_id"] = member
    return answer({"ok": True, "lead_member_id": member})


def _canvas(answer, rows, member, body, refused):
    if refused:
        return answer({"error": "forbidden", "message": "only the project owner or an admin may change canvas permissions"}, 403)
    flags = {k: body[k] for k in ("can_read_canvas", "can_edit_canvas") if body.get(k) is not None}
    if not flags:
        return answer({"error": "no permission field provided"}, 400)
    row = next((m for m in rows if m["member_id"] == member), None)
    if row is None:
        return answer({"error": "member not found"}, 404)
    row.update({k: int(bool(v)) for k, v in flags.items()})
    return answer({"ok": True, "agent_id": member, "can_read_canvas": bool(row.get("can_read_canvas")),
                   "can_edit_canvas": bool(row.get("can_edit_canvas"))})
