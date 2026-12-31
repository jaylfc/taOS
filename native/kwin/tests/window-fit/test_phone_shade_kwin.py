#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The phone's pull-down panel in a real KWin: a finger pulls it out of the bar and puts it away again.

What only a compositor can show: the finger keeps its touch while the bar's window grows under it, the maximised
window below does not move or change its size by a single pixel, a lock takes the panel away at once, and the
panel's Night light tile switches KWin's own night light.

Needs what test_home_rotation_kwin.py needs, and kwriteconfig6 and busctl. Skips (exit 0) without kwin_wayland unless TAOS_TEST_REQUIRE_KWIN=1.
"""
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pointer import Pointer  # noqa: E402
from test_home_rotation_kwin import H, ROOT_DEFAULT, SCALE, W, Session, find, skip  # noqa: E402

BAR, WIDE, HIGH = 64, W * SCALE, H * SCALE   # KWin's virtual display starts at scale 1

# The lock screen's answers (KWin runs without one here). SetActive is this test's own.
LOCK = """
import dbus, dbus.service, dbus.mainloop.glib
from gi.repository import GLib
dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
NAME = "org.freedesktop.ScreenSaver"
class Lock(dbus.service.Object):
    on = False
    @dbus.service.method(NAME, out_signature="b")
    def GetActive(self): return self.on
    @dbus.service.method(NAME, in_signature="b")
    def SetActive(self, on):
        self.on = bool(on)
        self.ActiveChanged(self.on)
    @dbus.service.signal(NAME, signature="b")
    def ActiveChanged(self, on): pass
