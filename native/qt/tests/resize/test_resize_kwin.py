#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A TaosWindow is resized with a real pointer in a private virtual KWin (never the person's session).

    python3 test_resize_kwin.py <resize_probe>

The pointer is KWin's own fake input protocol (org_kde_kwin_fake_input), allowed for this private compositor with
KWIN_WAYLAND_NO_PERMISSION_CHECKS=1; sizes are read from KWin itself by a KWin script. Needs kwin_wayland (with a
decoration plugin, for the framed control case), dbus-daemon and dbus-send; skipped without them unless
TAOS_TEST_REQUIRE_KWIN=1. The environment must already let the probe find its Qt.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "kwin", "tests", "window-fit"))
from wlclient import Wire, string  # noqa: E402

# The probe's own Qt settings must not reach the system KWin (a different Qt).
CLIENT_ONLY = ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML_IMPORT_PATH", "QT_QPA_PLATFORM")
BTN_LEFT = 0x110
PROBE = """
workspace.windowList().forEach(function (w) {
    if (!w.normalWindow) return;
    var f = w.frameGeometry, c = w.clientGeometry;
    print("PROBE %s " + JSON.stringify({ x: f.x, y: f.y, w: f.width, h: f.height }));
});
print("PROBE %s end");
"""


class Desk:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="taos-resize-")
        self.procs, self.app, self.seq = [], None, 0
        run = os.path.join(self.dir, "run")
        os.mkdir(run, 0o700)
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "TAOS_PHONE_CHROME")}
        env.update(HOME=self.dir, XDG_RUNTIME_DIR=run, TMPDIR=self.dir, XDG_CONFIG_HOME=self.dir + "/config",
                   XDG_CACHE_HOME=self.dir + "/cache", XDG_DATA_HOME=self.dir + "/data",
                   TAOS_URL="http://127.0.0.1:9", QT_FORCE_STDERR_LOGGING="1",
                   QT_LOGGING_RULES="js.debug=true;kwin_scripting.debug=true")
        os.mkdir(env["XDG_CONFIG_HOME"])
        with open(env["XDG_CONFIG_HOME"] + "/kwinrc", "w") as f:
            f.write("[Windows]\nPlacement=Centered\nElectricBorderMaximize=false\nElectricBorderTiling=false\n")
        kwin_env = {k: v for k, v in env.items() if k not in CLIENT_ONLY}
        bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], env=kwin_env,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.procs.append(bus)
        env["DBUS_SESSION_BUS_ADDRESS"] = kwin_env["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().strip()
        self.env, self.kwin_env = env, kwin_env
        kwin_env.update(KWIN_COMPOSE="Q", KWIN_WAYLAND_NO_PERMISSION_CHECKS="1")
        self.spawn(["kwin_wayland", "--virtual", "--width", "1600", "--height", "1000", "--no-lockscreen",
                    "--no-global-shortcuts", "--socket", "wayland-r"], kwin_env, "kwin.log")
        self.until(lambda: os.path.exists(run + "/wayland-r"), "KWin's socket")
        env["WAYLAND_DISPLAY"] = "wayland-r"
        self.until(lambda: self.dbus("/Scripting", "org.freedesktop.DBus.Peer.Ping"), "KWin scripting")
        os.environ.update(XDG_RUNTIME_DIR=run, WAYLAND_DISPLAY="wayland-r")
        self.wl = Wire()
        self.wl.registry()
        self.fake = self.wl.bind("org_kde_kwin_fake_input", 4)
        self.wl.send(self.fake, 0, string("test_resize_kwin") + string("test"))
        self.wl.roundtrip()

    def spawn(self, cmd, env, log):
        with open(os.path.join(self.dir, log), "wb") as f:
            p = subprocess.Popen(cmd, env=env, stdout=f, stderr=f, stdin=subprocess.DEVNULL)
        self.procs.append(p)
        return p

    def read(self, name):
        try:
            with open(os.path.join(self.dir, name), errors="replace") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def until(self, what, label, seconds=40):
        end = time.time() + seconds
        while time.time() < end:
            v = what()
            if v:
                return v
            time.sleep(0.1)
        raise RuntimeError("no " + label + "\n" + self.read("kwin.log")[-3000:] + self.read("app.log")[-3000:])

    def dbus(self, path, method, *args):
        r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.kde.KWin", path, method, *args],
                           env=self.kwin_env, capture_output=True, text=True, timeout=20)
        return r.stdout if r.returncode == 0 else None

    def geometry(self):
        """The probe window's frame, as KWin has it, or None."""
        self.seq += 1
        mark = "g%d" % self.seq
        script = os.path.join(self.dir, mark + ".js")
        with open(script, "w") as f:
            f.write(PROBE % (mark, mark))
        out = self.dbus("/Scripting", "org.kde.kwin.Scripting.loadScript", "string:" + script, "string:" + mark)
        number = out.split()[-1]
        self.dbus("/Scripting/Script" + number, "org.kde.kwin.Script.run")
        self.until(lambda: "PROBE %s end" % mark in self.read("kwin.log"), "the probe")
        self.dbus("/Scripting", "org.kde.kwin.Scripting.unloadScript", "string:" + mark)
        found = [line.split("PROBE %s " % mark, 1)[1] for line in self.read("kwin.log").splitlines()
                 if "PROBE %s {" % mark in line]
        return json.loads(found[-1]) if found else None

    def start(self, *args, **env):
        self.stop_app()
        here = os.path.join(HERE, "probe.qml")
        self.app = self.spawn([sys.argv[1], here, *args], dict(self.env, QT_QPA_PLATFORM="wayland", **env), "app.log")
        self.until(lambda: "HANDLES" in self.read("app.log"), "the probe window")
        return self.until(self.geometry, "a window in KWin")

    def stop_app(self):
        if self.app and self.app.poll() is None:
            self.app.terminate()
            self.app.wait(10)

    # ---- the pointer -------------------------------------------------------
    def move(self, x, y):
        self.wl.send(self.fake, 9, struct.pack("=ii", int(x * 256), int(y * 256)))
        self.wl.roundtrip()

    def button(self, down):
        self.wl.send(self.fake, 2, struct.pack("=II", BTN_LEFT, 1 if down else 0))
        self.wl.roundtrip()

    def drag(self, x, y, dx, dy):
        self.move(x, y)
        time.sleep(0.2)
        self.button(True)
        time.sleep(0.3)   # the client's resize request reaches KWin before the pointer goes on
        for i in range(1, 9):
            self.move(x + dx * i / 8, y + dy * i / 8)
            time.sleep(0.04)
        time.sleep(0.2)
        self.button(False)
        time.sleep(0.6)
        return self.geometry()

    def click(self, x, y):
        self.move(x, y)
        time.sleep(0.2)
        self.button(True)
        time.sleep(0.05)
        self.button(False)
        time.sleep(0.5)

    def close(self):
        self.stop_app()
        for p in reversed(self.procs):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()
        shutil.rmtree(self.dir, ignore_errors=True)


