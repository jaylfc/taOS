#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fake controller for the "Update everything" card: /api/updates/plan and actions.

Shapes follow tinyagentos/routes/cluster_update.py (cluster_update). Control:
POST /__fake/config {...}; GET /__fake/calls.
"""
from __future__ import annotations

import http.server
import json
import os
import sys
import threading
import time
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../testing'))
from fake_controller import end_with_parent  # tsk-rq3vxj: shared, defined once

DEFAULT_PREVIEW = {
    "target": {"commit": "new1111111111111111111111111111111111111", "branch": "main", "taosmd_commit": None, "date": "2026-12-30T10:00:00Z"},
    "devices": [
        {"device": "c1", "name": "This computer", "kind": "controller", "running": "old1111111111111111111111111111111111111", "running_date": "2026-12-29T10:00:00Z", "needed": True},
        {"device": "w1", "name": "Office", "kind": "worker", "running": "old1111111111111111111111111111111111111", "running_date": "2026-12-29T10:00:00Z", "needed": True},
    ],
    "not_paired": [],
}

STATE = {
    "plan": None,
    "active": False,
    "preview": json.loads(json.dumps(DEFAULT_PREVIEW)),
    "get_status": 200,
    "post_status": 200,
    "post_error": "error",
    "post_code": "error",
    "admin": True,
    "old_workers_first": False,
    "old_workers_done": False,
    "delay_ms": 0,       # actions
    "get_delay_ms": 0,   # looks
    "calls": [],
}
LOCK = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        return json.loads(raw) if raw else None

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        with LOCK:
            delay = int(STATE.get("get_delay_ms") or 0)
            if path == "/__fake/calls":
                return self._send(200, STATE["calls"])
            if path == "/api/updates/plan":
                STATE["calls"].append({"method": "GET", "path": path, "body": None})
                status = STATE["get_status"]
                plan = STATE["plan"]
                going = plan is not None and plan.get("status") in ("running", "paused", "waiting")
                preview = None if going else STATE["preview"]
        if path == "/api/updates/plan":
            if delay:
                time.sleep(delay / 1000.0)
            if status != 200:
                return self._send(status, {"detail": "error"})
            return self._send(200, {"plan": plan, "active": going, "preview": preview})
        self._send(404, {"detail": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self._body() or {}
        with LOCK:
            delay = int(STATE.get("delay_ms") or 0)
            if path == "/__fake/config":
                for k, v in body.items():
                    if k in STATE:
                        STATE[k] = v
                if body.get("reset_calls"):
                    STATE["calls"] = []
                if body.get("old_workers_first"):
                    STATE["old_workers_done"] = False
                return self._send(200, {"ok": True})
            STATE["calls"].append({"method": "POST", "path": path, "body": body})
            admin = STATE["admin"]
            post_status = STATE["post_status"]
            post_error = STATE.get("post_error", "error")
            post_code = STATE.get("post_code", "error")
            old_workers_first = STATE["old_workers_first"]
            old_workers_done = STATE["old_workers_done"]
            plan = STATE.get("plan")
            preview = STATE.get("preview")
            if not admin:
                response = (403, {"detail": "forbidden"})
            elif post_status != 200:
                response = (post_status, {"error": post_error, "code": post_code})
            elif path == "/api/updates/plan":
                if old_workers_first and not old_workers_done and not body.get("accept_old_workers_not_served"):
                    STATE["old_workers_done"] = True
                    response = (409, {"error": "While this update runs, workers that still have the earlier version cannot work. Start it only if that is all right.", "code": "old_workers_not_served"})
                else:
                    STATE["plan"] = STATE.get("plan_to_set") or STATE["plan"]
                    if STATE["plan"] is None:
                        STATE["plan"] = {
                            "id": "plan-1", "scope": "cluster", "status": "running", "reason": "", "stopping": False,
                            "started_by": "admin", "created_at": 1, "finished_at": None,
                            "target": preview["target"],
                            "devices": [
                                {"device": "c1", "name": "Controller", "kind": "controller", "state": "done", "reason": "", "running": "new111", "running_date": "2026-12-30T10:00:00Z", "attempt": 1, "started_at": 1, "done_at": 2, "went_back": None},
                            ],
                            "not_paired": [],
                        }
                    response = (202, {"plan": STATE["plan"], "created": True})
            elif path == "/api/updates/plan/retry":
                response = (200, {"plan": STATE["plan"]})
            elif path == "/api/updates/plan/leave-out":
                response = (200, {"plan": STATE["plan"]})
            elif path == "/api/updates/plan/stop":
                if STATE["plan"]:
                    STATE["plan"]["stopping"] = True
                response = (200, {"plan": STATE["plan"]})
            else:
                response = (404, {"detail": "not found"})
        if delay and path != "/__fake/config":
            time.sleep(delay / 1000.0)
        return self._send(response[0], response[1])


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    end_with_parent()  # tsk-rq3vxj: end with the test that started us
    srv = Server(("127.0.0.1", 0), Handler)
    print(f"LISTENING {srv.server_address[1]}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
