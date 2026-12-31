#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fake controller for the screensaver rows (Settings > Lock and screen > Screensaver):
GET /api/settings/cluster-sso/savers and PUT /api/settings/cluster-sso/savers/{node_did}/{local_uid}.

Shapes follow tinyagentos/routes/saver_settings.py on dev. Control:
POST /__fake/config {"savers": [...], "fail_put": <status or null>}; GET /__fake/calls (recorded writes).
"""
from __future__ import annotations

import http.server
import json
import os
import pathlib
import socketserver
import sys
import threading
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../testing'))
from fake_controller import end_with_parent  # tsk-rq3vxj: shared, defined once

STATE_LOCK = threading.Lock()
STATE = {"savers": [], "fail_put": None, "calls": []}


def _view(row: dict) -> dict:
    parts = row["node_did"].split(":")
    return {
        "node_did": row["node_did"],
        "computer": parts[1] if len(parts) == 3 else row["node_did"],
        "local_uid": row["local_uid"],
        "shown": row["shown"] == 1,
        "open_level": row["open_level"],
        "locked_level": row["locked_level"],
        "last_seen": row.get("last_seen", 0),
    }


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002 - quiet
        pass

    def _send(self, code: int, obj) -> None:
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

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        with STATE_LOCK:
            if path == "/__fake/calls":
                return self._send(200, STATE["calls"])
            if path == "/api/settings/cluster-sso/savers":
                return self._send(200, {"savers": [_view(r) for r in STATE["savers"]]})
        self._send(404, {"detail": "not found"})

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        body = self._body() or {}
        with STATE_LOCK:
            if path == "/__fake/config":
                if "savers" in body:
                    STATE["savers"] = body["savers"]
                if "fail_put" in body:
                    STATE["fail_put"] = body["fail_put"]
                if body.get("reset"):
                    STATE["savers"] = []
                    STATE["fail_put"] = None
                    STATE["calls"] = []
                return self._send(200, {"ok": True})
        self._send(404, {"detail": "not found"})

    def do_PUT(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        body = self._body() or {}
        with STATE_LOCK:
            if path.startswith("/api/settings/cluster-sso/savers/"):
                rest = path[len("/api/settings/cluster-sso/savers/"):]
                node_did, _, uid_s = rest.partition("/")
                local_uid = int(uid_s) if uid_s.isdigit() else -1
                STATE["calls"].append({"method": "PUT", "path": path, "body": body})
                if STATE["fail_put"]:
                    return self._send(STATE["fail_put"], {"detail": "admin rights needed"})
                for row in STATE["savers"]:
                    if row["node_did"] == node_did and row["local_uid"] == local_uid:
                        for k in ("shown", "open_level", "locked_level"):
                            if k in body:
                                row[k] = body[k]
                        return self._send(200, _view(row))
                return self._send(404, {"error": "not_found"})
        self._send(404, {"detail": "not found"})


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def main() -> None:
    end_with_parent()  # tsk-rq3vxj: end with the test that started us
    srv = Server(("127.0.0.1", 0), Handler)
    sys.stdout.write(f"LISTENING {srv.server_address[1]}\n")
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
