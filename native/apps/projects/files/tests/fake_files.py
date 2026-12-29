# SPDX-License-Identifier: AGPL-3.0-or-later
"""The project files routes of the fake projects controller, shaped like tinyagentos/routes/project_files.py:
list, watch (a full listing on every change, silent otherwise, `event: error` when the folder is gone), stats,
mkdir, trash, delete, upload and the file bytes. They take the project SLUG.

Control (POST /__fake/projects): {"files": {...}} with any of
  "add": {"a/b.md": "text"}      write files (their folders appear)
  "remove": "a/b"                drop a file or a folder
  "delay": {"path": "reports", "ms": n}   the next listing of that folder answers n ms late
  "drop_watch": true             close every open watch stream
  "refuse": true|false           every files route answers 403
  "fail": {"status": 500, "error": "text", "times": 1}   refuse the next matching requests
  "cut": true|false              a download stops half way
  "upload_fail": true|false      uploads answer 500
  "unknown_stats": true|false    the stats route answers 500
GET /__fake/projects adds {"files_reqs": [{method, path, query}], "watch_open": n, "watch_total": n, "uploads": [..]}.
"""
import json
import select
import struct
import threading
import time
import zlib
from urllib.parse import unquote, unquote_plus

lk = threading.RLock()
S = {}
live = {"watch_open": 0, "epoch": 0}
BASE = 1766000000.0
WORKSPACE = "@workspace"   # no project slug can be this


