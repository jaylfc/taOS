#!/usr/bin/env python3
import json, os, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../testing'))
from fake_controller import end_with_parent  # tsk-rq3vxj: shared, defined once

STATE = {
    "prefs": {"home": None, "tempUnit": "C", "windUnit": "kmh"},
    "search": [],
    "search_status": 200,
    "forecast_status": 200,
    "forecast": None,
}

def j(handler, code, obj):
    body = json.dumps(obj).encode()
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)

class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/__control/state":
            return j(self, 200, STATE)
        if u.path == "/__control/set":
            return j(self, 400, {"error":"use POST"})
        if u.path == "/api/preferences/weather":
            return j(self, 200, STATE["prefs"])
        if u.path == "/v1/search":
            params = dict(parse_qs(u.query))
            STATE["last_search_query"] = params
            if params.get("language", [""]) != ["en"]:
                return j(self, 400, {"error":"bad language"})
            delay = STATE.get("search_delay", 0)
            if delay:
                import time; time.sleep(delay)
            if STATE["search_status"] != 200:
                return j(self, STATE["search_status"], {"error":"fail"})
            return j(self, 200, {"results": STATE["search"]})
        if u.path == "/v1/forecast":
            delay = STATE.get("forecast_delay", 0)
            if delay:
                import time; time.sleep(delay)
            if STATE["forecast_status"] != 200:
                return j(self, STATE["forecast_status"], {"error":"fail"})
            return j(self, 200, STATE["forecast"])
        return j(self, 404, {"error":"not found"})

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n) if n else b"{}"
        data = json.loads(body.decode() or "{}")
        if u.path == "/__control/set":
            STATE.update(data)
            return j(self, 200, {"ok": True})
        return j(self, 404, {"error":"not found"})

    def do_PUT(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(n) if n else b"{}"
        data = json.loads(body.decode() or "{}")
        if u.path == "/api/preferences/weather":
            STATE["prefs"] = data
            return j(self, 200, {"ok": True})
        return j(self, 404, {"error":"not found"})

class Threaded(HTTPServer):
    allow_reuse_address = True
    def process_request(self, request, client_address):
        t = threading.Thread(target=self.process_request_thread, args=(request, client_address), daemon=True)
        t.start()
    def process_request_thread(self, request, client_address):
        try:
            self.finish_request(request, client_address)
        except Exception:
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)

if __name__ == "__main__":
    end_with_parent()  # tsk-rq3vxj: end with the test that started us
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    srv = Threaded(("127.0.0.1", port), H)
    print(srv.server_port, flush=True)
    srv.serve_forever()
