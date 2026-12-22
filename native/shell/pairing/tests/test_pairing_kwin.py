#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The built taos-bar in a real KWin (virtual output, no screen needed), with a fake controller.

Checks what only a real compositor can: the dialog appears by itself above the windows, the window that had the
keyboard keeps it, the code in KWin's own screenshot decodes, and locking the desktop takes it away.

Needs kwin_wayland, dbus-daemon, dbus-send, python3-dbus, foot and zbarimg.

A machine with no GPU (a CI container) cannot screenshot KWin from inside: with sway and grim installed, KWin
then runs nested in a headless sway and grim takes the picture of what KWin drew (--nested).

    python3 test_pairing_kwin.py <taos-bar> [--scale 1] [--variant dark] [--shots DIR]

The environment must already let taos-bar find Qt (LD_LIBRARY_PATH, QT_PLUGIN_PATH, QML_IMPORT_PATH).
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCAN = "Zk3v9-TESTONLY_scanSecretNotARealOne0123456"
QR = "taos-pair:1:" + "a" * 64 + ":" + SCAN
# Qt's own settings for the shell must not reach the system KWin and its helpers (a different Qt).
SHELL_ONLY = ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML_IMPORT_PATH")

state = {"request": None, "streams": [], "active": 0, "decisions": []}


class Controller(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, status=200):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/events/stream":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            state["streams"].append(self.wfile)
            try:
                while True:
                    self.wfile.write(b":keepalive\n\n")
                    self.wfile.flush()
                    time.sleep(2)
            except OSError:
                return
        elif self.path == "/api/devices/pair-requests/active":
            state["active"] += 1
            self.send({"request": state["request"]})
        else:
            self.send({}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        state["decisions"].append(body)
        self.send({"status": "ok"})


def make(kind="waiting"):
    until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=600)
    return {"id": "r1", "display_name": "Kitchen Slate", "platform": "embedded", "address": "fd00::17",
            "verify_code": "482913", "state": "scanned" if kind == "scanned" else "waiting",
            "expires_at": until.isoformat(), "qr_text": QR if kind == "waiting" else None,
            "qr_unavailable_reason": None}


def event(what):
    line = b"data: " + json.dumps({"type": "device_pair_request", "payload": {"id": "r1", "state": what}}).encode()
    for w in list(state["streams"]):
        try:
            w.write(line + b"\n\n")
            w.flush()
        except OSError:
            state["streams"].remove(w)


def until(cond, what, seconds=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.1)
    raise AssertionError("no %s after %ss" % (what, seconds))


