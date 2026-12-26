# SPDX-License-Identifier: AGPL-3.0-or-later
"""Canvas elements, the per-project stream and the snapshot stubs for the fake
projects controller. Shapes mirror tinyagentos/routes/project_canvas.py
(list_canvas_elements with ?element_id, the element routes and canvas/stream)
and tinyagentos/projects/canvas/render.py (the short label for each kind) on
origin/dev.

Control (POST /__fake/projects): {"canvas": {"seed": true|false,
"elements": [...], "fail_next": {"status": n, "error": "text", "path": "/x"},
"delay_ms": n, "drop": true}}: seed replaces the elements and ends every open
stream (engines reconnect and refetch); fail_next refuses the next matching
request once; delay_ms delays every canvas route; drop closes every open
stream. GET /__fake/projects adds {"canvas_reqs": [...]}.

A path this plugin does not own returns False: the fake asks every tab's
plugin and the first answer wins, so a greedy fake breaks other tabs.
"""
import base64
import json
import queue
import select
import threading
import time

lk = threading.RLock()
M = {}

# A 1x1 PNG: the snapshot routes are stubs this card never calls.
PNG_PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADklEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def seed():
    with lk:
        M.clear()
        now = time.time()
        M.update(
            elements={
                "prj-taos": [
                    dict(id="el-zeta", kind="note", payload={"text": "Review the spec"}, author="taos-dev",
                         x=120, y=140, w=260, h=150, rotation=0, z_index=3, element_id=None),
                    dict(id="el-alpha", kind="text", payload={"text": "Open the canvas"}, author="hognek",
                         x=440, y=140, w=340, h=220, rotation=0, z_index=1, element_id=None),
                    dict(id="el-beta", kind="link", payload={"url": "https://taos.my/spec", "title": "The spec"},
                         author="taos-dev", x=120, y=360, w=300, h=90, rotation=5, z_index=2, element_id=None),
                    dict(id="el-ghost", kind="frobnicator", payload={}, author="agent-x",
                         x=900, y=140, w=180, h=60, rotation=0, z_index=0, element_id=None),
                ]
            },
            streams={}, fail=None, delay_ms=0, epoch=0, reqs=[],
        )


def control(b):
    c = b.get("canvas")
    if not c:
        return
    pid = c.get("project_id", "prj-taos")
    with lk:
        if c.get("seed"):
            seed()
        if "elements" in c:
            M["elements"][pid] = [dict(e) for e in c["elements"]]
            M["epoch"] += 1
            for q in list(M["streams"].get(pid, [])):
                q.put(None)   # poison: every stream loop ends, engines reconnect and refetch
        if "fail_next" in c:
            M["fail"] = dict(c["fail_next"]) if c["fail_next"] else None
        if "delay_ms" in c:
            M["delay_ms"] = int(c["delay_ms"])
        if c.get("drop"):
            M["epoch"] += 1
            for q in list(M["streams"].values()):
                q.put(None)   # poison: every stream loop ends
    ev = c.get("event")
    if ev:
        publish(b.get("project_id", "prj-taos"), ev.get("kind", ""), ev.get("payload", {}))


def stats():
    with lk:
        return {"canvas_reqs": list(M["reqs"])}


def publish(pid, kind, payload):
    with lk:
        M["epoch"] += 1
        ev = {"kind": kind, "payload": payload, "ts": time.time()}
        for q in list(M["streams"].get(pid, [])):
            q.put(ev)


def element_id_of(path):
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 5 and parts[0] == "api" and parts[1] == "projects" and parts[3] == "canvas":
        return parts[2], parts[4:]
    return None, []


def send_raw(h, body, status, headers=()):
    h.send_response(status)
    h.send_header("Content-Length", str(len(body)))
    for k, v in headers:
        h.send_header(k, v)
    h.end_headers()
    h.wfile.write(body)


