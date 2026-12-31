#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""When does the phone's list of open apps close? The real bridge on a private bus, with a stand-in for KWin.

The same in a real KWin, which needs OpenGL: window-fit/test_last_window_kwin.py. Skips (exit 0) without python3-dbus,
python3-gi or dbus-daemon unless TAOS_TEST_REQUIRE_DBUS=1.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BRIDGE = os.path.join(HERE, "../bridge/taos-kwin-bridge")

# KWin's part: scripts load at once; the Overview is up while `open`, and its shortcut turns it on and off. The bridge
# must never use the shortcut when the list is down: that would open it.
KWIN = """
import sys, dbus, dbus.service, dbus.mainloop.glib
from gi.repository import GLib
dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
S = "org.kde.kwin.Scripting"
class State: open = False; toggles = 0; ignore = 0
class Scripting(dbus.service.Object):
    @dbus.service.method(S, in_signature="s", out_signature="b")
    def isScriptLoaded(self, n): return False
    @dbus.service.method(S, in_signature="ss", out_signature="i")
    def loadScript(self, p, n): return 1
    @dbus.service.method(S)
    def start(self): pass
class Effects(dbus.service.Object):
    @dbus.service.method("org.freedesktop.DBus.Properties", in_signature="ss", out_signature="v")
    def Get(self, i, p): return dbus.Array(["blur"] + (["overview"] if State.open else []), signature="s")
class Keys(dbus.service.Object):
    @dbus.service.method("org.kde.kglobalaccel.Component", in_signature="s")
    def invokeShortcut(self, n):
        State.toggles += 1
        if State.ignore: State.ignore -= 1
        else: State.open = not State.open
class Test(dbus.service.Object):
    @dbus.service.method("my.taos.Test", in_signature="bi")
    def Set(self, open_, ignore): State.open, State.toggles, State.ignore = bool(open_), 0, int(ignore)
    @dbus.service.method("my.taos.Test", out_signature="bi")
    def Read(self): return State.open, State.toggles
names = [dbus.service.BusName(n, bus) for n in ("org.kde.KWin", "org.kde.kglobalaccel")]
parts = [Scripting(bus, "/Scripting"), Effects(bus, "/Effects"), Keys(bus, "/component/kwin"), Test(bus, "/test")]
print("up", flush=True)
GLib.MainLoop().run()
"""


class Desk:
    def __init__(self, profile):
        import dbus
        self.dir = tempfile.mkdtemp(prefix="taos-last-")
        self.asked = os.path.join(self.dir, "asked")
        launcher = os.path.join(self.dir, "taos-launcher")
        with open(launcher, "w") as f:
            f.write('#!/bin/sh\necho "$@" >>"%s"\n' % self.asked)
        os.chmod(launcher, 0o755)
        env = dict(os.environ, XDG_RUNTIME_DIR=self.dir, HOME=self.dir, TAOS_KWIN_PROFILE=profile, PATH=self.dir + ":" + os.environ["PATH"])
        self.procs = [subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"], env=env, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, text=True)]
        env["DBUS_SESSION_BUS_ADDRESS"] = address = self.procs[0].stdout.readline().strip()
        self.procs.append(subprocess.Popen([sys.executable, "-c", KWIN], env=env, stdout=subprocess.PIPE, text=True))
        assert self.procs[1].stdout.readline() == "up\n"
        self.log = open(os.path.join(self.dir, "log"), "w+")
        self.procs.append(subprocess.Popen([sys.executable, BRIDGE, "daemon"], env=env, stderr=self.log))
        self.bus = dbus.bus.BusConnection(address)
        end = time.monotonic() + 15
        while not self.bus.name_has_owner("org.taos.KWinBridge"):
            assert time.monotonic() < end, "no bridge: " + open(self.log.name).read()
            time.sleep(0.05)
        self.kwin = dbus.Interface(self.bus.get_object("org.kde.KWin", "/test"), "my.taos.Test")
        self.bridge = dbus.Interface(self.bus.get_object("org.taos.KWinBridge", "/org/taos/KWinBridge"), "org.taos.KWinBridge")

    def windows(self, *names):
        self.bridge.Update(json.dumps({"windows": [{"uuid": "{%08d}" % i, "app_id": n, "title": n, "pid": 0} for i, n in enumerate(names)],
                                       "spaces": [], "last_minimised": []}))

    def result(self, wait):
        time.sleep(wait)
        said = open(self.asked).read().split("\n")[:-1] if os.path.exists(self.asked) else []
        is_open, toggles = self.kwin.Read()
        return bool(is_open), int(toggles), said

    def close(self):
        for p in reversed(self.procs):
            p.terminate()
            p.wait(timeout=5)
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)


# name, profile, the lists of windows in order, list up, shortcuts KWin misses, wanted (list up, shortcuts, launcher)
CASES = [
    ("one of two closed: the list stays", "mobile", [["a", "b"], ["a"]], True, 0, (True, 0, [])),
    ("the last closed: home", "mobile", [["a", "b"], ["b"], []], True, 0, (False, 1, ["show"])),
    ("a window that refuses to close: the list stays", "mobile", [["a"], ["a"]], True, 0, (True, 0, [])),
    ("an app that opens its next window at once: the list stays", "mobile", [["splash"], [], ["app"]], True, 0, (True, 0, [])),
    ("the last closed outside the list: nothing is opened", "mobile", [["a"], []], False, 0, (False, 0, [])),
    ("opened without a window: the list stays", "mobile", [[]], True, 0, (True, 0, [])),
    ("KWin misses the first word: asked once more", "mobile", [["a"], []], True, 1, (False, 2, ["show"])),
    ("the desktop keeps its Overview", "desktop", [["a"], []], True, 0, (True, 0, [])),
]


def main():
    try:
        import dbus  # noqa: F401
        from gi.repository import GLib  # noqa: F401
    except ImportError as e:
        print("SKIP:", e)
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_DBUS") == "1" else 0
    if not shutil.which("dbus-daemon"):
        print("SKIP: no dbus-daemon")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_DBUS") == "1" else 0
    red = 0
    for name, profile, lists, is_open, ignore, want in CASES:
        desk = Desk(profile)
        try:
            desk.kwin.Set(is_open, ignore)
            for names in lists:
                desk.windows(*names)
            got = desk.result(2.6 if ignore else 1.5)
        finally:
            desk.close()
        red += got != want
        print("%s %s%s" % ("ok  " if got == want else "FAIL", name, "" if got == want else ": %s, not %s" % (got, want)))
    print("-- %d of %d" % (len(CASES) - red, len(CASES)))
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())