name = dbus.service.BusName(NAME, dbus.SessionBus(), do_not_queue=True)
lock = Lock(name, "/org/freedesktop/ScreenSaver")
print("lock ready", flush=True)
GLib.MainLoop().run()
"""


def one(s, needle):
    hits = find(s.surfaces()["items"], needle)
    if len(hits) != 1:
        raise RuntimeError("%d windows called %s" % (len(hits), needle))
    return tuple(hits[0][k] for k in ("x", "y", "w", "h"))


def expect(s, what, bar_height, below, seconds=5):
    want, end = (0, 0, WIDE, bar_height), time.monotonic() + seconds
    while True:
        bar, window = one(s, "taos-bar"), one(s, "taos-below")
        if window != below:
            raise RuntimeError("%s: the window below moved from %s to %s" % (what, below, window))
        if bar == want:
            print("ok  %s: bar %s, window below %s" % (what, bar, window))
            return
        if time.monotonic() > end:
            raise RuntimeError("%s: bar is %s, not %s\n%s" % (what, bar, want, s.read("bar")[-800:]))
        time.sleep(0.05)


def lock(s, on):
    subprocess.check_call(["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.ScreenSaver",
                           "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver.SetActive",
                           "boolean:" + ("true" if on else "false")], env=s.env, stdout=subprocess.DEVNULL)


def night_light(s, prop):
    out = subprocess.check_output(["busctl", "--user", "get-property", "org.kde.KWin", "/org/kde/KWin/NightLight",
                                   "org.kde.KWin.NightLight", prop], env=s.env, text=True)
    return out.strip() == "b true"


def tap_night_light(s, hand):
    """Opens the panel fully and taps the first tile of its second row, on and off again."""
    if not night_light(s, "available"):
        raise RuntimeError("KWin has no night light here")
    for _ in range(2):
        hand.touch_down(500, 40)
        for y in range(60, HIGH - 200, 40):
            hand.touch_move(500, y)
            time.sleep(0.008)
        time.sleep(0.2)
        hand.touch_up()
        time.sleep(0.8)
        want = not night_light(s, "enabled")
        hand.touch_down(150, BAR + 145)
        hand.touch_up()
        end = time.monotonic() + 10
        while night_light(s, "enabled") != want:
            if time.monotonic() > end:
                raise RuntimeError("the tile did not switch the night light %s\n%s" % ("on" if want else "off", s.read("bar")[-800:]))
            time.sleep(0.1)
        print("ok  the tile switches KWin's night light", "on" if want else "off")
        hand.touch_down(500, HIGH - 100)     # and the full panel goes with a pull up from its foot
        for y in range(HIGH - 140, 20, -60):
            hand.touch_move(500, y)
            time.sleep(0.008)
        time.sleep(0.2)
        hand.touch_up()
        end = time.monotonic() + 8
        while one(s, "taos-bar")[3] != BAR:
            if time.monotonic() > end:
                raise RuntimeError("a pull up did not close the full panel")
            time.sleep(0.1)


def main():
    missing = [b for b in ("kwin_wayland", "dbus-daemon", "kwriteconfig6", "busctl") if not shutil.which(b)]
    if missing:
        return skip("missing " + ", ".join(missing))
    bar = os.path.join(ROOT_DEFAULT, "opt/taos/shell/bin/taos-bar")
    if not os.path.exists(bar):
        return skip("taos-bar not found (set TAOS_KWIN_TEST_ROOT)")

    s = Session(ROOT_DEFAULT)
    try:
        s.spawn([sys.executable, "-c", LOCK], "lock")
        s.until(lambda: "lock ready" in s.read("lock"), "stand-in for the lock screen")
        s.spawn([bar, "--variant", "dark"], "bar")
        s.until(lambda: "bar added" in s.read("bar"), "bar")
        s.spawn([sys.executable, os.path.join(HERE, "wlclient.py"), "app", "taos-below", "%dx%d" % (WIDE, HIGH - BAR),
                 "--maximized"], "below")
        s.until(lambda: find(s.surfaces()["items"], "taos-below"), "window below")
        time.sleep(1)
        below = one(s, "taos-below")
        if below != (0, BAR, WIDE, HIGH - BAR):
            raise RuntimeError("the window below the bar is at %s" % (below,))
        expect(s, "closed", BAR, below)
        hand = Pointer(s.env["XDG_RUNTIME_DIR"], s.env["WAYLAND_DISPLAY"])
        hand.touch_down(1080, 2000)     # KWin has a touch screen from the first touch on: the bar must see it first
        hand.touch_up()
        time.sleep(0.5)

        hand.touch_down(500, 40)
        for y in range(60, 401, 20):
            hand.touch_move(500, y)
            time.sleep(0.016)
        expect(s, "a finger holds it", HIGH, below)
        for y in range(400, 299, -20):   # the same finger, after the window has grown: still ours
            hand.touch_move(500, y)
            time.sleep(0.016)
        time.sleep(0.2)
        hand.touch_up()
        time.sleep(0.6)
        expect(s, "open", HIGH, below)
        hand.touch_down(500, 2000)
        hand.touch_up()
        expect(s, "a tap below closes it", BAR, below)

        hand.touch_down(500, 40)
        for y in range(60, 401, 20):
            hand.touch_move(500, y)
            time.sleep(0.016)
        expect(s, "held again", HIGH, below)
        lock(s, True)
        expect(s, "the lock takes it away", BAR, below, 1)
        hand.touch_up()
        hand.touch_down(500, 40)
        for y in range(60, 401, 20):
            hand.touch_move(500, y)
            time.sleep(0.016)
        hand.touch_up()
        time.sleep(0.5)
        expect(s, "a pull while locked", BAR, below, 1)
        lock(s, False)
        time.sleep(0.3)
        hand.touch_down(500, 40)     # a fast flick, far shorter than a quarter of the way
        for y in (60, 80, 100):
            hand.touch_move(500, y)
            time.sleep(0.008)
        hand.touch_up()
        time.sleep(0.6)
        expect(s, "a flick after unlocking", HIGH, below)
        hand.touch_down(500, 2000)
        hand.touch_up()
        expect(s, "closed again", BAR, below)
        tap_night_light(s, hand)
        print("-- phone shade KWin test passed")
        return 0
    finally:
        s.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print("FAIL:", e)
        sys.exit(1)