class Desktop:
    def __init__(self, bar, scale, variant, nested):
        self.dir = tempfile.mkdtemp(prefix="taos-pair-kwin.")
        self.procs = []
        self.seq = 0
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY")}
        for name in ("XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "HOME",
                     "TMPDIR"):
            env[name] = os.path.join(self.dir, name)
            os.makedirs(env[name], mode=0o700)
        system = {k: v for k, v in env.items() if k not in SHELL_ONLY}
        system["KWIN_SCREENSHOT_NO_PERMISSION_CHECKS"] = "1"
        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], env=system,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.procs.append(bus)
        address = bus.stdout.readline().strip()
        env["DBUS_SESSION_BUS_ADDRESS"] = system["DBUS_SESSION_BUS_ADDRESS"] = address
        self.env, self.system = env, system
        self.outer = None
        backend = ["--virtual"]
        if nested:
            self.outer = self.start_sway(int(1920 * float(scale)), int(1080 * float(scale)))
            backend = ["--wayland-display", self.outer]
        self.spawn(["kwin_wayland", *backend, "--width", "1920", "--height", "1080", "--scale", str(scale),
                    "--socket", "wayland-t"], "kwin.log", system)
        until(lambda: os.path.exists(os.path.join(env["XDG_RUNTIME_DIR"], "wayland-t")), "KWin's socket")
        env["WAYLAND_DISPLAY"] = system["WAYLAND_DISPLAY"] = "wayland-t"
        until(lambda: self.dbus("org.kde.KWin", "/Scripting", "org.freedesktop.DBus.Peer.Ping") is not None,
              "KWin scripting")
        until(lambda: self.dbus("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
                                "org.freedesktop.ScreenSaver.GetActive") is not None, "KWin's lock service")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Controller)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        os.makedirs(os.path.join(env["XDG_RUNTIME_DIR"], "taos"), mode=0o700)
        fd = os.open(os.path.join(env["XDG_RUNTIME_DIR"], "taos/session"), os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"v": 1, "base_url": "http://127.0.0.1:%d" % self.server.server_port, "user_agent": "test",
                       "session": "s", "csrf": "c"}, f)
        bar_env = dict(env, QT_LOGGING_RULES="*.debug=true", TAOS_THEME_VARIANT=variant)
        self.spawn([bar, "--variant", variant, "--reduce-motion"], "bar.log", bar_env)
        until(lambda: state["active"] > 0, "the bar asking the controller")

    def start_sway(self, width, height):
        config = os.path.join(self.dir, "sway.conf")
        with open(config, "w") as f:
            f.write("output * resolution %dx%d\ndefault_border none\nfor_window [title=\".*\"] fullscreen enable\n"
                    % (width, height))
        env = dict(self.system, WLR_BACKENDS="headless", WLR_RENDERER="pixman", WLR_LIBINPUT_NO_DEVICES="1")
        self.spawn(["sway", "-c", config], "sway.log", env)
        run = self.env["XDG_RUNTIME_DIR"]
        until(lambda: any(n.startswith("wayland-") and not n.endswith(".lock") for n in os.listdir(run)), "sway")
        return next(n for n in os.listdir(run) if n.startswith("wayland-") and not n.endswith(".lock"))

    def spawn(self, argv, log, env):
        with open(os.path.join(self.dir, log), "ab") as f:
            p = subprocess.Popen(argv, env=env, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        self.procs.append(p)
        return p

    def read(self, log):
        with open(os.path.join(self.dir, log), errors="replace") as f:
            return f.read()

    def dbus(self, dest, path, method, *args):
        r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=" + dest, path, method, *args],
                           env=self.system, capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def windows(self):
        """{active: app id of the window with the keyboard, windows: [...]} from a one-shot KWin script."""
        self.seq += 1
        token = "p%d" % self.seq
        path = os.path.join(self.dir, token + ".js")
        with open(path, "w") as f:
            f.write('var a = workspace.activeWindow; print("%s " + JSON.stringify({active: a ? String(a.resourceClass) + "/" '
                    '+ a.caption : "", screen: [workspace.virtualScreenSize.width, workspace.virtualScreenSize.height], windows: workspace.windowList().map(function (w) { var g = w.frameGeometry; '
                    'return {app: String(w.resourceClass), title: w.caption, layer: w.layer, x: g.x, y: g.y, '
                    'w: g.width, h: g.height}; })}));' % token)
        out = self.dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", "string:" + path,
                        "string:" + token)
        sid = int(out.split("int32")[1].split()[0])
        self.dbus("org.kde.KWin", "/Scripting/Script%d" % sid, "org.kde.kwin.Script.run")
        mark = token + " {"
        until(lambda: any(mark in l for l in self.read("kwin.log").split("\n")[:-1]), "the probe")
        self.dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", "string:" + token)
        return json.loads(self.read("kwin.log").split(token + " ", 1)[1].split("\n")[0])

    def screenshot(self, png):
        """A picture of the workspace, in device pixels."""
        if self.outer:
            subprocess.run(["grim", png], env=dict(self.system, WAYLAND_DISPLAY=self.outer), check=True, timeout=60)
            return
        code = """
import os, sys, dbus, zlib, struct
bus = dbus.SessionBus()
shot = dbus.Interface(bus.get_object("org.kde.KWin", "/org/kde/KWin/ScreenShot2"), "org.kde.KWin.ScreenShot2")
r, w = os.pipe()
import threading
data = bytearray()
def drain():
    while True:
        b = os.read(r, 1 << 20)
        if not b:
            break
        data.extend(b)
t = threading.Thread(target=drain); t.start()
meta = shot.CaptureWorkspace({"native-resolution": True}, dbus.types.UnixFd(w))
os.close(w); t.join()
width, height, stride = int(meta["width"]), int(meta["height"]), int(meta["stride"])
rows = b""
for y in range(height):
    line = data[y * stride:y * stride + width * 4]
    rgb = bytearray(width * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = line[2::4], line[1::4], line[0::4]
    rows += b"\\0" + bytes(rgb)
def chunk(k, d):
    return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
open(sys.argv[1], "wb").write(b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                              + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))
"""
        subprocess.run([sys.executable, "-c", code, png], env=self.system, check=True, timeout=60)

    def close(self):
        self.server.shutdown()
        for p in reversed(self.procs):
            p.terminate()
        for p in self.procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        shutil.rmtree(self.dir, ignore_errors=True)


