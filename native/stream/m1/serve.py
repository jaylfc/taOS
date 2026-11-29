#!/usr/bin/env python3
"""Serve the M1 iPhone check page and log each POSTed report as one JSON line.
Usage: serve.py BIND_ADDR PORT REPORT_FILE   (bind a private LAN address, never 0.0.0.0)"""
import http.server, json, os, sys, time
bind, port, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
here = os.path.dirname(os.path.abspath(__file__))
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k): super().__init__(*a, directory=here, **k)
    def do_POST(self):
        if self.path.rstrip("/").endswith("report"):
            n = min(int(self.headers.get("Content-Length", 0) or 0), 65536)
            body = self.rfile.read(n).decode(errors="replace")
            with open(out, "a") as f:
                f.write(json.dumps({"rx": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "peer": self.client_address[0], "body": body}) + "\n")
            self.send_response(204); self.end_headers(); return
        self.send_response(404); self.end_headers()
http.server.ThreadingHTTPServer((bind, port), H).serve_forever()
