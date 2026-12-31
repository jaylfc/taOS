#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fake taOS GPU controller for tst_taostask_engine and tst_taostask_ui."""
from __future__ import annotations

import http.server
import json
import os
import pathlib
import queue
import socketserver
import sys
import threading
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../testing'))
from fake_controller import end_with_parent  # tsk-rq3vxj: shared, defined once

FIXTURE_PATH = pathlib.Path(__file__).resolve().parent / "fixtures" / "image_swap_cycle.json"


class State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        doc = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        self.devices = doc.get("devices", [])
        self.jobs = doc.get("jobs", [])
        self.placements = doc.get("placements", [])
        self.config = doc.get("config", {})
        self.events = doc.get("events", [])
        self.reqs: list[dict] = []
        self.stream_total = 0
        self.stream_queues: list[queue.Queue] = []
        self.bump_status = 200
        self.cancel_status = 200
        self.bump_gate = threading.Event()
        self.bump_gate.set()
        self.fallback_404 = False
        self.queue_status = 200
        self.is_admin = True


STATE = State()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        pass

    def _send_json(self, code: int, obj) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> dict:
        n = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(n) if n > 0 else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def _record(self, method: str, path: str, body=None) -> None:
        with STATE.lock:
            STATE.reqs.append({"method": method, "path": path, "body": body})

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if path == "/__fake/gpu":
            with STATE.lock:
                self._send_json(200, {
                    "reqs": list(STATE.reqs),
                    "stream_total": STATE.stream_total,
                    "open_streams": len(STATE.stream_queues),
                })
            return

        if path == "/api/gpu/stream":
            with STATE.lock:
                if STATE.fallback_404:
                    self._send_json(404, {"error": "not found"})
                    return
                q: queue.Queue = queue.Queue()
                STATE.stream_queues.append(q)
                STATE.stream_total += 1
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
                while True:
                    try:
                        item = q.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    if item is None:
                        self.close_connection = True
                        break
                    ev = item.get("event", "event")
                    data = json.dumps(item.get("data", {}))
                    frame = f"event: {ev}\ndata: {data}\n\n".encode("utf-8")
                    self.wfile.write(frame)
                    self.wfile.flush()
            except Exception:
                pass
            finally:
                with STATE.lock:
                    if q in STATE.stream_queues:
                        STATE.stream_queues.remove(q)
            return

        if path == "/api/os/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            try:
                self.wfile.write(b": os-events\n\n")
                self.wfile.flush()
                q_os: queue.Queue = queue.Queue()
                with STATE.lock:
                    STATE.stream_queues.append(q_os)
                while True:
                    item = q_os.get()
                    if item is None:
                        self.close_connection = True
                        break
            except Exception:
                pass
            return

        self._record("GET", path)

        if path == "/api/auth/me":
            with STATE.lock:
                self._send_json(200, {"id": "u1", "role": "admin" if STATE.is_admin else "user", "is_admin": STATE.is_admin})
            return

        if path == "/api/gpu/devices":
            with STATE.lock:
                if STATE.fallback_404:
                    self._send_json(404, {"error": "not found"})
                    return
                self._send_json(200, {"devices": STATE.devices})
            return

        if path == "/api/gpu/jobs":
            with STATE.lock:
                if STATE.fallback_404:
                    self._send_json(404, {"error": "not found"})
                    return
                if STATE.queue_status != 200:
                    self._send_json(STATE.queue_status, {"error": "queue status"})
                    return
                self._send_json(200, {"jobs": STATE.jobs})
            return

        if path == "/api/gpu/queue":
            with STATE.lock:
                if STATE.queue_status != 200:
                    self._send_json(STATE.queue_status, {"error": "queue status"})
                    return
                self._send_json(200, {"devices": STATE.devices, "jobs": STATE.jobs})
            return

        if path == "/api/gpu/queue/events":
            with STATE.lock:
                self._send_json(200, {"events": STATE.events[:2]})
            return

        if path == "/api/gpu/placement":
            with STATE.lock:
                self._send_json(200, {"placements": STATE.placements})
            return

        if path == "/api/gpu/queue/config":
            with STATE.lock:
                self._send_json(200, STATE.config)
            return

        self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        body = self._read_body()

        if path == "/__fake/gpu":
            with STATE.lock:
                if body.get("reset"):
                    old = list(STATE.stream_queues)
                    STATE.reset()
                    for q in old:
                        q.put(None)
                if "bump_status" in body:
                    STATE.bump_status = int(body["bump_status"])
                if body.get("hold_bump"):
                    STATE.bump_gate.clear()
                if body.get("release_bump"):
                    STATE.bump_gate.set()
                if "cancel_status" in body:
                    STATE.cancel_status = int(body["cancel_status"])
                if "fallback_404" in body:
                    STATE.fallback_404 = bool(body["fallback_404"])
                if "queue_status" in body:
                    STATE.queue_status = int(body["queue_status"])
                if "is_admin" in body:
                    STATE.is_admin = bool(body["is_admin"])
                if body.get("drop_streams"):
                    for q in list(STATE.stream_queues):
                        q.put(None)
                if "push" in body:
                    for q in list(STATE.stream_queues):
                        q.put(body["push"])
            self._send_json(200, {"ok": True})
            return

        self._record("POST", path, body)

        if path.startswith("/api/gpu/jobs/") and path.endswith("/bump"):
            with STATE.lock:
                gate = STATE.bump_gate
            gate.wait(timeout=5.0)
            with STATE.lock:
                code = STATE.bump_status
            if code != 200:
                self._send_json(code, {"error": "refused"})
                return
            self._send_json(200, {"ok": True})
            return

        if path == "/api/images/generate":
            self._send_json(200, {"id": "job_retry_001"})
            return

        self._send_json(404, {"error": "not found"})

    def do_PUT(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        body = self._read_body()
        self._record("PUT", path, body)
        if path.startswith("/api/gpu/placement/") or path == "/api/gpu/queue/config":
            self._send_json(200, {"ok": True})
            return
        self._send_json(404, {"error": "not found"})

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        self._record("DELETE", path)
        if path.startswith("/api/images/jobs/") or path.startswith("/api/gpu/jobs/"):
            with STATE.lock:
                code = STATE.cancel_status
            if code != 200:
                self._send_json(code, {"error": "refused"})
                return
            self._send_json(200, {"ok": True})
            return
        if path.startswith("/api/gpu/placement/"):
            self._send_json(200, {"ok": True})
            return
        self._send_json(404, {"error": "not found"})


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> None:
    end_with_parent()  # tsk-rq3vxj: end with the test that started us
    srv = Server(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    sys.stdout.write(f"LISTENING {port}\n")
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