def png(w=320, h=200):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + bytes((x * 255 // w, y * 255 // h, 160)[c] for x in range(w) for c in range(3))
                    for y in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def long_report():
    out = ["# Weekly report", "", "The native desktop **shipped** its file tab this week. This is a short summary, "
           "with the detail below. See the [project page](https://taos.my/projects) for the live board.", "",
           "## Highlights", "", "- Files can be browsed and read", "- Folder changes show at once",
           "  - no refresh button needed", "- `taos-projects --file reports/weekly.md` opens a report", "",
           "## Checklist", "", "- [x] Browse folders", "- [x] Read markdown", "- [ ] Upload from the app", "",
           "## Numbers", "", "| Area | Cards closed | Open | Note |", "|---|---:|---:|---|",
           "| Desktop | 14 | 3 | on track |", "| Files | 7 | 2 | reader done |", "| Messages | 4 | 9 | waiting on review |", "",
           "## How to run it", "", "```bash", "cmake -S native/apps -B build -G Ninja",
           "cmake --build build -j2 --target taos-projects", "```", "",
           "> Plain files are the source of truth. The app only shows them.", "",
           "## Flow", "", "```mermaid", "graph TD; Agent-->Files; Files-->Reader;", "```", ""]
    for n in range(1, 31):
        out += ["## Section %d" % n, "",
                "Paragraph %d. " % n + "The team closed a set of cards and wrote down what was learned, so the next "
                "person does not have to guess. " * 3, ""]
    out += ["## End of report", "", "Nothing else to add."]
    return "\n".join(out)


def seed():
    with lk:
        files = {
            "README.md": "# taOS\n\nStart in the **reports** folder.\n",
            "notes.txt": "Plain notes.\nLine two with <b>no</b> markup.\n# not a heading\n",
            "logo.png": png(),
            "dump.bin": b"\x00\x01\x02" * 800000,
            "reports/weekly.md": long_report(),
            "reports/2026-12-18-review.md": "# Review\n\n## Findings\n\nAll good.\n",
            "reports/figures.csv": "area,cards\ndesktop,14\n",
            "reports/archive/old.md": "# Old\n",
            "assets/mockup.png": png(),
        }
        files["big/huge.md"] = ("# Huge\n\n" + "word " * 500000).encode()     # over 2 MB
        files["reports/Q4 plan #2 100% caf\u00e9.md"] = "# Odd name\n\nIt opened.\n"
        for i in range(200):
            files["logs/run-%03d.log" % i] = "run %d\n" % i
        files = {k: v if isinstance(v, bytes) else v.encode() for k, v in files.items()}
        S.clear()
        # the person's workspace: a second place with files of its own, under /api/workspace
        workspace = {"desk.txt": b"desk\n", "inbox/mail.md": b"# Mail\n"}
        S.update(projects={"taos": files, "site": {}, "scratch": {}, WORKSPACE: workspace},
                 times={k: BASE - 3600 * i for i, k in enumerate(files)}, folders=set(), delay=None, refuse=False,
                 fail=None, cut=False, upload_fail=False, unknown_stats=False, reqs=[], uploads=[], trash=[],
                 watch_total=0, version=0, clock=BASE + 60)


def parents(path):
    bits = path.split("/")[:-1]
    return ["/".join(bits[:i + 1]) for i in range(len(bits))]


def folders(files):
    out = set(S["folders"]) if files is S["projects"]["taos"] else set()
    for path in files:
        out.update(parents(path))
    return out


def listing(files, folder):
    """The rows of a folder, or None when there is no such folder."""
    with lk:
        have = folders(files)
        if folder and folder not in have:
            return None
        prefix = folder + "/" if folder else ""
        rows = []
        for d in have:
            if d.startswith(prefix) and "/" not in d[len(prefix):] and d != folder:
                rows.append(dict(name=d[len(prefix):], path=d, is_dir=True, size=0, modified=BASE - 100))
        for path, data in files.items():
            if path.startswith(prefix) and "/" not in path[len(prefix):]:
                rows.append(dict(name=path[len(prefix):], path=path, is_dir=False, size=len(data),
                                 modified=S["times"].get(path, BASE)))
        return sorted(rows, key=lambda r: (not r["is_dir"], r["name"].lower()))


def changed():
    S["version"] += 1


def control(body):
    f = body.get("files")
    if not f:
        return
    with lk:
        files = S["projects"][f.get("project", "taos")]
        for path, text in f.get("add", {}).items():
            S["clock"] += 1
            files[path] = text.encode()
            S["times"][path] = S["clock"]
        gone = f.get("remove")
        if gone:
            for path in [p for p in files if p == gone or p.startswith(gone + "/")]:
                del files[path]
            S["folders"] = {d for d in S["folders"] if d != gone and not d.startswith(gone + "/")}
        for key in ("delay", "refuse", "fail", "cut", "upload_fail", "unknown_stats"):
            if key in f:
                S[key] = f[key]
        if f.get("drop_watch"):
            live["epoch"] += 1
        changed()


def stats():
    with lk:
        return {"files_reqs": list(S["reqs"]), "uploads": list(S["uploads"]), "watch_total": S["watch_total"],
                "watch_open": live["watch_open"]}


def watch(h, files, folder):
    with lk:
        live["watch_open"] += 1
        S["watch_total"] += 1
        epoch = live["epoch"]
    try:
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Connection", "close")
        h.end_headers()
        h.close_connection = True
        last = None
        while True:
            with lk:
                if live["epoch"] != epoch:
                    return
            rows = listing(files, folder)
            if rows is None:
                h.wfile.write(b'event: error\ndata: {"error": "Directory not found"}\n\n')
                return
            if rows != last:
                last = rows
                h.wfile.write(("data: %s\n\n" % json.dumps(rows)).encode())
                h.wfile.flush()
            r, _, _ = select.select([h.connection], [], [], 0.03)
            if r and h.connection.recv(1, 2) == b"":  # MSG_PEEK
                return
    except OSError:
        return
    finally:
        with lk:
            live["watch_open"] -= 1


def multipart_file(content_type, raw):
    boundary = b"--" + content_type.split("boundary=", 1)[1].strip('"').encode()
    for part in raw.split(boundary):
        head, sep, data = part.partition(b"\r\n\r\n")
        if sep and b'name="file"' in head:
            return head.split(b'filename="', 1)[1].split(b'"', 1)[0].decode(), data[:-2]
    return None, None


def answer(h, obj, status=200):
    h.send_json(obj, status)
    return True


def send_bytes(h, data, cut):
    h.send_response(200)
    h.send_header("Content-Type", "application/octet-stream")
    h.send_header("Content-Length", str(len(data)))
    h.end_headers()
    if cut:
        h.wfile.write(data[: len(data) // 2])
        h.wfile.flush()
        h.close_connection = True
        h.connection.shutdown(2)
    else:
        h.wfile.write(data)
    return True


def handle(h, verb, path, query, body):
    parts = path.strip("/").split("/")
    if parts[:2] == ["api", "workspace"]:
        parts = ["api", "projects", WORKSPACE] + parts[2:]
    if len(parts) < 4 or parts[:2] != ["api", "projects"] or parts[3] not in ("files", "stats", "mkdir", "trash"):
        return False
    area, rest = parts[3], [unquote(p) for p in parts[4:]]
    folder = unquote_plus(query.get("path", ""))
    with lk:
        S["reqs"].append(dict(method=verb, path=path, query=query))
        fail, refuse = S["fail"], S["refuse"]
        if fail and fail.get("path", "") in path and fail.get("times", 1) > 0:
            fail["times"] = fail.get("times", 1) - 1
        else:
            fail = None
    if refuse:
        return answer(h, {"error": "forbidden"}, 403)
    if fail:
        return answer(h, {"error": fail.get("error", "injected failure")}, fail.get("status", 500))
    files = S["projects"].get(parts[2])
    if files is None:
        return answer(h, {"error": "not found"}, 404)
    if area == "stats":
        with lk:
            if S["unknown_stats"]:
                return answer(h, {"error": "no"}, 500)
            return answer(h, {"total_files": len(files), "total_size": sum(map(len, files.values()))})
    if area == "mkdir" and verb == "POST":
        with lk:
            S["folders"].add(body.get("path", ""))
            changed()
        return answer(h, {"path": body.get("path", ""), "status": "created"})
    if area == "trash":
        with lk:
            if verb == "GET" and not rest:
                return answer(h, {"items": [{k: v for k, v in t.items() if k != "data"} for t in S["trash"]]})
            if verb == "POST" and rest[-1:] == ["restore"]:
                for t in list(S["trash"]):
                    if t["id"] == rest[0]:
                        files[t["original_path"]] = t["data"]
                        S["trash"].remove(t)
                        changed()
                        return answer(h, {"status": "restored", "path": t["original_path"]})
        return answer(h, {"error": "item not found"}, 404)
    # files
    if verb == "GET" and not rest:
        with lk:
            delay = S["delay"]
            if delay and delay.get("path", "") == folder:
                S["delay"] = None
            else:
                delay = None
        rows = listing(files, folder)
        if delay:
            time.sleep(delay["ms"] / 1000.0)
        return answer(h, rows) if rows is not None else answer(h, {"error": "Directory not found"}, 404)
    if verb == "GET" and rest == ["watch"]:
        watch(h, files, folder)
        return True
    rel = "/".join(rest)
    if verb == "POST" and rel == "upload":
        with lk:
            if S["upload_fail"]:
                return answer(h, {"error": "upload failed"}, 500)
        name, data = multipart_file(h.headers.get("Content-Type", ""), h._raw)
        if name is None:
            return answer(h, {"error": "no file"}, 422)
        stored = folder + "/" + name if folder else name
        with lk:
            files[stored] = data
            S["times"][stored] = S["clock"]
            S["uploads"].append({"path": stored, "size": len(data)})
            changed()
        return answer(h, {"name": name, "path": stored, "stored_as": stored, "size": len(data), "status": "uploaded"})
    with lk:
        data, cut = files.get(rel), S["cut"]
    if verb == "GET":
        if data is None:
            return answer(h, {"error": "'%s' not found" % rel}, 404)
        return send_bytes(h, data, cut)
    if verb == "DELETE":
        with lk:
            hit = [p for p in files if p == rel or p.startswith(rel + "/")]
            if not hit and rel not in folders(files):
                return answer(h, {"error": "'%s' not found" % rel}, 404)
            for p in hit:
                S["trash"].append(dict(id="tr%d" % len(S["trash"]), name=p.rsplit("/", 1)[-1], original_path=p,
                                       is_dir=False, data=files.pop(p)))
            S["folders"].discard(rel)
            changed()
        return answer(h, {"path": rel, "status": "deleted"})
    return answer(h, {"error": "not found"}, 404)


seed()
