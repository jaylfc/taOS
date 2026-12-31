#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fake of the controller's desktop sign-in socket (tinyagentos/desktop_sso.py) for the native tests.

  fake_sso.py <socket path> <fake controller url> [unlinked|node|pending|unpaired|denied]

Answers {"op":"session"} with a real session of the fake controller (it logs in over HTTP), or
{"error":"unlinked"}; {"op":"release"} with {"ok":true} and logs out that session. Prints READY.
The node modes fake the worker node's sign-in service (tinyagentos/worker/node_signin.py): "node"
adds base_url (the hub the session belongs to), "pending" answers pending_approval, "unpaired"
answers unpaired, "denied" answers approval_denied. "@FILE" reads the mode from FILE at every request
and writes one line to FILE.asked for each."""
import asyncio, json, os, sys, urllib.request

from fake_controller import end_with_parent  # tsk-rq3vxj: shared, defined once

sock, base = sys.argv[1], sys.argv[2]
mode = sys.argv[3] if len(sys.argv) > 3 else ""
mode_file = mode[1:] if mode.startswith("@") else ""
unlinked = mode == "unlinked"
UA = "taOS-desktop-session/1"
issued = []


def login():
    sess = csrf = None
    req = urllib.request.Request(base + "/auth/login", data=json.dumps({"username": "alex", "password": "hunter2-secret-pw"}).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req) as r:
        for h in r.headers.get_all("Set-Cookie"):
            if h.startswith("taos_session="):
                sess = h.split(";")[0].split("=", 1)[1]
            if h.startswith("csrf_token="):
                csrf = h.split(";")[0].split("=", 1)[1]
    return sess, csrf


async def handle(reader, writer):
    global mode, unlinked
    req = json.loads((await reader.readline()) or b"{}")
    if mode_file:
        with open(mode_file) as f:
            mode = f.read().strip()
        unlinked = mode == "unlinked"
        with open(mode_file + ".asked", "a") as f:
            f.write("x\n")
    if req.get("op") == "session":
        out = {"error": "unlinked"}
        if mode == "pending":
            out = {"error": "pending_approval"}
        elif mode == "unpaired":
            out = {"error": "unpaired"}
        elif mode == "denied":
            out = {"error": "approval_denied"}
        elif not unlinked:
            sess, csrf = login()  # the fake controller hands out its CSRF token at login; the real one sets it on the first GET
            out = {"session": sess, "csrf": csrf, "user_agent": UA, "expires_in": 3600, "username": "alex"}
            if mode == "node":
                out["base_url"] = base
        if "session" in out:
            issued.append(out["session"])
    else:
        out = {"ok": True}
    writer.write(json.dumps(out).encode() + b"\n")
    await writer.drain()
    writer.close()


async def main():
    end_with_parent()  # tsk-rq3vxj: end with the test that started us
    if os.path.exists(sock):
        os.unlink(sock)
    await asyncio.start_unix_server(handle, path=sock)
    print("READY", flush=True)
    await asyncio.Event().wait()

asyncio.run(main())
