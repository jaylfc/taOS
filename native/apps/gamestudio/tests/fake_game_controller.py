#!/usr/bin/env python3
"""The Messages fake controller (same routes, same /ws/chat) plus what Game Studio needs from it.

Adds POST /api/chat/channels (the admin route that makes a channel) and a control route that plays the agent:
  POST /__fake/game {"say": {"channel": "<id or name>", "author": "alpha", "content": "..."}}   an agent message
                    {"say": {"channel": "...", "kind": "user", "content": "..."}}                the person's own message
                    {"thinking": {"channel": "...", "slug": "alpha", "state": "start", "phase": "tool", "detail": "x"}}
                    {"deny_channels": true}     the next channel creation is refused (not an admin)
                    {"no_agents": true}         the agent list is empty
  GET  /__fake/game -> {"created": [...channels made...]}
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "messages", "tests"))
import fake_chat_controller as cc  # noqa: E402

game = {"created": [], "deny": False}


def channel_id(ref):
    for c in cc.chat["channels"]:
        if c["id"] == ref or c["name"] == ref:
            return c["id"]
    return ref


class H(cc.H):
    def r_POST(self, path, q):
        if path == "/api/chat/channels":
            body = self.body()
            if game["deny"]:
                return self.send_json({"detail": "Admin access required"}, 403)
            with cc.lk:
                cc.chat["seq"] += 1
                ch = dict(id="ch-g%d" % cc.chat["seq"], name=body["name"], type=body.get("type", "topic"),
                          description=body.get("description", ""), topic="", members=body.get("members") or [],
                          created_at=time.time(), last_message_at=time.time(), last_preview="",
                          last_preview_author="", settings={})
                cc.chat["channels"].append(ch)
                cc.chat["messages"][ch["id"]] = []
                game["created"].append(ch)
            return self.send_json(ch)
        return cc.H.r_POST(self, path, q)

    def control(self, verb, path):
        if path == "/__fake/game":
            if verb == "GET":
                with cc.lk:
                    return self.send_json(dict(created=game["created"]))
            b = self.body()
            if "deny_channels" in b:
                game["deny"] = bool(b["deny_channels"])
            if b.get("no_agents"):
                with cc.lk:
                    cc.chat["agents"] = []
            if "say" in b:
                s = b["say"]
                cid = channel_id(s["channel"])
                with cc.lk:
                    cc.chat["seq"] += 1
                    who = s.get("kind", "agent")
                    msg = dict(id="g%d" % cc.chat["seq"], channel_id=cid,
                               author_id=s.get("author", "user" if who == "user" else "alpha"),
                               author_type=who, content=s["content"], content_type="text",
                               created_at=time.time(), state="complete")
                    cc.chat["messages"].setdefault(cid, []).append(msg)
                cc.broadcast(cid, dict(type="message", **msg))
            if "thinking" in b:
                t = b["thinking"]
                cc.broadcast(channel_id(t["channel"]), dict(type="thinking", slug=t.get("slug", "alpha"),
                                                             state=t.get("state", "start"), phase=t.get("phase", ""),
                                                             detail=t.get("detail", "")))
            return self.send_json({"ok": True})
        return cc.H.control(self, verb, path)


def main():
    import argparse
    from http.server import ThreadingHTTPServer
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    a = ap.parse_args()
    cc.fc.reset()
    cc.seed()
    ThreadingHTTPServer.daemon_threads = True
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print("LISTENING %d" % srv.server_address[1], flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