def handle(h, verb, path, query, body):
    pid, rest = element_id_of(path)
    if pid is None:
        return False
    with lk:
        M["reqs"].append(dict(method=verb, path=path, query=query, body=body))
    with lk:
        fail = M["fail"]
        ms = M["delay_ms"]
    if fail and fail.get("path", "") in path:
        with lk:
            if M["fail"] and M["fail"].get("times", 1) > 0:
                M["fail"]["times"] = M["fail"].get("times", 1) - 1
            else:
                M["fail"] = None
        return h.send_json({"error": fail.get("error", "injected failure")}, fail.get("status", 500))
    if ms:
        time.sleep(ms / 1000.0)
    if rest == ["elements"] and verb == "GET":
        want = query.get("element_id")
        with lk:
            rows = [dict(e) for e in M["elements"].get(pid, [])
                    if want is None or e.get("element_id") == want]
        return h.send_json({"elements": rows})
    if rest == ["elements"] and verb == "POST":
        el = dict(body or {})
        el.setdefault("id", "el-%d" % int(time.time() * 1000))
        el.setdefault("kind", "note")
        el.setdefault("payload", {})
        el.setdefault("author", "agent")
        el.setdefault("x", 0); el.setdefault("y", 0); el.setdefault("w", 200); el.setdefault("h", 120)
        el.setdefault("rotation", 0); el.setdefault("z_index", 0)
        el.setdefault("element_id", None)
        with lk:
            M["elements"].setdefault(pid, []).append(el)
        return h.send_json({"element": el}, 201)
    if len(rest) == 2 and rest[0] == "elements" and verb == "PATCH":
        with lk:
            rows = M["elements"].get(pid, [])
            for el in rows:
                if el["id"] == rest[1]:
                    patch = dict(body or {})
                    patch.pop("id", None)
                    el.update(patch)
                    return h.send_json({"element": el})
        return h.send_json({"error": "not found"}, 404)
    if len(rest) == 2 and rest[0] == "elements" and verb == "DELETE":
        with lk:
            rows = M["elements"].get(pid, [])
            for i, el in enumerate(rows):
                if el["id"] == rest[1]:
                    rows.pop(i)
                    return h.send_json(b"", 204)
        return h.send_json({"error": "not found"}, 404)
    if rest == ["stream"] and verb == "GET":
        return _stream(h, pid)
    if rest == ["snapshot.png"] and verb == "GET":
        return send_raw(h, PNG_PX, 200, [("Content-Type", "image/png")])
    if rest == ["snapshot.tldr"] and verb == "GET":
        with lk:
            rows = [dict(e) for e in M["elements"].get(pid, [])]
        return h.send_json({"elements": rows}, headers=[("Content-Disposition", 'attachment; filename="%s-canvas.tldr"' % pid)])
    return False


def _stream(h, pid):
    q = queue.Queue()
    with lk:
        M["streams"].setdefault(pid, []).append(q)
        epoch = M["epoch"]
    try:
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Cache-Control", "no-cache")
        h.send_header("Connection", "close")
        h.end_headers()
        h.wfile.write(b": connected\n\n")
        h.wfile.flush()
        beat = time.time()
        while True:
            with lk:
                if M["epoch"] != epoch:
                    return
            try:
                ev = q.get(timeout=0.05)
            except queue.Empty:
                ev = None
            if ev is None:
                return   # dropped: the engine reconnects and refetches
            h.wfile.write(("data: %s\n\n" % json.dumps(ev)).encode())
            h.wfile.flush()
            if time.time() - beat > 15:
                beat = time.time()
                h.wfile.write(b": heartbeat\n\n")
                h.wfile.flush()
            r, _, _ = select.select([h.connection], [], [], 0)
            if r and h.connection.recv(1, 2) == b"":
                return
    except (BrokenPipeError, ConnectionResetError, OSError):
        return
    finally:
        with lk:
            if q in M["streams"].get(pid, []):
                M["streams"][pid].remove(q)


seed()
