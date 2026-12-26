# SPDX-License-Identifier: AGPL-3.0-or-later
"""The person's agents on the real program: a fake sign-in socket and a fake hub, the real lock state of KWin."""
import json
import os
import re
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from saver_desktop import Desktop, black_corner, coloured, until

KEY = "tsaver_made-up-key-for-this-test"
TOKEN = "made-up-session-token"
AGENT = 40                                                   # fewer coloured pixels than one agent has
NAMES = ("Ada", "Birch", "Cedar", "Dune", "Ember", "Fjord")


class Hub:
    """Both sides of the way in. `asked`: one entry for every feed request, `keys`: how often a key was asked for."""

    def __init__(self, folder):
        self.asked, self.keys, self.level, self.silent, self.nobody, me = [], 0, "all", False, False, self
        self.began = time.time()

        class Feed(BaseHTTPRequestHandler):
            def do_GET(self):
                url = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                me.asked.append(dict(query, path=url.path, auth=self.headers.get("Authorization"),
                                     cookie=self.headers.get("Cookie"), when=time.monotonic()))
                while me.silent:
                    time.sleep(0.1)
                body = json.dumps(me.answer()).encode()
                try:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass                                     # it stopped waiting

            def log_message(self, *_):
                pass

        class Socket(socketserver.StreamRequestHandler):
            def handle(self):
                assert json.loads(self.rfile.readline()) == {"op": "saver"}
                me.keys += 1
                self.wfile.write(json.dumps({"key": KEY, "expires_in": 3600, "path": "/api/saver/v1/activity",
                                             "user_id": "u1", "base_url": me.url}).encode() + b"\n")

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Feed)
        self.http.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.http.server_port
        self.path = os.path.join(folder, "sso.sock")
        self.unix = socketserver.ThreadingUnixStreamServer(self.path, Socket)
        self.unix.daemon_threads = True
        for server in (self.http, self.unix):
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def answer(self):
        now, named = time.time(), self.level != "none"
        nodes = [{"id": "agent:%s" % n, "kind": "agent", "name": n if named else "", "colour": "#7dd3fc",
                  "mood": "working", "activity_shown": True, "facts": [], "last": now} for n in NAMES if not self.nobody]
        return {"boot": "b1", "seq": 1, "time": now, "level": self.level, "nodes": nodes, "pulses": [],
                "cards": [{"seq": int(self.began * 1000), "at": self.began, "node": "agent:Ada", "kind": "asks", "text": "May I go on?"}]
                if named and not self.nobody else []}

    def close(self):
        self.silent = False
        for server in (self.http, self.unix):
            server.shutdown()
            server.server_close()


def sign_in(desktop, hub):
    folder = os.path.join(desktop.env["XDG_RUNTIME_DIR"], "taos")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    path = os.path.join(folder, "session")
    with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump({"v": 1, "base_url": hub.url, "user_agent": "t", "session": TOKEN, "csrf": TOKEN}, f)
    os.replace(path + ".new", path)                          # whole at once, as the desktop writes it
    return path


