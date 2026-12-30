"""A real loopback HTTP + WebSocket server that behaves like a Store app
written for the root of its own origin (root-relative URLs everywhere,
no-referrer policy, gzip, several cookies). Tests run it on a free port in
the taOS safe range and send real traffic to it through the controller.
"""
from __future__ import annotations

import gzip
import json
import socket
import threading
import time

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket

PAGE = """<!DOCTYPE html>
<html><head>
<meta name="referrer" content="no-referrer">
<link rel="stylesheet" href="/static/app.css">
<link rel="icon" href='/static/favicon.png'>
<link rel="dns-prefetch" href="//cdn.example.com">
<script src="/static/app.js"></script>
<style>body { background: url(/img/bg.png) }</style>
</head><body>
<a href="/search?q=1">search</a> <a href="relative/page">rel</a>
<a href="https://example.com/x">ext</a> <a href="#top">frag</a>
<img srcset="/img/a.png 1x, /img/b.png 2x" src="/img/a.png">
<div style="background-image: url('/img/c.png')"></div>
<form action="/search" method="post"><input name="q"></form>
<script>var u = "/api/data"; el.href="/js-built";</script>
</body></html>"""

CSS = "@font-face { src: url(/fonts/f.woff2) } .x { background: url(\"../img/rel.png\") }"
JS = "console.log('app script ' + 'x'.repeat(600));"


class Upstream:
    """Counts hits and records what the app received, per path."""

    def __init__(self) -> None:
        self.hits: list[str] = []
        self.seen: dict[str, dict] = {}
        self.ws_hits = 0
        self.port = 0
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def _record(self, request) -> None:
        self.hits.append(request.url.path)
        self.seen[request.url.path] = {k.lower(): v for k, v in request.headers.items()}

    def app(self) -> Starlette:
        async def page(request: Request):
            self._record(request)
            resp = HTMLResponse(PAGE, headers={"Referrer-Policy": "no-referrer"})
            resp.raw_headers.append((b"set-cookie", b"app_sid=abc; Path=/; HttpOnly"))
            resp.raw_headers.append((b"set-cookie", b"app_pref=dark; Path=/settings"))
            resp.raw_headers.append((b"set-cookie", b"taos_session=forged; Path=/"))
            return resp

        async def css(request: Request):
            self._record(request)
            if "gzip" in request.headers.get("accept-encoding", ""):
                return Response(gzip.compress(CSS.encode()), media_type="text/css",
                                headers={"Content-Encoding": "gzip"})
            return Response(CSS, media_type="text/css")

        async def js(request: Request):
            self._record(request)
            if "gzip" in request.headers.get("accept-encoding", ""):
                return Response(gzip.compress(JS.encode()), media_type="application/javascript",
                                headers={"Content-Encoding": "gzip"})
            return Response(JS, media_type="application/javascript")

        async def search(request: Request):
            self._record(request)
            body = (await request.body()).decode()
            return JSONResponse({"method": request.method, "body": body})

        async def download(request: Request):
            self._record(request)
            return Response('<a href="/x">user file</a>', media_type="text/html",
                            headers={"Content-Disposition": 'attachment; filename="page.html"'})

        async def domain_cookie(request: Request):
            self._record(request)
            resp = Response("ok")
            resp.raw_headers.append((b"set-cookie", b"dc=1; Domain=127.0.0.1; Path=/"))
            return resp

        async def redirect_prefixed(request: Request):
            self._record(request)
            return Response(status_code=302, headers={"Location": "/apps/svc/landing"})

        async def echo(websocket: WebSocket):
            self.ws_hits += 1
            self.seen["ws"] = {k.lower(): v for k, v in websocket.headers.items()}
            proto = websocket.scope.get("subprotocols") or []
            await websocket.accept(subprotocol=proto[0] if proto else None)
            try:
                while True:
                    msg = await websocket.receive()
                    if msg["type"] == "websocket.disconnect":
                        break
                    if msg.get("text") is not None:
                        await websocket.send_text("echo:" + msg["text"])
                    elif msg.get("bytes") is not None:
                        await websocket.send_bytes(b"echo:" + msg["bytes"])
            except Exception:
                pass

        async def ws_headers(websocket: WebSocket):
            self.ws_hits += 1
            await websocket.accept()
            await websocket.send_text(json.dumps({k.lower(): v for k, v in websocket.headers.items()}))
            await websocket.close()

        return Starlette(routes=[
            Route("/", page),
            Route("/static/app.css", css),
            Route("/static/app.js", js),
            Route("/search", search, methods=["GET", "POST", "HEAD", "OPTIONS"]),
            Route("/go-prefixed", redirect_prefixed),
            Route("/download", download),
            Route("/domain-cookie", domain_cookie),
            WebSocketRoute("/socket", echo),
            WebSocketRoute("/deep/ws/path", ws_headers),
        ])

    def start(self) -> "Upstream":
        self.port = _free_safe_port()
        config = uvicorn.Config(self.app(), host="127.0.0.1", port=self.port,
                                log_level="error", lifespan="off")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + 60  # a busy machine is slow to start it
        while not self._server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("fake upstream did not start")
            time.sleep(0.02)
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=10)


def _free_safe_port() -> int:
    """A free loopback port in the taOS safe range 30000-32767."""
    import random
    ports = list(range(30000, 32768))
    random.shuffle(ports)
    for port in ports[:200]:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("no free port in 30000-32767")
