#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fake controller for the Graphics cards & memory page: /api/gpu/devices and /api/gpu/placement.

Shapes follow tinyagentos/routes/gpu_placement.py and gpu_broker/api_views.py on dev. Control:
POST /__fake/config {"fixture": "<name>", "fail_put": <status or null>}; GET /__fake/calls (recorded writes).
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

FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures" / "gpu"
KINDS = ("app", "engine", "model")


class State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.load("two_mixed")
        self.fail_put = None

    def load(self, name: str) -> None:
        doc = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
        self.devices = doc["devices"]
        self.placements = {(p["kind"], p["id"]): p for p in doc.get("placements", [])}
        self.calls = []


STATE = State()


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

    def _subject(self, path: str):
        rest = path[len("/api/gpu/placement/"):]
        kind, _, sid = rest.partition("/")
        return kind, urllib.parse.unquote(sid)

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        with STATE.lock:
            if path == "/__fake/calls":
                return self._send(200, STATE.calls)
            if path == "/api/gpu/devices":
                return self._send(200, STATE.devices)
            if path == "/api/gpu/placement":
                return self._send(200, {"placements": list(STATE.placements.values())})
            if path.startswith("/api/gpu/placement/"):
                kind, sid = self._subject(path)
                return self._send(200, STATE.placements.get((kind, sid), {"kind": kind, "id": sid, "gpus": "any", "ram_limit_mib": None}))
        self._send(404, {"detail": "not found"})

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        body = self._body() or {}
        with STATE.lock:
            if path == "/__fake/config":
                if body.get("fixture"):
                    STATE.load(body["fixture"])
                if "fail_put" in body:
                    STATE.fail_put = body["fail_put"]
                return self._send(200, {"ok": True})
        self._send(404, {"detail": "not found"})

    def do_PUT(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        body = self._body()
        with STATE.lock:
            if path.startswith("/api/gpu/placement/"):
                kind, sid = self._subject(path)
                STATE.calls.append({"method": "PUT", "path": path, "body": body})
                if STATE.fail_put:
                    return self._send(STATE.fail_put, {"detail": "admin rights needed"})
                if kind not in KINDS:
                    return self._send(400, {"detail": f"kind must be one of {list(KINDS)}"})
                row = {"kind": kind, "id": sid, "gpus": body.get("gpus", "any"), "ram_limit_mib": body.get("ram_limit_mib")}
                STATE.placements[(kind, sid)] = row
                return self._send(200, row)
        self._send(404, {"detail": "not found"})

    def do_DELETE(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        with STATE.lock:
            if path.startswith("/api/gpu/placement/"):
                kind, sid = self._subject(path)
                STATE.calls.append({"method": "DELETE", "path": path, "body": None})
                if STATE.placements.pop((kind, sid), None) is None:
                    return self._send(404, {"detail": "no stored placement (it already reads as any card, no cap)"})
                return self._send(200, {"kind": kind, "id": sid, "cleared": True})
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
