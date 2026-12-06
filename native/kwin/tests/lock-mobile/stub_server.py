#!/usr/bin/python3 -I
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stub of the taOS controller routes the phone lock reads, for tests/lock-mobile.

Serves fixture JSON for the five /auth/lock-* routes on 127.0.0.1:PORT. A test steers each route with
GET /__mode?route=weather&mode=500body (modes: ok, 500, 500body, 403, 404, timeout, garbage, empty) and reads
what the lock sent with GET /__log. The torch POST follows the real route's guard: loopback plus either an
X-taOS-Console header or a JSON content type, a body {"on": bool}, else 403 or 400.
"""
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

WEATHER = {"place": "Liverpool", "temp": 10.4, "feels": 8.0, "label": "Partly cloudy", "icon": "partly",
           "wind": 6.2, "high": 11.0, "low": 8.0, "units": {"temperature": "celsius", "wind": "mph"}}
WIDGETS = {"agents": [
    {"name": "taOS Agent", "framework": "hermes", "status": "Idle", "avatar": "/static/taos-logo.png", "system": True},
    {"name": "dave", "framework": "openclaw", "status": "Stopped", "avatar": "/auth/lock-avatar/dave"},
    {"name": "Mia Chen", "status": "Writing the weekly summary"},
], "agent_total": 3, "agent_running": 1, "tasks": [], "task_total": 0, "threads": False}
NOTIFS = {"groups": [{"source": "mail", "app": "Mail", "items": [
    {"title": "Invoice 4471", "text": "Payment received", "at": 1}, {"title": "Re: Pi order", "text": "Shipped today", "at": 2}]}],
    "demo": True}
STATS = {"cpu_percent": 23.0, "cpu_cores": 8, "memory": {"used_kb": 3145728, "total_kb": 8388608, "percent": 37.5},
         "gpu": {"freq_hz": 400000000, "max_freq_hz": 800000000}, "dsps": [{"name": "cdsp", "state": "running"}]}
ROUTES = {"widgets": WIDGETS, "weather": WEATHER, "notifications": NOTIFS, "stats": STATS}
state = {"mode": {}, "log": [], "torch": False}
lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/__mode":
            with lock:
                state["mode"][q["route"][0]] = q["mode"][0]
            return self.send(200, "{}")
        if u.path == "/__reset":
            with lock:
                state["mode"].clear(); state["log"].clear(); state["torch"] = False
            return self.send(200, "{}")
        if u.path == "/__log":
            with lock:
                return self.send(200, json.dumps(state["log"]))
        with lock:
            state["log"].append({"method": "GET", "path": u.path})
        if not u.path.startswith("/auth/lock-"):
            return self.send(404, '{"error":"not found"}')
        route = u.path[len("/auth/lock-"):]
        mode = state["mode"].get(route, "ok")
        if mode == "timeout":
            time.sleep(3)
            mode = "ok"
        if mode in ("403", "404", "500"):
            return self.send(int(mode), json.dumps({"error": "nope"}))
        if mode == "garbage":
            return self.send(200, "<html>not json")
        if mode == "empty":
            return self.send(200, "{}")
        if route == "torch":
            return self.send(200, json.dumps({"on": state["torch"], "level": 1 if state["torch"] else 0, "max": 255}))
        if route not in ROUTES:
            return self.send(404, '{"error":"not found"}')
        if mode == "500body":
            return self.send(500, json.dumps(ROUTES[route]))
        return self.send(200, json.dumps(ROUTES[route]))

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode() if n else ""
        entry = {"method": "POST", "path": u.path, "body": raw,
                 "console": self.headers.get("X-taOS-Console", ""), "ctype": self.headers.get("Content-Type", "")}
        with lock:
            state["log"].append(entry)
        if u.path != "/auth/lock-torch":
            return self.send(404, "{}")
        if not entry["console"].strip() and entry["ctype"].split(";")[0].strip().lower() != "application/json":
            return self.send(403, '{"error":"console header required"}')
        try:
            want = json.loads(raw).get("on")
        except Exception:
            want = None
        if not isinstance(want, bool):
            return self.send(400, '{"error":"on required"}')
        with lock:
            if state["mode"].get("torch") == "404":
                return self.send(404, '{"error":"no torch"}')
            state["torch"] = want
        return self.send(200, json.dumps({"on": want, "level": 1 if want else 0, "max": 255}))


if __name__ == "__main__":
    port = int(sys.argv[1])
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
