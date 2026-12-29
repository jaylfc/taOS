# SPDX-License-Identifier: AGPL-3.0-or-later
"""Project file bytes for fake_controller.py: upload, download and a watch stream that goes quiet, shaped like
tinyagentos/routes/project_files.py. Only what a transfer needs; a tab fake that lists folders answers first.

Control (POST /__fake/config): {"blobs": {"a/b.txt": "text"}, "cut": true (a download stops half way),
"stall": true (a download sends half and then waits)}. GET /__fake/stats adds {uploads: [{path, size}],
download_requests, watch_total}.
"""
import json
import select
import time
from urllib.parse import unquote

PREFIX = "/api/projects/demo/"


def reset(state):
    state.update(blobs={}, cut=False, stall=False, uploads=[], download_requests=0, watch_total=0)


def control(state, body):
    for key, value in body.get("blobs", {}).items():
        state["blobs"][key] = value.encode()
    for key in ("cut", "stall"):
        if key in body:
            state[key] = bool(body[key])


def stats(state):
    return {k: state[k] for k in ("uploads", "download_requests", "watch_total")}


def query_path(query):
    for part in query.split("&"):
        if part.startswith("path="):
            return unquote(part[5:].replace("+", " "))
    return ""


def multipart_file(content_type, raw):
    """(file name, bytes) of the multipart field `file`."""
    boundary = b"--" + content_type.split("boundary=", 1)[1].strip('"').encode()
    for part in raw.split(boundary):
        head, sep, data = part.partition(b"\r\n\r\n")
        if sep and b'name="file"' in head:
            name = head.split(b'filename="', 1)[1].split(b'"', 1)[0].decode()
            return name, data[:-2]  # the CRLF before the next boundary
    return None, None


def handle(h, state, verb, path, query, raw):
    """True when this was a file transfer route. The caller has checked the session."""
    if not path.startswith(PREFIX):
        return False
    rest = path[len(PREFIX):]
    if verb == "POST" and rest == "files/upload":
        name, data = multipart_file(h.headers.get("Content-Type", ""), raw)
        if name is None:
            h.send_json({"error": "no file"}, 422)
            return True
        folder = query_path(query)
        rel = folder + "/" + name if folder else name
        state["blobs"][rel] = data
        state["uploads"].append({"path": rel, "size": len(data)})
        h.send_json({"name": name, "path": rel, "stored_as": rel, "size": len(data), "status": "uploaded"})
        return True
    if verb == "GET" and rest == "files/watch":
        watch(h, state, query_path(query))
        return True
    if verb == "GET" and rest.startswith("files/"):
        download(h, state, unquote(rest[6:]))
        return True
    return False


def download(h, state, rel):
    state["download_requests"] += 1
    data = state["blobs"].get(rel)
    if data is None:
        h.send_json({"error": "'%s' not found" % rel}, 404)
        return
    h.send_response(200)
    h.send_header("Content-Type", "application/octet-stream")
    h.send_header("Content-Length", str(len(data)))
    h.end_headers()
    if state["cut"] or state["stall"]:
        h.wfile.write(data[: len(data) // 2])
        h.wfile.flush()
        if state["stall"]:
            end = time.time() + 20
            while time.time() < end and not gone(h):
                time.sleep(0.02)
        h.close_connection = True
        h.connection.shutdown(2)
        return
    h.wfile.write(data)


def gone(h):
    r, _, _ = select.select([h.connection], [], [], 0)
    return bool(r) and h.connection.recv(1, 2) == b""  # MSG_PEEK


def watch(h, state, folder):
    """One listing, then nothing (the real route sends no keepalive). `gone` answers the error frame."""
    state["watch_total"] += 1
    h.send_response(200)
    h.send_header("Content-Type", "text/event-stream")
    h.send_header("Connection", "close")
    h.end_headers()
    h.close_connection = True
    if folder == "gone":
        h.wfile.write(b'event: error\ndata: {"error": "Directory not found"}\n\n')
        return
    rows = [{"name": "a.txt", "path": "a.txt", "is_dir": False, "size": 1, "modified": 1.0}]
    h.wfile.write(("data: %s\n\n" % json.dumps(rows)).encode())
    h.wfile.flush()
    end = time.time() + 20
    try:
        while time.time() < end and not gone(h):
            time.sleep(0.02)
    except OSError:
        pass