def dialog(d):
    return [w for w in d.windows()["windows"] if w["title"] == "Pair a new device"
            or (w["app"] == "taos-bar" and 400 < w["w"] < 900 and w["h"] > 200)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bar")
    ap.add_argument("--scale", default="1")
    ap.add_argument("--variant", default="dark")
    ap.add_argument("--shots")
    ap.add_argument("--nested", action="store_true")
    a = ap.parse_args()
    d = Desktop(os.path.abspath(a.bar), a.scale, a.variant, a.nested)
    shots = a.shots or d.dir
    os.makedirs(shots, exist_ok=True)
    ok = False
    try:
        # A terminal the person is typing in.
        d.spawn(["foot", "--app-id=typing"], "foot.log", d.system)
        until(lambda: d.windows()["active"].startswith("typing/"), "the terminal having the keyboard")
        state["request"] = make()
        event("new")
        until(lambda: dialog(d), "the dialog")
        time.sleep(1.5)
        seen = d.windows()
        print("windows:", json.dumps(seen))
        assert seen["active"].startswith("typing/"), "the dialog took the keyboard from %s" % seen["active"]
        box = dialog(d)[0]
        assert abs(box["x"] + box["w"] / 2 - seen["screen"][0] / 2) < 3, "not centred: %s on %s" % (box, seen["screen"])
        png = os.path.join(shots, "kwin-waiting-%s-x%s.png" % (a.variant, a.scale))
        d.screenshot(png)
        got = subprocess.run(["zbarimg", "--quiet", "--raw", png], capture_output=True, text=True, timeout=60).stdout.strip()
        assert got == QR, "the code in KWin's screenshot does not decode (%d characters read)" % len(got)
        print("ok   appears by itself, centred, the terminal keeps the keyboard, the code decodes")

        state["request"] = make("scanned")
        event("scanned")
        time.sleep(1.5)
        assert d.windows()["active"].startswith("typing/"), "the scan moved the keyboard"
        d.screenshot(os.path.join(shots, "kwin-scanned-%s-x%s.png" % (a.variant, a.scale)))
        print("ok   scanned state, keyboard still with the terminal")

        d.dbus("org.kde.kglobalaccel", "/component/taos_pairing", "org.kde.kglobalaccel.Component.invokeShortcut",
               "string:focus")
        until(lambda: d.windows()["active"].startswith("taos-bar/"), "the dialog having the keyboard after its key", 10)
        print("ok   its key hands the dialog the keyboard")

        d.dbus("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver.Lock")
        until(lambda: not dialog(d), "the dialog leaving on lock")
        assert not state["decisions"], "locking sent an answer: %s" % state["decisions"]
        print("ok   gone while locked, nothing sent")
        assert SCAN not in d.read("bar.log") and SCAN not in d.read("kwin.log"), "the code text is in a log"
        print("ok   the code text is in no log")
        ok = True
    finally:
        if not ok:
            for log in ("bar.log", "kwin.log"):
                print("----", log, "\n", d.read(log)[-3000:].replace(SCAN, "<scan secret>"))
        d.close()


if __name__ == "__main__":
    main()