fails = 0


def check(ok, text):
    global fails
    print(("PASS  " if ok else "FAIL  ") + text, flush=True)
    fails += 0 if ok else 1


def size(g):
    return "%dx%d" % (g["w"], g["h"])


# name, where to press (from the window's frame), how far to drag, the change in size expected
DRAGS = [
    ("right edge", lambda g: (g["x"] + g["w"] - 1, g["y"] + g["h"] / 2), (80, 0), (80, 0)),
    ("left edge", lambda g: (g["x"] + 3, g["y"] + g["h"] / 2), (-60, 0), (60, 0)),
    ("bottom edge", lambda g: (g["x"] + g["w"] / 2, g["y"] + g["h"] - 3), (0, 70), (0, 70)),
    ("top edge", lambda g: (g["x"] + g["w"] / 2, g["y"] + 2), (0, -50), (0, 50)),
    ("bottom right corner", lambda g: (g["x"] + g["w"] - 3, g["y"] + g["h"] - 3), (50, 40), (50, 40)),
    ("top left corner", lambda g: (g["x"] + 2, g["y"] + 2), (-40, -30), (40, 30)),
    ("top right corner", lambda g: (g["x"] + g["w"] - 12, g["y"] + 2), (40, -30), (40, 30)),
    ("bottom left corner", lambda g: (g["x"] + 2, g["y"] + g["h"] - 12), (-40, 30), (40, 30)),
]


