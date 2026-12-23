#!/usr/bin/python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How a window feels under the pointer in the taOS desktop: the real KWin, the taOS title bar (Aurorae) and
kwinrc, the bridge's scripts and a stand-in dock.

The title bar moves a window from every row but the thin strip at the very top, which resizes it. Windows stacked by
quick tiling get equal heights in the usable area.

Needs what test_window_fit_kwin.py needs, plus KWin's Aurorae decoration plugin.

    python3 native/kwin/tests/window-fit/test_window_feel_kwin.py [name...]
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

from pointer import Pointer
from test_window_fit_kwin import CLIENT, KWIN_DIR, Session

TITLE = 34                  # the taOS title bar (decoration/taos)
STRIP = 3                   # its rows that resize
BASE = (400, 200, 1200, 600)


class Desk:
    def __init__(self, root):
        with open(os.path.join(KWIN_DIR, "profiles/desktop/kwinrc")) as f:
            kwinrc = f.read()
        share = os.path.join(root, "opt/taos/kwin/share")
        self.s = Session(root, kwinrc=kwinrc, extra_env={
            "KWIN_WAYLAND_NO_PERMISSION_CHECKS": "1", "KWIN_COMPOSE": "Q",
            "XDG_DATA_DIRS": share + ":" + os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share")})
        self.pointer = Pointer(self.s.env["XDG_RUNTIME_DIR"], self.s.env["WAYLAND_DISPLAY"])

    def window(self, app="bar", size="800x600", *args):
        w = self.s.app(app, size, "--decorated", *args)
        if w["h"] == int(size.split("x")[1]):
            raise AssertionError("no title bar: is KWin's Aurorae plugin installed? %s" % w)
        return w

    def get(self, app="bar"):
        return next(w for w in self.s.script() if w["app"] == app)

    def place(self, x, y, w, h, app="bar"):
        self.s.script('workspace.windowList().forEach(function (v) { if (String(v.resourceClass) === "%s") '
                      'v.frameGeometry = { x: %d, y: %d, width: %d, height: %d }; });' % (app, x, y, w, h))
        time.sleep(0.4)
        return self.get(app)

    def drag(self, x, y, dx, dy, app="bar"):
        self.pointer.drag(x, y, dx, dy)
        return self.get(app)


def frame(w):
    return w["x"], w["y"], w["w"], w["h"]


def what(before, after):
    if (after["w"], after["h"]) != (before["w"], before["h"]):
        return "resize"
    return "move" if (after["x"], after["y"]) != (before["x"], before["y"]) else "nothing"


# ------------------------------------------------------------- the title bar
def t_every_row_of_the_title_bar_below_the_strip_moves(d):
    d.window()
    wrong = []
    for row in (STRIP, STRIP + 1, 6, 10, 14, 17, 18, 24, 30, TITLE - 1):
        for col in (3, 90, 600, -3):
            w = d.place(*BASE)
            a = d.drag(w["x"] + (col if col >= 0 else w["w"] + col), w["y"] + row, 30, 25)
            if what(w, a) != "move":
                wrong.append("row %d column %d: %s %s" % (row, col, what(w, a), frame(a)))
    if wrong:
        raise AssertionError("; ".join(wrong))


def t_the_strip_and_the_corners_resize(d):
    d.window()
    x, y, width, height = BASE
    # name, where to press, the drag, the frame expected
    for name, at, by, want in (
            ("top row", (x + 600, y), (0, -40), (x, y - 40, width, height + 40)),
            ("last strip row", (x + 600, y + STRIP - 1), (0, -40), (x, y - 40, width, height + 40)),
            ("top left corner", (x + 2, y + 1), (-40, -30), (x - 40, y - 30, width + 40, height + 30)),
            ("left of the bar", (x - 3, y + 10), (-40, -30), (x - 40, y - 30, width + 40, height + 30)),
            ("top right corner", (x + width - 3, y + 1), (40, -30), (x, y - 30, width + 40, height + 30)),
            ("left edge", (x - 3, y + 300), (-60, 0), (x - 60, y, width + 60, height)),
            ("below the window", (x + 600, y + height + 3), (0, 70), (x, y, width, height + 70))):
        d.place(*BASE)
        a = d.drag(*at, *by)
        if any(abs(g - e) > 3 for g, e in zip(frame(a), want)):
            raise AssertionError("%s: %s, wanted %s" % (name, frame(a), want))


def t_the_title_bar_buttons_work(d):
    d.window()
    w = d.place(*BASE)
    d.pointer.click(w["x"] + 58, w["y"] + 17)     # maximise: the third disc
    a = d.get()
    if a["max"] != 3:
        raise AssertionError("the maximise button did nothing: %s" % a)
    d.pointer.click(a["x"] + 58, a["y"] + 17)
    a = d.get()
    if a["max"] != 0 or frame(a) != frame(w):
        raise AssertionError("the restore button did not restore: %s" % a)
    d.pointer.click(w["x"] + 18, w["y"] + 8)      # close, near the top of its cell
    time.sleep(0.5)
    if any(v["app"] == "bar" for v in d.s.script()):
        raise AssertionError("the close button did nothing")


def t_chromium_moves_from_its_title_bar(d):
    extra = os.environ.get("TAOS_TEST_CHROMIUM_ARGS", "").split()
    d.s.spawn([shutil.which("chromium"), "--ozone-platform=wayland", "--user-data-dir=" + d.s.dir + "/c",
               "--no-first-run", "--disable-gpu", "--password-store=basic", *extra,
               "--app=data:text/html,hello"], "chromium.log")
    d.s.until(lambda: any("chrom" in w["app"].lower() for w in d.s.script()), "Chromium's window", 60)
    time.sleep(6)
    app = next(w["app"] for w in d.s.script() if "chrom" in w["app"].lower())
    wrong = []
    for row in (STRIP, 10, 17, 30):
        w = d.place(*BASE, app=app)
        a = d.drag(w["x"] + 700, w["y"] + row, 30, 25, app=app)
        if what(w, a) != "move":
            wrong.append("row %d: %s %s" % (row, what(w, a), frame(a)))
    if wrong:
        raise AssertionError("; ".join(wrong))


def t_after_opening_a_window_is_the_persons(d):
    # A guard: the window rule fits a new window once, then lets the person's own drags stand, also for an app that
    # rounds or refuses the size it was asked for.
    for app, args in (("rounds", ("--round", "16")), ("refuses", ("--stubborn",))):
        w = d.window(app, "1873x1300", *args)
        area = w["area"]
        if w["y"] < area[1]:
            raise AssertionError("%s: the title bar opened above the area: %s" % (app, w))
        a = d.drag(w["x"] + 900, w["y"] + 17, 0, 300, app=app)
        if a["y"] < w["y"] + 290 or a["y"] + a["h"] <= area[1] + area[3]:
            raise AssertionError("%s: could not be moved behind the dock: %s -> %s" % (app, frame(w), frame(a)))
        if app == "rounds":
            b = d.drag(a["x"] + a["w"] + 3, a["y"] + 200, 400, 0, app=app)
            if b["w"] < a["w"] + 380 or b["y"] != a["y"]:
                raise AssertionError("%s: the resize did not stay: %s -> %s" % (app, frame(a), frame(b)))
        close(d, app)


# ------------------------------------------------------------- tiles
def tile(d, app, slot):
    d.s.script('workspace.windowList().forEach(function (v) { if (String(v.resourceClass) === "%s") '
               'workspace.activeWindow = v; }); workspace.%s();' % (app, slot))
    time.sleep(0.8)
    return d.get(app)


def close(d, app):
    d.s.script('workspace.windowList().forEach(function (v) { if (String(v.resourceClass) === "%s") '
               'v.closeWindow(); });' % app)
    time.sleep(0.8)


def stack(d, top="one", bottom="two"):
    d.window(top)
    tile(d, top, "slotWindowQuickTileTop")
    d.window(bottom)
    tile(d, bottom, "slotWindowQuickTileBottom")
    return d.get(top), d.get(bottom)


def equal(a, b, label):
    area = a["area"]
    if not (abs(a["h"] - b["h"]) <= 1 and a["y"] == area[1] and b["y"] == a["y"] + a["h"]
            and b["y"] + b["h"] == area[1] + area[3]):
        raise AssertionError("%s: not equal halves of %s: %s and %s" % (label, area, frame(a), frame(b)))


def t_stacked_tiles_are_equal_halves_of_the_usable_area(d):
    equal(*stack(d), "two tiled windows")


def t_a_dragged_split_lasts_only_as_long_as_its_windows(d):
    a, b = stack(d)
    a = d.drag(a["x"] + 900, a["y"] + a["h"] + 1, 0, 900, app="one")
    b = d.get("two")
    if not (a["h"] > 700 and b["y"] == a["y"] + a["h"]):
        raise AssertionError("the split did not follow the drag: %s and %s" % (frame(a), frame(b)))
    d.window("other")                    # a floating window: the split stays
    if frame(d.get("one")) != frame(a):
        raise AssertionError("an untiled window moved the split: %s" % (frame(d.get("one")),))
    close(d, "one")
    d.window("three")
    equal(tile(d, "three", "slotWindowQuickTileTop"), d.get("two"), "a new window beside one that stayed")
    a = d.drag(1000, d.get("two")["y"] + 1, 0, 300, app="three")
    tile(d, "two", "slotWindowQuickTileTop")     # Super+Up on the bottom window takes it out of its tile
    tile(d, "two", "slotWindowQuickTileBottom")
    equal(d.get("three"), d.get("two"), "tiled again")


def t_a_minimum_height_is_kept(d):
    d.window("one")
    tile(d, "one", "slotWindowQuickTileTop")
    d.window("tall", "800x700", "--min", "800x700")
    b = tile(d, "tall", "slotWindowQuickTileBottom")
    a = d.get("one")
    area = a["area"]
    if not (b["h"] >= 734 and a["h"] + b["h"] == area[3] and b["y"] == a["y"] + a["h"]):
        raise AssertionError("the minimum height was not kept: %s and %s in %s" % (frame(a), frame(b), area))


TESTS = [t_stacked_tiles_are_equal_halves_of_the_usable_area, t_a_dragged_split_lasts_only_as_long_as_its_windows,
         t_a_minimum_height_is_kept, t_every_row_of_the_title_bar_below_the_strip_moves, t_the_strip_and_the_corners_resize,
         t_the_title_bar_buttons_work, t_after_opening_a_window_is_the_persons]


def main():
    if not shutil.which("kwin_wayland"):
        print("SKIP: no kwin_wayland here")
        return 1 if os.environ.get("TAOS_TEST_REQUIRE_KWIN") == "1" else 0
    if not shutil.which("chromium") and os.environ.get("TAOS_TEST_REQUIRE_CHROMIUM") == "1":
        print("FAIL: no chromium here")
        return 1
    root = tempfile.mkdtemp(prefix="taos-feel-root-")
    failed = passed = 0
    try:
        subprocess.run(["sh", os.path.join(KWIN_DIR, "install.sh"), "--destdir", root], check=True,
                       stdout=subprocess.DEVNULL)
        for test in TESTS + ([t_chromium_moves_from_its_title_bar] if shutil.which("chromium") else []):
            name = test.__name__[2:]
            if sys.argv[1:] and name not in sys.argv[1:]:
                continue
            desk = None
            try:
                desk = Desk(root)
                test(desk)
                passed += 1
                print("ok   " + name, flush=True)
            except Exception as e:
                failed += 1
                print("FAIL %s: %s" % (name, e), flush=True)
            finally:
                if desk:
                    desk.s.close()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("-- %d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
