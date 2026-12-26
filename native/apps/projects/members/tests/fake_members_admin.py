# SPDX-License-Identifier: AGPL-3.0-or-later
"""Standalone fake controller for the Members admin tests (tst_projects_members_admin).

It owns exactly the routes this card's tab drives and answers False/404 for everything else, so it cannot
steal a route another tab needs:
  PATCH /api/projects/<id>/lead                      set or clear the lead (exclusive; refused stays refused)
  PATCH /api/projects/<id>/canvas/permissions/<agent> set canvas read/edit (edit without read is refused by the route)
  PATCH /api/agents/registry/<canonical_id>           rename an agent's display_name (refused is 409, changes nothing)
  GET  /api/agents/registry                          the registry (canonical id, handle, display_name, framework)
  GET  /api/agents                                   the agent directory
  POST /api/projects/<id>/members                    add a member (native|clone|human)
plus the reads the tab makes to know who it is and who owns the project (GET /api/projects/<id>, GET
/api/projects/<id>/members, GET /auth/me).

Control (POST /__fake/projects): {"seed": true}, {"lead_refused": bool}, {"canvas_refused": bool},
{"registry_refused": bool}, {"members_refused": bool}, {"agents_fails": bool}, {"fail_next": {...}},
{"unreachable": bool}, {"delay_ms": n}, {"forbid": [project ids]}.

GET /__fake/projects -> {"reqs": [{method, path, body}], "members": [...], "registry": [...], "lead": ...}
"""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tests"))
import fake_members  # noqa: E402  the shared member/invite data and its seed

lk = threading.RLock()
M = {}          # project id -> members list
REGISTRY = []
REQS = []
STATE = {"delay_ms": 0, "unreachable": False, "fail": None, "forbid": set()}
ADMIN = {"value": None}   # None = fall back to fake_members' seed; True = admin; False = not admin
OWNER = {"value": None}


def seed():
    with lk:
        M.clear()
        REGISTRY.clear()
        REQS.clear()
        STATE["delay_ms"] = 0
        STATE["unreachable"] = False
        STATE["fail"] = None
        STATE["forbid"] = set()
        ADMIN["value"] = None
        OWNER["value"] = None
        fake_members.seed()   # fills fake_members.M with the members/registry/invites
        with fake_members.lk:
            for pid, rows in fake_members.M["members"].items():
                M[pid] = [dict(r) for r in rows]
            REGISTRY.extend(dict(r) for r in fake_members.M["registry"])


def control(b):
    with lk:
        if b.get("seed"):
            seed()
        if "lead_refused" in b:
            STATE["lead_refused"] = bool(b["lead_refused"])
        if "canvas_refused" in b:
            STATE["canvas_refused"] = bool(b["canvas_refused"])
        if "registry_refused" in b:
            STATE["registry_refused"] = bool(b["registry_refused"])
        if "members_refused" in b:
            STATE["members_refused"] = bool(b["members_refused"])
        if "agents_fails" in b:
            STATE["agents_fails"] = bool(b["agents_fails"])
        if "unreachable" in b:
            STATE["unreachable"] = bool(b["unreachable"])
        if "delay_ms" in b:
            STATE["delay_ms"] = int(b["delay_ms"])
        if "fail_next" in b:
            STATE["fail"] = dict(b["fail_next"]) if b["fail_next"] else None
        if "forbid" in b:
            STATE["forbid"] = set(b["forbid"])
        if "admin" in b:
            ADMIN["value"] = b["admin"]
        if "owner" in b:
            OWNER["value"] = dict(b["owner"])


def is_admin():
    if ADMIN["value"] is not None:
        return ADMIN["value"]
    with fake_members.lk:
        return fake_members.M.get("admin") is True


def owner_of(project):
    if OWNER["value"] and project["id"] in OWNER["value"]:
        return OWNER["value"][project["id"]]
    with fake_members.lk:
        return fake_members.M.get("owner", {}).get(project["id"], project["user_id"])


def _member(project_id, member_id):
    with lk:
        return next((m for m in M.get(project_id, []) if m["member_id"] == member_id), None)


def _put_member(project_id, member_id, **fields):
    with lk:
        rows = M.setdefault(project_id, [])
        for m in rows:
            if m["member_id"] == member_id:
                m.update(fields)
                return dict(m)
        raise KeyError(member_id)


def _find_registry(cid):
    with lk:
        return next((r for r in REGISTRY if r.get("canonical_id") == cid), None)


