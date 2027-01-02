#!/usr/bin/env python3
"""The foundation's fake controller extended with the chat routes and /ws/chat.

Shapes come from tinyagentos/routes/chat.py: channels, messages (ascending, `before`),
unread, mark-read, typing, POST /api/chat/messages (broadcast to joined sockets), agents,
and the websocket (cookie auth, join/leave, frames fan out to joined sockets only).
Control: POST /__fake/chat {"seed": true} | {"frame": {...}, "channel_id": "x"} | {"drop": true}
         | {"unread": {"id": n}} | {"fail_send": "text"} | {"add_message": {channel_id, author_id, content, ...}}
         | {"levels": {channel_id: "all" | "mentions" | "muted"}}
         | {"missed": n, "channel_id": "x"} | {"delete": id, "channel_id": "x"}
         | {"tie": n, "channel_id": "x"} (the row before the newest n gets the time of the oldest of them)
         | {"lonely_agent": "x"} (an agent with no conversation, for people search) | {"archive_channel": id}
         | {"ws_down": bool} (refuse new sockets) | {"wipe": "x"} (empty a conversation)
         | {"arrive": id, "channel_id": "x", "text": t, "state": s} (stored, then told to joined sockets)
         | {"hold_pages": bool} / {"hold_sends": bool} / {"hold_lists": bool} (the answer is read, then kept back until released)
         | {"users": {session_token: user}} (what /auth/me answers for that session)
         ; a "frame" without channel_id goes to every socket (the hub's send_to_user, e.g. unread_tick)
         ; GET /__fake/chat -> posts, joins and how many pages and sends have been held.
"""
import base64
import hashlib
import json
import os
import struct
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "testing"))
import fake_controller as fc  # noqa: E402

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
lk = threading.RLock()
chat = {}
socks = []  # {"wfile":..., "joined": set(), "alive": True}
T0 = time.time() - 3 * 3600