def run(desk):
    for name, at, move, want in DRAGS:
        g = desk.start()
        after = desk.drag(*at(g), *move)
        got = (after["w"] - g["w"], after["h"] - g["h"])
        check(abs(got[0] - want[0]) <= 3 and abs(got[1] - want[1]) <= 3,
              "%s: %s -> %s" % (name, size(g), size(after)))

    g = desk.start()
    after = desk.drag(g["x"] + g["w"] - 2, g["y"] + g["h"] / 2, -600, 0)
    check(after["w"] == 300, "right edge past the minimum: %s -> %s (minimum 300)" % (size(g), size(after)))

    # every row below the 3 px strip moves, as on KWin's own title bar (kwin/tests/window-fit/test_window_feel_kwin.py)
    for row in (3, 5, 10, 18):
        g = desk.start()
        after = desk.drag(g["x"] + g["w"] / 2, g["y"] + row, 90, 60)
        check(size(after) == size(g) and after["x"] - g["x"] > 50,
              "title bar row %d moves: %d,%d -> %d,%d, %s" % (row, g["x"], g["y"], after["x"], after["y"], size(after)))

    g = desk.start()
    after = desk.drag(g["x"] + g["w"] - 5, g["y"] + 40, 0, 60)   # the scroll bar's handle, 2 to 8 px in
    check("SCROLL" in desk.read("app.log") and size(after) == size(g),
          "a drag on the scroll bar at the right edge scrolls and does not resize (%s)" % size(after))

    g = desk.start()
    desk.click(g["x"] + 9, g["y"] + g["h"] - 9)   # 3 px inside the button's corner nearest both edges
    check("BUTTON" in desk.read("app.log"), "a button 6 px from the left and bottom edges is clicked")

    for name, dx, dy in (("its outer corner", 10, 7), ("its centre", 20, 16)):
        g = desk.start()
        desk.click(g["x"] + dx, g["y"] + dy)
        check(desk.app.poll() is not None, "the close button is clicked at " + name)

    for label, args, env in (("phone mode", (), {"TAOS_PHONE_CHROME": "1"}), ("maximised", ("--maximized",), {})):
        g = desk.start(*args, **env)
        check("HANDLES false" in desk.read("app.log"), label + " has no strips")
        after = desk.drag(g["x"] + g["w"] - 1, g["y"] + g["h"] / 2, -80, 0)
        check(size(after) == size(g), "%s: a drag on the right edge changes nothing (%s)" % (label, size(after)))

    g = desk.start("--fixed-width")
    after = desk.drag(g["x"] + g["w"] - 2, g["y"] + g["h"] - 2, 80, 60)
    check(after["w"] == g["w"] and abs(after["h"] - g["h"] - 60) <= 3,
          "fixed width: the bottom right corner changes the height only: %s -> %s" % (size(g), size(after)))

    g = desk.start("--framed")   # the control: KWin's own frame resizes, with no strips of ours
    check("HANDLES false" in desk.read("app.log"), "a window with KWin's title bar has no strips")
    after = desk.drag(g["x"] + g["w"] - 1, g["y"] + g["h"] - 1, 60, 40)
    check(after["w"] > g["w"] and after["h"] > g["h"],
          "control, KWin's own frame: %s -> %s" % (size(g), size(after)))


def main():
    missing = [t for t in ("kwin_wayland", "dbus-daemon", "dbus-send") if not shutil.which(t)]
    if missing:
        print("SKIP: %s not installed" % ", ".join(missing))
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    desk = Desk()
    try:
        run(desk)
    finally:
        desk.close()
    print("fails=%d" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