def refuse(path):
    if path in STATE["forbid"]:
        return 403, {"error": "forbidden"}
    fail = STATE["fail"]
    if fail and fail.get("path", "") in path and not (path.endswith("/events") and not fail.get("events")):
        if fail.get("times", 1) > 0:
            fail["times"] = fail.get("times", 1) - 1
            return fail.get("status", 500), {"error": fail.get("error", "injected failure")}
    return None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    # -- plumbing -----------------------------------------------------------------------------
    def body(self):
        n = int(self.headers.get("Content-Length", 0))
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n))
        except Exception:
            return {}

    def send_json(self, obj, status=200):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass

    def route(self, verb):
        path = self.path.split("?")[0]
        body = self.body() if verb != "GET" else {}
        with lk:
            REQS.append({"method": verb, "path": path, "body": body})
        delay = STATE["delay_ms"]
        if delay:
            time.sleep(delay / 1000.0)
        if STATE["unreachable"]:
            try:
                self.connection.shutdown(2)
            except OSError:
                pass
            return
        refused = refuse(path)
        if refused:
            status, payload = refused
            return self.send_json(payload, status)

        parts = [p for p in path.split("/") if p]

        # ---- the reads the tab makes to know who it is and what it manages --------------------------
        if path == "/auth/me":
            me = {"user": {"id": "usr_1", "is_admin": is_admin()}}
            return self.send_json(me)

        if path == "/api/agents/registry" and verb == "GET":
            if STATE.get("agents_fails"):
                return self.send_json({"error": "agents offline"}, 500)
            return self.send_json({"items": list(REGISTRY)})

        if path == "/api/agents" and verb == "GET":
            if STATE.get("agents_fails"):
                return self.send_json({"error": "agents offline"}, 500)
            return self.send_json(list(REGISTRY))

        if len(parts) >= 3 and parts[:2] == ["api", "projects"]:
            project_id = parts[2]
            with lk:
                known = project_id in M or project_id == "prj-taos"
            if not known:
                return self.send_json({"error": "not found"}, 404)
            if project_id in STATE["forbid"]:
                return self.send_json({"error": "forbidden"}, 403)
            project = {"id": project_id, "user_id": owner_of({"id": project_id, "user_id": "usr_1"}),
                       "lead_member_id": self._lead(project_id)}
            rest = parts[3:]
            if verb == "GET" and not rest:
                project["members"] = [dict(m) for m in M.get(project_id, [])]
                return self.send_json(project)
            if verb == "GET" and rest == ["members"]:
                return self.send_json({"items": [dict(m) for m in M.get(project_id, [])]})
            if verb == "PATCH" and rest == ["lead"]:
                member_id = body.get("member_id")
                if STATE.get("lead_refused"):
                    return self.send_json({"error": "not found"}, 404)
                if not member_id:
                    with lk:
                        for m in M.get(project_id, []):
                            m["is_lead"] = 0
                            m["role"] = "member"
                    return self.send_json({"ok": True, "lead_member_id": None})
                with lk:
                    try:
                        _put_member(project_id, member_id, is_lead=1, role="lead")
                    except KeyError:
                        return self.send_json({"error": "not found"}, 404)
                    for m in M.get(project_id, []):
                        if m["member_id"] != member_id and m.get("is_lead"):
                            m["is_lead"] = 0
                            m["role"] = "member"
                return self.send_json({"ok": True, "lead_member_id": member_id})
            if verb == "PATCH" and len(rest) == 3 and rest[0] == "canvas" and rest[1] == "permissions":
                agent = rest[2]
                if STATE.get("canvas_refused"):
                    return self.send_json({"error": "only the project owner or an admin may change canvas permissions"}, 403)
                row = _member(project_id, agent)
                if row is None:
                    return self.send_json({"error": "member not found"}, 404)
                if "read" in body:
                    row["can_read_canvas"] = bool(body["read"])
                if "edit" in body:
                    row["can_edit_canvas"] = bool(body["edit"])
                return self.send_json({"ok": True, "agent_id": agent,
                                       "can_read_canvas": bool(row.get("can_read_canvas")),
                                       "can_edit_canvas": bool(row.get("can_edit_canvas"))})
            if verb == "POST" and rest == ["members"]:
                if STATE.get("members_refused"):
                    return self.send_json({"error": "not found"}, 404)
                kind = body.get("mode", "native")
                member_id = body.get("member_id") or body.get("agent_id")
                if kind not in ("native", "clone", "human"):
                    return self.send_json({"error": "mode must be native|clone|human"}, 400)
                if kind != "human" and not _find_registry(member_id):
                    return self.send_json({"error": "not found"}, 404)
                with lk:
                    if not any(m["member_id"] == member_id for m in M.get(project_id, [])):
                        _put_member(project_id, member_id, member_kind=kind, role="member", is_lead=0, added_at=time.time())
                return self.send_json({"ok": True, "member_id": member_id})
            return self.send_json({"error": "not found"}, 404)

        if verb == "PATCH" and len(parts) >= 4 and parts[:3] == ["api", "agents", "registry"]:
            cid = parts[-1]
            if STATE.get("registry_refused"):
                return self.send_json({"error": "the registry is not accepting changes right now"}, 409)
            entry = _find_registry(cid)
            if entry is None:
                return self.send_json({"error": "not found"}, 404)
            if "display_name" in body and str(body["display_name"]).strip():
                entry["display_name"] = str(body["display_name"]).strip()
            return self.send_json(entry)

        if path == "/__fake/projects":
            if verb == "GET":
                with lk:
                    lead = None
                    for m in M.get("prj-taos", []):
                        if m.get("is_lead"):
                            lead = m["member_id"]
                return self.send_json({"reqs": list(REQS),
                                       "members": M.get("prj-taos", []),
                                       "registry": list(REGISTRY),
                                       "lead": lead})
            control(body)
            return self.send_json({"ok": True})

        # Nothing else is ours: a plain 404 so a greedy fake never answers another tab's route.
        return self.send_json({"error": "not found"}, 404)

    def _lead(self, project_id):
        with lk:
            for m in M.get(project_id, []):
                if m.get("is_lead"):
                    return m["member_id"]
        return None

    def do_PATCH(self):
        self.route("PATCH")

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    seed()
    ThreadingHTTPServer.daemon_threads = True
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print("LISTENING %d" % srv.server_address[1], flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()