def seed():
    t = time.time()
    long_text = "\n".join("line %d of a long status report that goes on" % i for i in range(40))
    chat.clear()
    chat.update(
        channels=[
            dict(id="ch-general", name="general", type="topic", description="Everything", topic="Release week",
                 members=["user", "alpha", "beta"], created_at=T0, last_message_at=t - 60,
                 last_preview="Shipping tonight", last_preview_author="alpha", settings={}),
            dict(id="ch-build", name="build-room", type="group", members=["user", "alpha"], created_at=T0,
                 last_message_at=t - 4000, last_preview="green", last_preview_author="alpha", settings={}),
            dict(id="ch-alpha", name="alpha", type="dm", members=["user", "alpha"], created_at=T0,
                 last_message_at=t - 30, last_preview="Here is the plan", last_preview_author="alpha",
                 settings={"taostalk_agent": "alpha", "owner_user_id": "usr_1"}),
            dict(id="ch-beta", name="beta", type="dm", members=["user", "beta"], created_at=T0,
                 last_message_at=t - 9000, last_preview="Paused until Monday", last_preview_author="beta", settings={"owner_user_id": "usr_1"}),
            dict(id="ch-jo", name="jo", type="dm", members=["user"], created_at=T0,
                 last_message_at=t - 20000, last_preview="see you", last_preview_author="jo", settings={}),
            dict(id="ch-a2a", name="a2a-alpha-beta", type="dm", members=["alpha", "beta"], created_at=T0,
                 last_message_at=t - 500, last_preview="handoff", last_preview_author="alpha", settings={"kind": "a2a", "owner_user_id": "usr_1"}),
        ],
        unread={"ch-general": 2, "ch-alpha": 1, "ch-build": 0},
        agents=[
            dict(name="alpha", display_name="Alpha", emoji="", framework="openclaw", status="running"),
            dict(name="beta", display_name="Beta", framework="hermes", status="paused"),
        ],
        archived=[],
        messages={},
        posts=[],
        fail_send=None,
        ws_down=False,
        hold_pages=False,
        hold_sends=False,
        hold_lists=False,
        hold_searchs=False,
        levels={},     # channel id -> the person's notification level
        row_fail=False,
        old_controller=False,
        held_pages=0,
        held_sends=0,
        held_lists=0,
        held_searchs=0,
        users={},      # session token -> what /auth/me answers for it (default: the fixture)
        gets=[],       # chat GET paths, in order
        ws_tokens=[],  # the session of each chat socket opened
        sse_tokens=[], # the session of each event stream opened
        files={},      # stored_name -> {"bytes": bytes, "content_type": str, "filename": str}
        agent_directory=[],
        receipt_gets=[],
        unpin_calls=[],
        fail_pins=False,
        fail_receipt_patch=False,
        fail_unpin=False,
        seq=100,
    )

    def m(i, ch, author, atype, content, dt, **kw):
        d = dict(id="m%03d" % i, channel_id=ch, author_id=author, author_type=atype, content=content,
                 content_type="text", created_at=t - dt, state="complete")
        d.update(kw)
        return d

    chat["messages"]["ch-general"] = [
        m(1, "ch-general", "usr_1", "user", "Morning. Where are we on the **release**?", 7300),
        m(2, "ch-general", "alpha", "agent", "Tests are green. Remaining:\n\n- changelog fragments\n- the `uv.lock` bump\n- tag the beta", 7250),
        m(3, "ch-general", "alpha", "agent", "I will take the tag once @beta confirms. See [the board](https://example.org/board).", 7240),
        m(4, "ch-general", "beta", "agent", "Confirmed.\n\n```bash\ngit tag -a v1.0.0b9 -m beta\ngit push origin v1.0.0b9\n```", 120),
        m(5, "ch-general", "usr_1", "user", "Great, go ahead.", 70),
        m(6, "ch-general", "alpha", "agent", "Shipping tonight", 60),
    ]
    chat["messages"]["ch-alpha"] = [
        m(10, "ch-alpha", "usr_1", "user", "Can you draft the plan for the Messages app?", 300),
        m(11, "ch-alpha", "alpha", "agent", "", 295, content_blocks=[
            dict(kind="thinking", text="Need the parity table first, then the client."),
            dict(kind="tool_call", call_id="c1", name="read_file", input_preview="PARITY-messages.md", status="done", result_preview="63 lines"),
            dict(kind="text", text="Here is the plan\n\n1. Parity table\n2. Client and fixtures\n3. The app"),
        ]),
        m(12, "ch-alpha", "alpha", "agent", long_text, 40),
        m(13, "ch-alpha", "alpha", "agent", "| step | owner |\n|---|---|\n| client | alpha |\n| app | beta |", 30),
    ]
    chat["messages"]["ch-build"] = [m(20, "ch-build", "alpha", "agent", "green", 4000)]
    chat["messages"]["ch-beta"] = [m(30, "ch-beta", "beta", "agent", "Paused until Monday", 9000)]
    chat["messages"]["ch-jo"] = [m(40, "ch-jo", "jo", "user", "see you", 20000)]
    chat["messages"]["ch-a2a"] = [m(50, "ch-a2a", "alpha", "agent", "handoff", 500)]
    # a long history for pagination
    chat["messages"]["ch-build"] = [
        m(200 + i, "ch-build", "alpha" if i % 2 else "usr_1", "agent" if i % 2 else "user", "history %d" % i, 9000 + (130 - i) * 60)
        for i in range(130)
    ] + chat["messages"]["ch-build"]


def frame_bytes(text, opcode=1):
    b = text.encode()
    if len(b) < 126:
        h = struct.pack("!BB", 0x80 | opcode, len(b))
    elif len(b) < 65536:
        h = struct.pack("!BBH", 0x80 | opcode, 126, len(b))
    else:
        h = struct.pack("!BBQ", 0x80 | opcode, 127, len(b))
    return h + b


def broadcast(channel_id, frame):
    data = frame_bytes(json.dumps(frame))
    with lk:
        for s in list(socks):
            if channel_id is None or channel_id in s["joined"]:
                try:
                    s["wfile"].write(data)
                    s["wfile"].flush()
                except Exception:
                    s["alive"] = False


