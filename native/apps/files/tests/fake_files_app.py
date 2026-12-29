#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The foundation's fake controller with the routes the Files app reads. All data is made up.
Shapes: routes/cluster.py, cluster_identity.py, photos_location.py, shared_folders.py, projects.py,
agents.py, user_workspace.py, agent_workspace.py, project_files.py.
Control: POST /__fake/files with any of
  {"seed": true}                     back to the seeded state, no recorded requests
  {"down": true}                     close every connection without an answer
  {"status": {path: code}}           answer paths that start with `path` with that status
  {"hold": {"path": p, "ms": n}}     answer the next matching request n ms late, with what it held when asked
  {"set": {key: value}}              replace workers, locations, shared, projects, agents or one of files
  {"sitting": {...}}                 as in fake_controller.set_sitting
GET /__fake/files -> {"reqs": [{method, path, query, body}]}.
"""
import copy
import json
import os
import sys
import time
from urllib.parse import unquote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402

S = {}


def entry(name, size=3, is_dir=False, path=None):
    return {"name": name, "path": path or name, "is_dir": is_dir, "size": size, "modified": 1700000000.0}


def worker(name, status="online", kind="worker", **extra):
    row = {"name": name, "status": status, "kind": kind, "last_heartbeat": 1700000000.0,
           "url": "http://%s.invalid:7000" % name, "worker_url": "http://%s.invalid:7001" % name,
           "host_lan_ip": "lan-%s.invalid" % name, "platform": "linux"}
    row.update(extra)
    return row


def seed():
    S.clear()
    S.update(down=False, status={}, hold=None, reqs=[],
             workers=[worker("local", platform="local"), worker("bench"), worker("attic", status="offline")],
             locations=[{"id": "photos", "label": "Photos"}],
             shared=[{"id": 1, "name": "Family", "description": "", "owner_type": "global", "owner_name": ""}],
             projects={"items": [{"id": "prj-1", "name": "Bakery Game", "slug": "bakery"}]},
             agents=[{"name": "mira", "display_name": "Mira"}],
             files={"workspace": [entry("desk.txt"), entry("plans", is_dir=True, size=0)],
                    "workspace/plans": [entry("inner.txt", path="plans/inner.txt")],
                    "agent": [entry("notes.md")], "project": [entry("board.md")],
                    "photos": [entry("cat.png", size=2048)],
                    "shared": [{"name": "list.txt", "size_mb": 0.5, "modified": 1700000000.0}]})


class H(fc.H):
    def route(self, verb):
        path = self.path.partition("?")[0]
        if S["down"] and not path.startswith("/__fake/"):
            self.close_connection = True
            return
        return super().route(verb)

    def control(self, verb, path):
        if path != "/__fake/files":
            return super().control(verb, path)
        with fc.lock:
            if verb == "GET":
                return self.send_json({"reqs": S["reqs"]})
            b = self.body()
            if b.get("seed"):
                seed()
                fc.state["identity"] = fc.state["this_computer"] = None
            for k in ("down", "status", "hold"):
                if k in b:
                    S[k] = b[k]
            for k, v in b.get("set", {}).items():
                (S["files"] if k in S["files"] else S)[k] = v
            if "sitting" in b:
                fc.set_sitting(b["sitting"])
        self.send_json({"ok": True})

    def _key(self, path, query):
        sub = unquote(query.get("path", ""))
        if path == "/api/workspace/files":
            return "workspace/" + sub if sub else "workspace"
        if path == "/api/agents/mira/workspace/files":
            return "agent"
        if path == "/api/projects/bakery/files":
            return "project"
        if path == "/api/photos/files":
            return "photos"
        if path == "/api/shared-folders/Family/files":
            return "shared"
        return None

    def _answer(self, verb, path, query):
        """Records the request. True when a knob answered it."""
        with fc.lock:
            S["reqs"].append({"method": verb, "path": path, "query": query, "body": self.body()})
            code = next((c for p, c in S["status"].items() if path.startswith(p)), None)
        if code:
            self.send_json({"detail": "injected"}, code)
            return True
        return False

    def _held(self, path, answer):
        hold = S["hold"]
        if hold and path.startswith(hold["path"]):
            S["hold"] = None
            answer = copy.deepcopy(answer)
            time.sleep(hold["ms"] / 1000.0)
        return self.send_json(answer)

    def r_GET(self, path, q):
        if path == "/auth/me":
            return super().r_GET(path, q)
        if self._answer("GET", path, q):
            return
        if path.endswith("/files/watch"):
            return self._watch(path[: -len("/watch")], q)
        lists = {"/api/cluster/workers": "workers", "/api/files/locations": "locations",
                 "/api/shared-folders": "shared", "/api/projects": "projects", "/api/agents": "agents"}
        if path in lists:
            rows = S[lists[path]]
            if path == "/api/cluster/workers":
                rows = [dict(r, **fc.ids(r["name"])) for r in rows]
            return self._held(path, rows)
        if path == "/api/cluster/this-computer":
            return super().r_GET(path, q)
        key = self._key(path, q)
        if key is not None:
            return self._held(path, S["files"].get(key, []))
        if path.endswith("/stats"):
            return self.send_json({"total_files": 1, "total_size": 3})
        self.send_json({"detail": "Not Found"}, 404)

    def _watch(self, path, q):
        key = self._key(path, q)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        last, beat = None, time.time()
        try:
            while not S["down"]:
                now = json.dumps(S["files"].get(key, []))
                if now != last:
                    last = now
                    self.wfile.write(("data: %s\n\n" % now).encode())
                    self.wfile.flush()
                elif time.time() - beat > 1:
                    beat = time.time()
                    self.wfile.write(b": beat\n\n")
                    self.wfile.flush()
                time.sleep(0.03)
        except OSError:
            pass

    def r_POST(self, path, q):
        if self._answer("POST", path, q):
            return
        if path in ("/api/workspace/rename", "/api/workspace/copy", "/api/workspace/mkdir",
                    "/api/projects/bakery/mkdir", "/api/agents/mira/workspace/mkdir"):
            return self._held(path, {"status": "ok"})
        self.send_json({"detail": "Not Found"}, 404)

    def r_DELETE(self, path, q):
        if self._answer("DELETE", path, q):
            return
        self.send_json({"status": "deleted"})


if __name__ == "__main__":
    fc.reset()
    seed()
    fc.H = H
    fc.main()