def live_picture(saver, probe, shots):
    d = Desktop(saver, probe)
    hub = Hub(d.dir)
    env = {"TAOS_DESKTOP_SSO_SOCKET": hub.path}
    try:
        p = d.start_saver("--open", env=env)
        p.drawing()
        time.sleep(3)
        assert not hub.asked and not hub.keys, "it asked although nobody is signed in"
        alone = coloured(d.grab())
        assert alone < AGENT, "colour in the picture although nobody is signed in: %d pixels" % alone
        session = sign_in(d, hub)
        until(lambda: hub.asked, "the first request for the feed", 45)
        first = hub.asked[0]
        assert first["path"] == "/api/saver/v1/activity" and first["auth"] == "Bearer " + KEY, first
        assert first["locked"] == "0" and first["cookie"] is None, first
        print("ok    nobody signed in: nothing asked; after the sign-in the feed is asked for, open")

        until(lambda: len(hub.asked) >= 4, "a request every 2 seconds", 12)
        time.sleep(6)                                        # what happened is played 5 seconds later
        there = coloured(d.grab())
        assert there >= AGENT * len(NAMES), "the agents are not drawn: %d coloured pixels" % there
        if shots:
            d.photo(os.path.join(shots, "live-all.png"))
        for name in ("cmdline", "environ"):
            with open("/proc/%d/%s" % (p.p.pid, name), "rb") as f:
                assert KEY.encode() not in f.read(), "the key is in " + name
        assert KEY not in p.errors and TOKEN not in p.errors and KEY not in p.read(p.out), "a secret in the output"
        for folder, _, files in os.walk(d.env["XDG_RUNTIME_DIR"]):
            for name in files:
                if os.path.isfile(os.path.join(folder, name)):
                    with open(os.path.join(folder, name), "rb") as f:
                        assert KEY.encode() not in f.read(), "the key is in " + name
        print("ok    asked again and again, the key in no argument, environment, output or runtime file")

        hub.silent, lines = True, p.lines
        time.sleep(10)
        assert p.p.poll() is None and p.lines - lines >= 8, "the picture stalled: %d lines" % (p.lines - lines)
        hub.silent = False
        print("ok    a hub that says nothing for 10 seconds does not stop the picture")

        before = len(hub.asked)
        until(lambda: len(hub.asked) > before, "requests again", 20)
        os.unlink(session)
        time.sleep(1)
        before = len(hub.asked)
        time.sleep(5)
        assert len(hub.asked) == before, "it went on asking after the sign-out"
        assert p.p.poll() is None, "the sign-out ended the picture"
        after = coloured(d.grab())
        assert after < AGENT, "agents still drawn after the sign-out: %d coloured pixels" % after
        print("ok    signed out while it plays: nothing more is asked, the agents are gone, the picture goes on")
        print("      coloured pixels: %d nobody, %d signed in, %d signed out" % (alone, there, after))

        sign_in(d, hub)
        until(lambda: len(hub.asked) > before, "requests again after a new sign-in", 45)
        print("ok    signed in again: asked again")

        # Last: behind the lock screen an open picture cannot draw and ends itself; taos-power starts the locked one.
        d.lock()
        until(d.locked, "the lock", 10)
        at = time.monotonic()
        until(lambda: any(a["locked"] == "1" for a in hub.asked), "a request as a locked picture", 10)
        time.sleep(3)
        late = [a for a in hub.asked if a["when"] > at + 1 and a["locked"] != "1"]
        assert not late, "asked as an open picture while locked: %s" % late
        locks = {a.get("lock") for a in hub.asked if a["locked"] == "1"}
        assert len(locks) == 1 and re.fullmatch("[0-9a-f]{32}", locks.pop()), locks
        print("ok    the lock while it plays: from then on only asked for as locked, with one lock value")
    except BaseException:
        for s in d.savers:
            print("---- saver%d" % s.number, s.p.poll(), s.errors[-1500:])
        print("---- asked", hub.keys, hub.asked[-4:])
        raise
    finally:
        d.close()
        hub.close()


def live_locked(saver, probe, shots):
    """The picture that taos-power starts above the lock screen: `--locked` from its first moment."""
    d = Desktop(saver, probe)
    hub = Hub(d.dir)
    env = {"TAOS_DESKTOP_SSO_SOCKET": hub.path}
    try:
        sign_in(d, hub)
        d.lock()
        until(lambda: d.grab().lock_screen, "the taOS lock screen", 20)
        p = d.start_saver("--locked", env=env)
        p.drawing()
        until(lambda: len(hub.asked) >= 3, "requests for the feed", 45)
        assert all(a["locked"] == "1" for a in hub.asked), "asked as an open picture: %s" % hub.asked
        locks = {a.get("lock") for a in hub.asked}
        assert len(locks) == 1 and re.fullmatch("[0-9a-f]{32}", locks.pop()), locks
        until(lambda: black_corner(d.grab()), "the picture above the lock screen", 10)
        time.sleep(6)
        there = coloured(d.grab())
        if shots:
            d.photo(os.path.join(shots, "live-locked.png"))
        assert d.locked() and there >= AGENT * len(NAMES), "the agents are not drawn: %d coloured pixels" % there
        print("ok    --locked: only asked for as locked, with one lock value; the agents are drawn (%d pixels)" % there)

        hub.nobody = True                                    # the person's setting: nothing while locked
        until(lambda: coloured(d.grab()) < AGENT, "the agents going away", 30)
        assert d.locked() and p.p.poll() is None
        print("ok    --locked: an answer without agents takes them off the picture")
    except BaseException:
        for s in d.savers:
            print("---- saver%d" % s.number, s.p.poll(), s.errors[-1500:])
        print("---- asked", hub.keys, hub.asked[-4:])
        raise
    finally:
        d.close()
        hub.close()