def hold(kind):
    """Keep an answer back while {"hold_<kind>s": true}; a test decides when it is sent."""
    with lk:
        if not chat["hold_%ss" % kind]:
            return
        chat["held_%ss" % kind] += 1
    end = time.time() + 25  # under the client's request timeout: never a hung thread
    while chat["hold_%ss" % kind] and time.time() < end:
        time.sleep(0.01)


def read_exact(rfile, n):
    buf = b""
    while len(buf) < n:
        c = rfile.read(n - len(buf))
        if not c:
            raise EOFError
        buf += c
    return buf


def read_frame(rfile):
    b0, b1 = read_exact(rfile, 2)
    op = b0 & 0x0F
    ln = b1 & 0x7F
    if ln == 126:
        ln = struct.unpack("!H", read_exact(rfile, 2))[0]
    elif ln == 127:
        ln = struct.unpack("!Q", read_exact(rfile, 8))[0]
    mask = read_exact(rfile, 4) if b1 & 0x80 else b"\0\0\0\0"
    data = bytearray(read_exact(rfile, ln))
    for i in range(len(data)):
        data[i] ^= mask[i % 4]
    return op, bytes(data)


class H(fc.H):
    protocol_version = "HTTP/1.1"

    def r_GET(self, path, q):
        token = self.cookies().get("taos_session")
        if path == "/ws/chat":
            return self.ws()
        if path == "/auth/me" and token and chat.get("admin") is not None:
            return self.send_json({"user": {"id": "usr_1", "username": "alex", "is_admin": chat["admin"]}})
        if path == "/auth/me" and token in chat["users"]:
            return self.send_json({"user": chat["users"][token]})
        if path == "/api/events/stream":
            with lk:
                chat["sse_tokens"].append(token)
        if path.startswith("/api/chat/channels"):
            with lk:
                chat["gets"].append(path)
        if path == "/api/chat/channels":
            archived = q.get("archived") == "true"
            with lk:  # a copy, as for the messages below
                rows = [c for c in json.loads(json.dumps(chat["channels"]))
                        if bool((c.get("settings") or {}).get("archived")) == archived]
            if not archived:
                hold("list")
            return self.send_json({"channels": rows})
        if path == "/api/chat/unread":
            return self.send_json({"unread": {k: v for k, v in chat["unread"].items() if v},
                                   "notification_levels": chat["levels"]})
        if path == "/api/chat/search":
            query = q.get("q", "").strip()
            if len(query) < 2:
                return self.send_json({"results": [], "query": query})
            cid_filter = q.get("channel_id")
            limit = int(q.get("limit", "20"))
            needle = query.lower()
            hits = []
            with lk:
                cids = [cid_filter] if cid_filter else list(chat["messages"].keys())
                for cid in cids:
                    for m in reversed(chat["messages"].get(cid, [])):
                        if m.get("deleted_at") or m.get("deleted"):
                            continue
                        if needle in str(m.get("content", "")).lower():
                            hits.append(json.loads(json.dumps(m)))
                            if len(hits) >= limit:
                                break
                    if len(hits) >= limit:
                        break
            hold("search")
            return self.send_json({"results": hits, "query": query})
        if path.startswith("/api/chat/channels/") and path.endswith("/notification-level"):
            return self.send_json({"level": chat.get("levels", {}).get(path.split("/")[4], "all")})
        if path.startswith("/api/chat/channels/") and path.endswith("/pins"):
            if chat.get("fail_pins"):
                return self.send_json({"error": "Pins unavailable"}, 500)
            cid = path.split("/")[4]
            with lk:
                by_id = {m["id"]: m for m in chat.get("messages", {}).get(cid, [])}
                pins = []
                for mid in sorted(chat.get("pins", {}).get(cid, set())):
                    m = by_id.get(mid, {})
                    pins.append({
                        "message_id": mid,
                        "channel_id": cid,
                        "author_id": m.get("author_id", ""),
                        "content": m.get("content", ""),
                        "created_at": m.get("created_at", 0),
                    })
            return self.send_json({"pins": pins})
        if path.startswith("/api/chat/messages/") and path.endswith("/receipts"):
            mid = path.split("/")[4]
            with lk:
                chat.setdefault("receipt_gets", []).append(mid)
                recs = list(chat.get("receipts", {}).get(mid, []))
            return self.send_json({"receipts": recs})
        if path.startswith("/api/chat/channels/") and path.endswith("/messages"):
            cid = path.split("/")[4]
            msgs = chat["messages"].get(cid)
            if msgs is None:
                return self.send_json({"error": "Channel not found"}, 404)
            limit = int(q.get("limit", "50"))
            if "before" in q:
                if chat.get("fail_older"):
                    return self.send_json({"error": "history unavailable"}, 500)
                msgs = [x for x in msgs if x["created_at"] < float(q["before"])]
            with lk:  # a copy: what is stored after this is not in the answer
                page = json.loads(json.dumps(msgs[-limit:]))
            if "before" not in q:
                hold("page")
            return self.send_json({"messages": page})
        if path.startswith("/api/chat/files/"):
            name = path[len("/api/chat/files/"):]
            rec = chat.get("files", {}).get(name)
            if not rec:
                return self.send_json({"error": "File not found"}, 404)
            data = rec["bytes"]
            self.send_response(200)
            self.send_header("Content-Type", rec["content_type"])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/api/agents":
            return self.send_json(chat["agents"])
        if path == "/api/agents/directory":
            if chat.get("old_controller"):
                return self.send_json({"error": "Not found"}, 404)
            return self.send_json({"agents": chat.get("agent_directory", [])})
        if path == "/api/agents/archived":
            return self.send_json(chat["archived"])
        return fc.H.r_GET(self, path, q)

    def r_POST(self, path, q):
        if path == "/api/chat/upload":
            ctype = self.headers.get("Content-Type", "")
            raw = self._raw
            filename = "unnamed"
            part_ct = "application/octet-stream"
            payload = raw
            if "boundary=" in ctype:
                boundary = ctype.split("boundary=", 1)[1].split(";", 1)[0].strip().strip('"').encode()
                for part in raw.split(b"--" + boundary):
                    if b"Content-Disposition" in part and b'name="file"' in part:
                        hdr, _, body = part.partition(b"\r\n\r\n")
                        if body.endswith(b"\r\n"):
                            body = body[:-2]
                        payload = body
                        for ln in hdr.decode("utf-8", errors="replace").splitlines():
                            if "filename=" in ln:
                                filename = ln.split("filename=", 1)[1].split(";", 1)[0].strip().strip('"')
                            if ln.lower().startswith("content-type:"):
                                part_ct = ln.split(":", 1)[1].strip()
                        break
            with lk:
                chat["seq"] += 1
                fid = "f%06d" % chat["seq"]
                ext = ""
                if "." in filename:
                    ext = "." + filename.rsplit(".", 1)[1]
                stored = fid + ext
                chat["files"][stored] = dict(bytes=payload, content_type=part_ct, filename=filename)
            att = dict(id=fid, filename=filename, content_type=part_ct, size=len(payload),
                       url="/api/chat/files/" + stored)
            return self.send_json(att)
        if path == "/api/chat/messages":
            body = self.body()
            if chat["fail_send"] and body.get("content") == chat["fail_send"]:
                return self.send_json({"error": "address a member first"}, 400)
            if body.get("content", "").startswith("/help"):
                with lk:
                    chat["seq"] += 1
                    sysm = dict(id="s%d" % chat["seq"], channel_id=body["channel_id"], author_id="system",
                                author_type="system", content="Commands: /help", content_type="text",
                                created_at=time.time(), state="complete")
                    chat["messages"].setdefault(body["channel_id"], []).append(sysm)
                broadcast(body["channel_id"], dict(type="message", **sysm))
                return self.send_json({"ok": True, "handled": "help", "system_message": sysm})
            with lk:
                chat["seq"] += 1
                msg = dict(id="n%d" % chat["seq"], channel_id=body["channel_id"], author_id="usr_1", author_type="user",
                           content=body.get("content", ""), content_type="text", created_at=time.time(), state="complete")
                if body.get("attachments"):
                    msg["attachments"] = body["attachments"]
                if body.get("thread_id"):
                    msg["thread_id"] = body["thread_id"]
                chat["messages"].setdefault(body["channel_id"], []).append(msg)
                chat["posts"].append(dict(body))
            broadcast(body["channel_id"], dict(type="message", **msg))
            hold("send")
            return self.send_json(msg)
        if path.startswith("/api/chat/messages/") and path.endswith("/reactions"):
            mid = path.split("/")[4]
            body = self.body()
            emoji = body.get("emoji", "")
            actor = body.get("author_id", "usr_1")
            if self.change("POST", path, body):
                return None
            cid = None
            with lk:
                for ch_id, mlist in chat["messages"].items():
                    for m in mlist:
                        if m["id"] == mid:
                            rx = dict(m.get("reactions") or {})
                            users = list(rx.get(emoji) or [])
                            if actor not in users:
                                users.append(actor)
                            rx[emoji] = users
                            m["reactions"] = rx
                            cid = ch_id
                            break
            if cid is None:
                return self.send_json({"error": "message not found"}, 404)
            broadcast(cid, dict(type="reaction_added", message_id=mid, emoji=emoji, author_id=actor))
            return self.send_json({"ok": True})
        if path.startswith("/api/chat/messages/") and path.endswith("/pin"):
            mid = path.split("/")[4]
            if self.change("POST", path):
                return None
            cid = None
            with lk:
                for ch_id, mlist in chat["messages"].items():
                    if any(m["id"] == mid for m in mlist):
                        cid = ch_id
                        chat.setdefault("pins", {}).setdefault(ch_id, set()).add(mid)
                        break
            if cid is None:
                return self.send_json({"error": "message not found"}, 404)
            broadcast(cid, dict(type="pin", channel_id=cid, message_id=mid, pinned_by="user:usr_1"))
            return self.send_json({"ok": True, "pinned_by": "user:usr_1"})
        if path.startswith("/api/chat/channels/") and path.endswith("/read-cursor/rewind"):
            cid = path.split("/")[4]
            body = self.body()
            if self.change("POST", path, body):
                return None
            with lk:
                chat["unread"][cid] = chat["unread"].get(cid, 0) + 1
            return self.send_json({"ok": True})
        if path.startswith("/api/chat/channels/") and path.endswith("/mark-read"):
            cid = path.split("/")[4]
            with lk:
                chat["unread"].pop(cid, None)
                chat["posts"].append(dict(path=path))
            return self.send_json({"status": "marked"})
        if path.startswith("/api/chat/channels/") and path.endswith("/typing"):
            with lk:
                chat["posts"].append(dict(path=path, body=self.body()))
            return self.send_json({"ok": True})
        if path == "/api/chat/channels":
            body = self.body()
            with lk:
                chat["seq"] += 1
                ch = dict(id="ch-%d" % chat["seq"], name=body.get("name", ""), type=body.get("type", "dm"),
                          members=list(body.get("members", [])), description=body.get("description", ""),
                          topic=body.get("topic", ""), created_at=time.time(), last_message_at=time.time(),
                          last_preview="", last_preview_author="", settings={})
                chat["channels"].append(ch)
                chat["messages"].setdefault(ch["id"], [])  # a new conversation is empty, not unknown
                chat["posts"].append(dict(body, path="/api/chat/channels"))
            return self.send_json(ch)
        if path.startswith("/api/agents/archived/") and path.endswith("/restore"):
            if self.change("POST", path):
                return None
            with lk:
                for c in chat["channels"]:
                    if (c.get("settings") or {}).get("archived_agent_id") == path.split("/")[4]:
                        c["settings"] = {}
            return self.send_json({"status": "restored"})
        return fc.H.r_POST(self, path, q)

    def change(self, method, path, body=None):
        """Note the request; True when it was refused here ({"row_fail": true})."""
        with lk:
            chat["posts"].append(dict(method=method, path=path, body=body))
        if chat["row_fail"]:
            self.send_json({"error": "Only an administrator can do that."}, 403)
        return chat["row_fail"]

    def do_PUT(self):
        self.route("PUT")

    def do_PATCH(self):
        self.route("PATCH")

    def r_PATCH(self, path, q):
        body = self.body()
        if path == "/api/chat/receipts":
            mid = body.get("message_id", "")
            if not mid:
                return self.send_json({"error": "message_id required"}, 400)
            if chat.get("fail_receipt_patch"):
                return self.send_json({"error": "Receipt update failed"}, 500)
            with lk:
                chat.setdefault("receipt_patches", []).append(mid)
            return self.send_json({"status": "marked"})
        if self.change("PATCH", path, body):
            return None
        if path.startswith("/api/chat/messages/"):
            mid = path.split("/")[4]
            updated = None
            cid = None
            with lk:
                for ch_id, mlist in chat["messages"].items():
                    for m in mlist:
                        if m["id"] == mid:
                            m["content"] = body.get("content", m["content"])
                            m["edited_at"] = time.time()
                            updated = dict(m)
                            cid = ch_id
                            break
            if updated is None:
                return self.send_json({"error": "message not found"}, 404)
            broadcast(cid, dict(type="message_edit", message_id=mid, content=updated["content"], edited_at=updated["edited_at"]))
            return self.send_json(updated)
        if not chat["old_controller"]:  # one that answers "ok" and does nothing
            with lk:
                for c in chat["channels"]:
                    if c["id"] == path.split("/")[4]:
                        c["settings"] = dict(c.get("settings") or {}, **body)
        return self.send_json({"ok": True})

    def r_PUT(self, path, q):
        body = self.body()
        if self.change("PUT", path, body):
            return None
        with lk:
            chat["levels"][path.split("/")[4]] = body["level"]
        return self.send_json({"level": body["level"]})

    def r_DELETE(self, path, q):
        if self.change("DELETE", path):
            return None
        if path.startswith("/api/chat/messages/") and "/reactions/" in path:
            parts = path.split("/")
            mid = parts[4]
            emoji = urllib.parse.unquote(parts[6])
            actor = q.get("author_id", "usr_1")
            cid = None
            with lk:
                for ch_id, mlist in chat["messages"].items():
                    for m in mlist:
                        if m["id"] == mid:
                            rx = dict(m.get("reactions") or {})
                            users = [u for u in (rx.get(emoji) or []) if u != actor]
                            if users:
                                rx[emoji] = users
                            else:
                                rx.pop(emoji, None)
                            m["reactions"] = rx
                            cid = ch_id
                            break
            if cid is not None:
                broadcast(cid, dict(type="reaction_removed", message_id=mid, emoji=emoji, author_id=actor))
            return self.send_json({"ok": True})
        if path.startswith("/api/chat/messages/") and path.endswith("/pin"):
            mid = path.split("/")[4]
            with lk:
                chat.setdefault("unpin_calls", []).append(mid)
            if chat.get("fail_unpin"):
                return self.send_json({"error": "Cannot unpin"}, 403)
            cid = None
            with lk:
                for ch_id, pset in chat.get("pins", {}).items():
                    if mid in pset:
                        pset.discard(mid)
                        cid = ch_id
                        break
            if cid is not None:
                broadcast(cid, dict(type="unpin", channel_id=cid, message_id=mid))
            return self.send_json({"ok": True})
        if path.startswith("/api/chat/messages/"):
            mid = path.split("/")[4]
            now = time.time()
            cid = None
            with lk:
                for ch_id, mlist in chat["messages"].items():
                    for m in mlist:
                        if m["id"] == mid:
                            m["deleted_at"] = now
                            cid = ch_id
                            break
            if cid is None:
                return self.send_json({"error": "message not found"}, 404)
            broadcast(cid, dict(type="message_delete", message_id=mid, deleted_at=now))
            return self.send_json({"ok": True})
        with lk:
            chat["channels"] = [c for c in chat["channels"] if c["id"] != path.split("/")[4]]
        return self.send_json({"status": "deleted"})

    def ws(self):
        ck = self.cookies().get("taos_session")
        if not ck or chat["ws_down"]:
            self.send_response(503 if ck else 403)  # down is retried, signed out is not
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        key = self.headers.get("Sec-WebSocket-Key", "")
        acc = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", acc)
        self.end_headers()
        self.wfile.flush()
        self.close_connection = True
        s = dict(wfile=self.wfile, joined=set(), alive=True)
        with lk:
            socks.append(s)
            chat["ws_tokens"].append(ck)
        try:
            while s["alive"]:
                op, data = read_frame(self.rfile)
                if op == 8:
                    break
                if op == 9:
                    self.wfile.write(frame_bytes(data.decode("latin1"), 10))
                    self.wfile.flush()
                    continue
                if op == 1:
                    d = json.loads(data)
                    with lk:
                        if d.get("type") == "join":
                            s["joined"].add(d["channel_id"])
                            chat["posts"].append(dict(ws="join", channel_id=d["channel_id"]))
                        elif d.get("type") == "leave":
                            s["joined"].discard(d["channel_id"])
                            chat["posts"].append(dict(ws="leave", channel_id=d["channel_id"]))
        except Exception:
            pass
        finally:
            with lk:
                if s in socks:
                    socks.remove(s)

    def control(self, verb, path):
        if path == "/__fake/chat":
            if verb == "GET":
                with lk:
                    return self.send_json(dict(posts=chat["posts"], joined=[sorted(s["joined"]) for s in socks],
                                               held_pages=chat["held_pages"], held_sends=chat["held_sends"], held_lists=chat["held_lists"],
                                               gets=chat["gets"], ws_tokens=chat["ws_tokens"], sse_tokens=chat["sse_tokens"],
                                               receipt_patches=chat.get("receipt_patches", []),
                                               receipt_gets=chat.get("receipt_gets", []),
                                               unpin_calls=chat.get("unpin_calls", []),
                                               levels=chat.get("levels", {})))
            b = self.body()
            if b.get("seed"):
                with lk:
                    seed()
            if b.get("extra_channels"):  # more conversations than a list shows at once
                with lk:
                    for i in range(b["extra_channels"]):
                        chat["channels"].append(dict(id="ch-x%d" % i, name="extra-%d" % i, type="topic", description="",
                                                     members=["user"], created_at=T0, last_message_at=T0 - i))
                        chat["messages"]["ch-x%d" % i] = []
            if "receipts" in b:
                with lk:
                    chat["receipts"] = dict(b["receipts"])
            if "pins" in b:
                with lk:
                    chat["pins"] = {k: set(v) for k, v in b["pins"].items()}
            if "agent_machine" in b:
                with lk:
                    dirs = {d.get("name"): d for d in chat.setdefault("agent_directory", [])}
                    for name, mach in b["agent_machine"].items():
                        d = dirs.get(name)
                        if d is None:
                            d = {"name": name}
                            chat["agent_directory"].append(d)
                            dirs[name] = d
                        d["machine"] = mach
            if "agent_host" in b:
                with lk:
                    for a in chat["agents"]:
                        if a.get("name") in b["agent_host"]:
                            a["host"] = b["agent_host"][a["name"]]
            if "agent_directory" in b:
                with lk:
                    chat["agent_directory"] = list(b["agent_directory"])
            if "fail_pins" in b:
                with lk:
                    chat["fail_pins"] = bool(b["fail_pins"])
            if "fail_receipt_patch" in b:
                with lk:
                    chat["fail_receipt_patch"] = bool(b["fail_receipt_patch"])
            if "fail_unpin" in b:
                with lk:
                    chat["fail_unpin"] = bool(b["fail_unpin"])
            if b.get("reset_receipt_tracking"):
                with lk:
                    chat["receipt_patches"] = []
                    chat["receipt_gets"] = []
            if "agent_model" in b:
                with lk:
                    for a in chat["agents"]:
                        if a.get("name") in b["agent_model"]:
                            a["model"] = b["agent_model"][a["name"]]
            if "frame" in b:
                broadcast(b.get("channel_id"), b["frame"])
            if b.get("drop"):
                with lk:
                    for s in list(socks):
                        s["alive"] = False
                        try:
                            s["wfile"].write(frame_bytes("", 8))
                            s["wfile"].flush()
                        except Exception:
                            pass
                    socks.clear()
            if "admin" in b:  # whether the person of every session is an administrator
                with lk:
                    chat["admin"] = b["admin"]
            if "settings" in b:  # channel id -> its settings
                with lk:
                    for c in chat["channels"]:
                        c["settings"] = b["settings"].get(c["id"], c.get("settings"))
            if "unread" in b:
                with lk:
                    chat["unread"] = b["unread"]
            if "add_message" in b:  # a message in a channel (the newest), as an agent's reply lands
                with lk:
                    chat["seq"] += 1
                    m = dict(id="m%d" % chat["seq"], author_type="agent", content_type="text", created_at=time.time())
                    m.update(b["add_message"])
                    chat["messages"].setdefault(m["channel_id"], []).append(m)
            if "levels" in b:  # the person's notification level per channel: all | mentions | muted
                with lk:
                    chat["levels"] = b["levels"]
            if "lonely_agent" in b:  # an agent with no conversation, for people search
                with lk:
                    chat["agents"].append(dict(name=b["lonely_agent"], display_name=b["lonely_agent"].capitalize(),
                                               status="running"))
            if "archive_channel" in b:
                with lk:
                    for c in chat["channels"]:
                        if c["id"] == b["archive_channel"]:
                            c["settings"] = dict(c.get("settings") or {}, archived=True)
            if "missed" in b:  # messages that arrive while the client is not told
                with lk:
                    rows = chat["messages"][b["channel_id"]]
                    for _ in range(b["missed"]):
                        chat["seq"] += 1
                        # distinct times by construction: the `before` cursor is strict
                        at = max(time.time(), rows[-1]["created_at"] + 1e-6)
                        rows.append(dict(id="n%d" % chat["seq"], channel_id=b["channel_id"], author_id="alpha",
                                         author_type="agent", content="missed", content_type="text",
                                         created_at=at, state="complete"))
            if "delete" in b:  # soft delete, as message_store does: the row is still served
                with lk:
                    for x in chat["messages"][b["channel_id"]]:
                        if x["id"] == b["delete"]:
                            x["deleted_at"] = time.time()
            if "tie" in b:
                with lk:
                    rows = chat["messages"][b["channel_id"]]
                    rows[-b["tie"] - 1]["created_at"] = rows[-b["tie"]]["created_at"]
            if "ws_down" in b:
                chat["ws_down"] = b["ws_down"]
            if "users" in b:
                with lk:
                    chat["users"].update(b["users"])
            if "fail_send" in b:
                chat["fail_send"] = b["fail_send"]
            for k in ("hold_pages", "hold_sends", "hold_lists", "row_fail", "old_controller"):
                if k in b:
                    chat[k] = b[k]
            if "wipe" in b:
                with lk:
                    chat["messages"][b["wipe"]] = []
            if "arrive" in b:
                with lk:
                    row = dict(id=b["arrive"], channel_id=b["channel_id"], author_id="alpha", author_type="agent",
                               content=b.get("text", "live"), content_type="text", created_at=time.time(),
                               state=b.get("state", "complete"))
                    chat["messages"][b["channel_id"]].append(row)
                broadcast(b["channel_id"], dict(type="message", **row))
            if "hold_searchs" in b:
                with lk:
                    chat["hold_searchs"] = bool(b["hold_searchs"])
            if "fail_older" in b:
                with lk:
                    chat["fail_older"] = bool(b["fail_older"])
            if "channels" in b:
                with lk:
                    chat["channels"] = b["channels"]
            if "replace_messages" in b:
                with lk:
                    for cid, rows in b["replace_messages"].items():
                        chat["messages"][cid] = list(rows)
            if "agents" in b:
                with lk:
                    chat["agents"] = b["agents"]
            if b.get("empty"):
                with lk:
                    chat["channels"] = []
                    chat["unread"] = {}
            return self.send_json({"ok": True})
        return fc.H.control(self, verb, path)


def main():
    fc.end_with_parent()  # tsk-rq3vxj: end with the test that started us
    import argparse
    from http.server import ThreadingHTTPServer
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    fc.reset()
    seed()
    ThreadingHTTPServer.daemon_threads = True
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print("LISTENING %d" % srv.server_address[1], flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
